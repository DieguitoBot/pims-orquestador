"""Una ejecución activa, historial durable, seguimiento asíncrono remoto y cero replay de efectos externos."""
import asyncio
import hashlib
import json
import os
import re
from copy import deepcopy
from time import time
from uuid import uuid4
from .cooperation import coordinar, etapas_iniciales
from .config import secret, production
from .tracing import trace
from .redaction import redact
from .storage import SQLStore, StorageError
from .adapters import REMOTE_JOB_CALLBACK

REGISTRO = {}
TAREAS = set()
TASK_IDS = {}
KEYS = {}
STORE = None
POLLER_TASK = None
MAX_EJECUCIONES = 30
TTL = 3600

STATES = {
    'completado': 'completed',
    'parcial': 'partially_completed',
    'error': 'failed',
    'incompleto': 'partially_completed',
    'interrumpido': 'interrupted',
    'cancelado': 'cancelled',
    'en_curso': 'running',
    'en_cola': 'running',
    'esperando_remoto': 'waiting_remote_job',
    'no_configurado': 'agent_unconfigured',
    'adapter_pending': 'adapter_pending',
    'no_integrado': 'adapter_pending',
    'maintenance': 'waiting_for_agent',
    'disabled': 'waiting_for_agent',
}

CANCELLABLE_STATUSES = frozenset({'running', 'waiting_remote_job'})
RECONCILABLE_STATUSES = frozenset({'running', 'waiting_remote_job', 'interrupted'})
TERMINAL_STATUSES = frozenset({
    'completed', 'partially_completed', 'failed', 'cancelled',
    'interrupted', 'waiting_for_agent', 'agent_unconfigured',
    'adapter_pending', 'waiting_for_human',
})


class InvalidTransitionError(ValueError):
    """Error de transición inválida de estado (HTTP 409)."""


class RemoteActionError(RuntimeError):
    """Error al ejecutar una acción remota (cancelación/conciliación)."""
    def __init__(self, message: str, *, status_code: int = 502, retry_after: float | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.retry_after = retry_after


def _remote_job_of(snapshot: dict | None) -> dict | None:
    if not isinstance(snapshot, dict):
        return None
    direct = snapshot.get('trabajo_remoto')
    if isinstance(direct, dict) and direct.get('trabajo_id'):
        return direct
    res = snapshot.get('resultado')
    if isinstance(res, dict) and isinstance(res.get('trabajo_remoto'), dict) and res['trabajo_remoto'].get('trabajo_id'):
        return res['trabajo_remoto']
    for step in snapshot.get('pasos') or []:
        if not isinstance(step, dict):
            continue
        s_res = step.get('resultado')
        if isinstance(s_res, dict) and isinstance(s_res.get('trabajo_remoto'), dict) and s_res['trabajo_remoto'].get('trabajo_id'):
            return s_res['trabajo_remoto']
    return None


def estado_canonico(snapshot: dict) -> str:
    """Interpreta con precisión el estado canónico sin mutar registros históricos en BD."""
    status = snapshot.get('status') or STATES.get(snapshot.get('estado', ''), 'failed')
    estado = snapshot.get('estado')
    if status == 'waiting_for_agent':
        if estado in ('adapter_pending', 'no_integrado'):
            return 'adapter_pending'
        if estado == 'no_configurado':
            return 'agent_unconfigured'
    return status


def acciones_disponibles(snapshot: dict) -> list[str]:
    """Transiciones válidas expuestas al cliente y sincronizadas con el backend."""
    status = snapshot.get('status')
    remote = _remote_job_of(snapshot)
    has_remote_id = bool(remote and remote.get('trabajo_id'))
    actions = ['ver']
    if status in CANCELLABLE_STATUSES:
        actions.append('cancelar')
    if status in RECONCILABLE_STATUSES and has_remote_id:
        actions.append('conciliar')
    return actions


def _enriquecer_lectura(snapshot: dict) -> dict:
    item = deepcopy(snapshot)
    item['estado_canonico'] = estado_canonico(item)
    item['acciones_disponibles'] = acciones_disponibles(item)
    return item


def preparar():
    global STORE
    dsn = secret('PIMS_DATABASE_URL')
    test_path = os.getenv('PIMS_SQLITE_TEST_PATH')
    if test_path and os.getenv('PIMS_ENV') != 'test':
        raise StorageError('SQLite solo está habilitado para pruebas aisladas')
    if production() and not dsn:
        raise StorageError('PIMS_DATABASE_URL_FILE obligatorio en producción')
    if STORE is None and (dsn or test_path):
        STORE = SQLStore(dsn, sqlite_path=test_path)
        for snapshot in STORE.running():
            remote = _remote_job_of(snapshot)
            if remote and remote.get('trabajo_id') and remote.get('estado_remoto') in ('pendiente', 'en_curso', None):
                snapshot.update(
                    estado='esperando_remoto',
                    status='waiting_remote_job',
                    trabajo_remoto=remote,
                    actualizado=time(),
                    mensaje='Reinicio del orquestador: reanudando seguimiento de trabajo remoto persistido sin reenviar POST.',
                )
                snapshot['acciones_disponibles'] = acciones_disponibles(snapshot)
                STORE.save(snapshot)
                REGISTRO[snapshot['solicitud_id']] = snapshot
            else:
                snapshot.update(estado='interrumpido', status='interrupted', actualizado=time(),
                    mensaje='Reinicio: conciliar historial remoto antes de cualquier nueva ejecución.')
                for step in snapshot.get('pasos', []):
                    if step.get('estado') == 'en_curso':
                        step['estado'] = 'interrumpido'
                snapshot['acciones_disponibles'] = acciones_disponibles(snapshot)
                STORE.save(snapshot)
        for snapshot in STORE.waiting_remote():
            remote = _remote_job_of(snapshot)
            if remote and remote.get('trabajo_id'):
                snapshot['trabajo_remoto'] = remote
                REGISTRO[snapshot['solicitud_id']] = snapshot
            else:
                snapshot.update(estado='interrumpido', status='interrupted', actualizado=time(),
                    mensaje='Reinicio: espera remota sin trabajo_id persistido; conciliar manualmente antes de repetir.')
                snapshot['acciones_disponibles'] = acciones_disponibles(snapshot)
                STORE.save(snapshot)


def obtener(id_):
    r = STORE.get(id_) if STORE else REGISTRO.get(id_)
    return _enriquecer_lectura(r) if r else None


def listar(limit=100, offset=0):
    data = STORE.list(limit, offset, summaries=True) if STORE else sorted(
        REGISTRO.values(), key=lambda r: r['actualizado'], reverse=True
    )[offset:offset+limit]
    result = []
    for r in data:
        summary = {k: r.get(k) for k in (
            'solicitud_id', 'execution_id', 'request_id', 'correlation_id',
            'estado', 'status', 'actualizado', 'operation', 'contract_version',
            'trabajo_remoto',
        )}
        summary['estado_canonico'] = estado_canonico(summary)
        summary['acciones_disponibles'] = acciones_disponibles(summary)
        result.append(summary)
    return result


def limpiar():
    for id_, r in list(REGISTRO.items()):
        if r.get('status') not in ('running', 'waiting_remote_job') and r['estado'] not in ('en_curso', 'en_cola', 'esperando_remoto') and time() - r['actualizado'] > TTL:
            del REGISTRO[id_]
    for key, (_, id_) in list(KEYS.items()):
        if id_ not in REGISTRO:
            del KEYS[key]


def guardar(id_):
    r = REGISTRO[id_]
    r['actualizado'] = time()
    r['status'] = STATES.get(r['estado'], r.get('status', 'failed'))
    if r['estado'] not in ('cancelado', 'interrumpido') and r.get('contrato'):
        r['status'] = r['contrato']['status']
    if r['estado'] == 'error' and r.get('pasos') and all(
            p.get('estado') in ('no_configurado', 'adapter_pending', 'no_integrado', 'disabled', 'maintenance', 'waiting_for_agent')
            for p in r['pasos']):
        estados_pasos = {p.get('estado') for p in r['pasos']}
        if estados_pasos == {'no_configurado'}:
            r['status'] = 'agent_unconfigured'
        elif estados_pasos <= {'adapter_pending', 'no_integrado'}:
            r['status'] = 'adapter_pending'
        else:
            r['status'] = 'waiting_for_agent'
    remote = _remote_job_of(r)
    if remote:
        r['trabajo_remoto'] = remote
    r['estado_canonico'] = estado_canonico(r)
    r['acciones_disponibles'] = acciones_disponibles(r)
    REGISTRO[id_] = redact(r)
    if STORE:
        STORE.save(REGISTRO[id_])


def _hay_ejecucion_activa() -> bool:
    if TASK_IDS:
        return True
    if any(r.get('status') in ('running', 'waiting_remote_job') or r.get('estado') in ('en_curso', 'en_cola', 'esperando_remoto')
           for r in REGISTRO.values()):
        return True
    if STORE and STORE.waiting_remote():
        return True
    return False


async def iniciar(data, *, key=None, actor='local-development', operation='incidente_proveedor', runner=None):
    limpiar()
    payload = data.model_dump(mode='json') if hasattr(data, 'model_dump') else data
    fingerprint = hashlib.sha256(json.dumps({'operation': operation, 'input': payload}, sort_keys=True).encode()).hexdigest()
    idem = None
    if key:
        if not re.fullmatch(r'[A-Za-z0-9_.:-]{8,128}', key):
            raise ValueError('Idempotency-Key debe tener 8–128 caracteres alfanuméricos, punto, guion, dos puntos o subrayado')
        idem = hashlib.sha256((actor + '\0' + operation + '\0' + key).encode()).hexdigest()
        old = STORE.by_key(idem) if STORE else None
        if not STORE and idem in KEYS:
            fp, oldid = KEYS[idem]
            old = (fp, obtener(oldid))
        if old:
            if old[0] != fingerprint:
                raise ValueError('Clave de idempotencia reutilizada con otra entrada')
            return _enriquecer_lectura(old[1])
    if not STORE and len(REGISTRO) >= MAX_EJECUCIONES:
        raise ValueError('Límite temporal de historial en memoria; configura persistencia o espera su retención')
    if _hay_ejecucion_activa():
        raise ValueError('Hay una ejecución activa o un trabajo remoto en espera; espera su finalización o cancélalo')
    id_ = str(uuid4())
    identity = {'request_id': str(uuid4()), 'correlation_id': str(uuid4()), 'execution_id': id_}
    snapshot = {
        'solicitud_id': id_, **identity, 'estado': 'en_curso', 'status': 'running',
        'pasos': etapas_iniciales() if runner is None else [], 'actualizado': time(),
        'contract_version': '1.0', 'operation': operation, 'actor': actor,
        'input': redact(payload), 'warnings': ['No repetir efectos remotos sin conciliación.'],
        'acciones_disponibles': ['ver', 'cancelar'],
    }
    # Reserva durable ANTES de crear la tarea que llama a los agentes.
    if STORE:
        STORE.save(snapshot, create=True, key=idem, fingerprint=fingerprint)
    REGISTRO[id_] = snapshot
    if idem and not STORE:
        KEYS[idem] = (fingerprint, id_)

    async def avisar(pasos):
        REGISTRO[id_]['pasos'] = deepcopy(pasos)
        guardar(id_)

    async def on_remote_job(remote_meta):
        if id_ in REGISTRO and isinstance(remote_meta, dict):
            REGISTRO[id_]['trabajo_remoto'] = deepcopy(remote_meta)
            guardar(id_)

    async def correr():
        token = trace.set(identity)
        cb_token = REMOTE_JOB_CALLBACK.set(on_remote_job)
        try:
            resultado = await (runner(data, avisar) if runner else coordinar(data, notificar=avisar))
            if hasattr(resultado, 'model_dump'):
                resultado = resultado.model_dump(mode='json')
            REGISTRO[id_].update(resultado)
            REGISTRO[id_].update(identity, solicitud_id=id_)
        except asyncio.CancelledError:
            REGISTRO[id_]['estado'] = 'cancelado' if REGISTRO[id_].get('cancel_requested') else 'interrumpido'
            REGISTRO[id_]['mensaje'] = 'Se detuvo la espera local; el agente puede haber guardado datos. Conciliar antes de repetir.'
            raise
        except Exception:
            # No registrar excepciones de proveedores, payloads ni secretos.
            REGISTRO[id_]['estado'] = 'error'
            REGISTRO[id_]['mensaje'] = 'Error de coordinación; conciliar los efectos remotos antes de repetir.'
        finally:
            try:
                guardar(id_)
            finally:
                REMOTE_JOB_CALLBACK.reset(cb_token)
                trace.reset(token)
                TASK_IDS.pop(id_, None)

    task = asyncio.create_task(correr())
    TAREAS.add(task)
    TASK_IDS[id_] = task

    def finished(t):
        TAREAS.discard(t)
        # Consumir error de persistencia sin imprimir datos sensibles.
        if not t.cancelled():
            t.exception()
        if STORE and id_ in REGISTRO and REGISTRO[id_].get('status') not in ('running', 'waiting_remote_job'):
            REGISTRO.pop(id_, None)

    task.add_done_callback(finished)
    return obtener(id_)


async def ejecutar_inline(data, *, runner, operation, actor, key=None):
    job = await iniciar(data, runner=runner, operation=operation, actor=actor, key=key)
    task = TASK_IDS.get(job['solicitud_id'])
    if task:
        await asyncio.shield(task)
    return obtener(job['solicitud_id'])


def _aplicar_resultado_remoto(snapshot: dict, polled) -> dict:
    dumped = polled.model_dump(mode='json')
    remote = _remote_job_of(dumped)
    snapshot['resultado'] = dumped.get('resultado')
    snapshot['error'] = dumped.get('error')
    snapshot['contrato'] = dumped.get('contrato')
    if remote:
        snapshot['trabajo_remoto'] = remote
    if snapshot.get('pasos'):
        agent_id = polled.agente
        for step in snapshot['pasos']:
            if step.get('agente') == agent_id:
                step.update(dumped)
        completados = [p['agente'] for p in snapshot['pasos'] if p.get('estado') == 'completado']
        if polled.estado == 'esperando_remoto':
            snapshot['estado'] = 'esperando_remoto'
            snapshot['status'] = 'waiting_remote_job'
        elif polled.estado == 'completado':
            snapshot['estado'] = 'completado' if len(completados) == len(snapshot['pasos']) else 'parcial'
            snapshot['status'] = 'completed' if len(completados) == len(snapshot['pasos']) else 'partially_completed'
            if isinstance(snapshot.get('resumen'), dict):
                snapshot['resumen']['agentes_con_resultado'] = completados
                if isinstance(polled.resultado, dict):
                    snapshot['resumen']['evaluacion_id'] = polled.resultado.get('experimento_id')
        elif polled.estado == 'cancelado':
            snapshot['estado'] = 'cancelado'
            snapshot['status'] = 'cancelled'
        elif polled.estado == 'interrumpido':
            snapshot['estado'] = 'interrumpido'
            snapshot['status'] = 'interrupted'
        else:
            snapshot['estado'] = 'parcial' if completados else 'error'
            snapshot['status'] = 'partially_completed' if completados else 'failed'
    else:
        snapshot['estado'] = dumped['estado']
        if dumped.get('contrato'):
            snapshot['status'] = dumped['contrato']['status']
        else:
            snapshot['status'] = STATES.get(dumped['estado'], 'failed')
    return snapshot


async def conciliar(id_: str, *, client=None):
    """Consulta de solo lectura (GET) para reconciliar el estado de un trabajo remoto persistido."""
    snapshot = REGISTRO.get(id_) or (STORE.get(id_) if STORE else None)
    if snapshot is None:
        return None
    status = snapshot.get('status')
    remote = _remote_job_of(snapshot)
    if status not in RECONCILABLE_STATUSES:
        raise InvalidTransitionError(
            f"La ejecución se encuentra en estado terminal '{status}' ({snapshot.get('estado')}); no requiere conciliación remota."
        )
    if not remote or not remote.get('trabajo_id') or not remote.get('agent_id'):
        raise InvalidTransitionError(
            f"La ejecución '{id_}' en estado '{status}' no tiene trabajo_id remoto persistido para conciliar automáticamente."
        )
    from .adapter_runtime import adapter_for, AsyncHTTPAdapter
    adapter = adapter_for(remote['agent_id'])
    if not isinstance(adapter, AsyncHTTPAdapter):
        raise InvalidTransitionError(f"El agente '{remote['agent_id']}' no utiliza adaptador asíncrono.")

    identity = {
        'request_id': snapshot.get('request_id') or str(uuid4()),
        'correlation_id': snapshot.get('correlation_id') or str(uuid4()),
        'execution_id': snapshot.get('execution_id') or id_,
    }
    token = trace.set(identity)
    try:
        polled = await adapter.poll_once(remote, client=client, request=snapshot.get('input'))
    finally:
        trace.reset(token)

    REGISTRO[id_] = deepcopy(snapshot)
    _aplicar_resultado_remoto(REGISTRO[id_], polled)
    guardar(id_)
    final = obtener(id_)
    if STORE and REGISTRO.get(id_, {}).get('status') not in ('running', 'waiting_remote_job'):
        REGISTRO.pop(id_, None)
    return final


async def _poll_pending_once(*, client=None):
    now = time()
    candidates = []
    for id_, snap in list(REGISTRO.items()):
        if id_ in TASK_IDS:
            continue
        if snap.get('status') == 'waiting_remote_job':
            remote = _remote_job_of(snap)
            if remote and remote.get('trabajo_id'):
                next_at = remote.get('next_poll_at')
                if next_at is None or now >= float(next_at):
                    candidates.append(id_)
    for id_ in candidates:
        try:
            await conciliar(id_, client=client)
        except Exception:
            # Sondeo periódico resiliente; el siguiente ciclo reintentará o agotará max_poll_seconds.
            pass


async def _poller_loop():
    while True:
        await asyncio.sleep(1.0)
        await _poll_pending_once()


def iniciar_poller():
    global POLLER_TASK
    if POLLER_TASK is None or POLLER_TASK.done():
        POLLER_TASK = asyncio.create_task(_poller_loop())


async def cancelar(id_, *, client=None):
    snapshot = REGISTRO.get(id_) or (STORE.get(id_) if STORE else None)
    if snapshot is None:
        return None
    status = snapshot.get('status')
    estado = snapshot.get('estado')
    if status not in CANCELLABLE_STATUSES:
        canonical = estado_canonico(snapshot)
        raise InvalidTransitionError(
            f"No se puede cancelar una ejecución en estado '{status}' (estado canónico: '{canonical}', detalle: '{estado}'). "
            "No existe ejecución activa ni trabajo remoto cancelable."
        )

    REGISTRO[id_] = deepcopy(snapshot)
    REGISTRO[id_]['cancel_requested'] = True
    task = TASK_IDS.get(id_)
    if task:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        TASK_IDS.pop(id_, None)

    remote = _remote_job_of(REGISTRO.get(id_))
    if remote and remote.get('trabajo_id') and remote.get('agent_id'):
        from .adapter_runtime import adapter_for, AsyncHTTPAdapter
        adapter = adapter_for(remote['agent_id'])
        if isinstance(adapter, AsyncHTTPAdapter):
            identity = {
                'request_id': REGISTRO[id_].get('request_id') or str(uuid4()),
                'correlation_id': REGISTRO[id_].get('correlation_id') or str(uuid4()),
                'execution_id': REGISTRO[id_].get('execution_id') or id_,
            }
            token = trace.set(identity)
            try:
                cancel_res = await adapter.cancel_remote(remote, client=client)
            finally:
                trace.reset(token)

            if not cancel_res.get('ok'):
                REGISTRO[id_]['mensaje'] = cancel_res.get('error') or 'No se pudo confirmar la cancelación remota.'
                guardar(id_)
                raise RemoteActionError(
                    cancel_res.get('error') or 'El agente remoto rechazó o no respondió la cancelación.',
                    status_code=503 if cancel_res.get('http_status') in (429, 503, None) else 502,
                    retry_after=cancel_res.get('retry_after_seconds'),
                )

            interpreted = cancel_res.get('resultado_interpretado')
            if cancel_res.get('cancelacion_remota_confirmada'):
                if interpreted is not None:
                    _aplicar_resultado_remoto(REGISTRO[id_], interpreted)
                REGISTRO[id_]['estado'] = 'cancelado'
                REGISTRO[id_]['status'] = 'cancelled'
                REGISTRO[id_]['cancelacion_remota_confirmada'] = True
                REGISTRO[id_]['inferencia_iniciada'] = bool(cancel_res.get('inferencia_iniciada', False))
                REGISTRO[id_]['mensaje'] = 'Cancelación confirmada por el agente remoto.'
                guardar(id_)
                result = obtener(id_)
                if STORE:
                    REGISTRO.pop(id_, None)
                return result

            if cancel_res.get('http_status') == 202 and cancel_res.get('estado_remoto') in ('pendiente', 'en_curso'):
                if interpreted is not None:
                    _aplicar_resultado_remoto(REGISTRO[id_], interpreted)
                REGISTRO[id_]['estado'] = 'esperando_remoto'
                REGISTRO[id_]['status'] = 'waiting_remote_job'
                REGISTRO[id_]['cancel_requested'] = True
                REGISTRO[id_]['cancelacion_remota_confirmada'] = False
                REGISTRO[id_]['inferencia_iniciada'] = True
                REGISTRO[id_]['mensaje'] = (
                    'Cancelación solicitada, pero la inferencia remota ya había iniciado. '
                    'El orquestador seguirá observando el trabajo hasta su estado terminal real.'
                )
                guardar(id_)
                result = obtener(id_)
                result['_http_status'] = 202
                return result

            # El trabajo remoto ya había terminado (completado, fallido o interrumpido)
            if interpreted is not None:
                _aplicar_resultado_remoto(REGISTRO[id_], interpreted)
            REGISTRO[id_]['cancelacion_remota_confirmada'] = False
            REGISTRO[id_]['inferencia_iniciada'] = bool(cancel_res.get('inferencia_iniciada', True))
            REGISTRO[id_]['mensaje'] = (
                f"El trabajo remoto ya había alcanzado estado terminal '{cancel_res.get('estado_remoto')}'; "
                "se concilió su estado real sin simular cancelación."
            )
            guardar(id_)
            result = obtener(id_)
            if STORE and REGISTRO.get(id_, {}).get('status') not in ('running', 'waiting_remote_job'):
                REGISTRO.pop(id_, None)
            return result

    if id_ in REGISTRO and REGISTRO[id_].get('status') in ('running', 'waiting_remote_job'):
        REGISTRO[id_]['estado'] = 'cancelado'
        REGISTRO[id_]['status'] = 'cancelled'
        guardar(id_)
    result = obtener(id_)
    if STORE and REGISTRO.get(id_, {}).get('status') not in ('running', 'waiting_remote_job'):
        REGISTRO.pop(id_, None)
    return result


async def cerrar():
    global STORE, POLLER_TASK
    if POLLER_TASK is not None:
        POLLER_TASK.cancel()
        await asyncio.gather(POLLER_TASK, return_exceptions=True)
        POLLER_TASK = None
    for t in list(TAREAS):
        t.cancel()
    if TAREAS:
        await asyncio.gather(*list(TAREAS), return_exceptions=True)
    for id_, r in list(REGISTRO.items()):
        if r.get('status') == 'waiting_remote_job' and _remote_job_of(r):
            # Conservar estado waiting_remote_job para reanudar sondeo tras reinicio.
            continue
        if r['estado'] in ('en_curso', 'en_cola'):
            r['estado'] = 'interrumpido'
            guardar(id_)
    if STORE:
        STORE.close()
        STORE = None
    TASK_IDS.clear()
