"""Una ejecución activa, historial opcional durable y nunca replay de efectos externos."""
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

REGISTRO = {}
TAREAS = set()
TASK_IDS = {}
KEYS = {}
STORE = None
MAX_EJECUCIONES = 30
TTL = 3600
STATES = {'completado': 'completed', 'parcial': 'partially_completed', 'error': 'failed',
          'incompleto': 'partially_completed', 'interrumpido': 'interrupted',
          'cancelado': 'cancelled', 'en_curso': 'running', 'en_cola': 'running'}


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
            snapshot.update(estado='interrumpido', status='interrupted', actualizado=time(),
                mensaje='Reinicio: conciliar historial remoto antes de cualquier nueva ejecución.')
            for step in snapshot.get('pasos', []):
                if step.get('estado') == 'en_curso':
                    step['estado'] = 'interrumpido'
            STORE.save(snapshot)


def obtener(id_):
    r = STORE.get(id_) if STORE else REGISTRO.get(id_)
    return deepcopy(r) if r else None


def listar(limit=100, offset=0):
    data = STORE.list(limit, offset, summaries=True) if STORE else sorted(REGISTRO.values(), key=lambda r:r['actualizado'], reverse=True)[offset:offset+limit]
    return [{k:r.get(k) for k in ('solicitud_id','execution_id','request_id','correlation_id',
            'estado','status','actualizado','operation','contract_version')} for r in data]


def limpiar():
    for id_, r in list(REGISTRO.items()):
        if r['estado'] not in ('en_curso','en_cola') and time()-r['actualizado']>TTL:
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
            p.get('estado') in ('no_configurado','adapter_pending','disabled','maintenance','waiting_for_agent')
            for p in r['pasos']):
        r['status'] = 'waiting_for_agent'
    REGISTRO[id_] = redact(r)
    if STORE:
        STORE.save(REGISTRO[id_])


async def iniciar(data, *, key=None, actor='local-development', operation='incidente_proveedor', runner=None):
    limpiar()
    payload = data.model_dump(mode='json') if hasattr(data, 'model_dump') else data
    fingerprint = hashlib.sha256(json.dumps({'operation':operation,'input':payload}, sort_keys=True).encode()).hexdigest()
    idem = None
    if key:
        if not re.fullmatch(r'[A-Za-z0-9_.:-]{8,128}', key):
            raise ValueError('Idempotency-Key debe tener 8–128 caracteres alfanuméricos, punto, guion, dos puntos o subrayado')
        idem = hashlib.sha256((actor+'\0'+operation+'\0'+key).encode()).hexdigest()
        old = STORE.by_key(idem) if STORE else None
        if not STORE and idem in KEYS:
            fp, oldid = KEYS[idem]
            old = (fp, obtener(oldid))
        if old:
            if old[0] != fingerprint:
                raise ValueError('Clave de idempotencia reutilizada con otra entrada')
            return old[1]
    if not STORE and len(REGISTRO)>=MAX_EJECUCIONES:
        raise ValueError('Límite temporal de historial en memoria; configura persistencia o espera su retención')
    if TASK_IDS or any(r['estado'] in ('en_curso','en_cola') for r in REGISTRO.values()):
        raise ValueError('Hay una ejecución en curso; espera su finalización')
    id_ = str(uuid4())
    identity = {'request_id':str(uuid4()), 'correlation_id':str(uuid4()), 'execution_id':id_}
    snapshot = {'solicitud_id':id_, **identity, 'estado':'en_curso', 'status':'running',
                'pasos':etapas_iniciales() if runner is None else [], 'actualizado':time(),
                'contract_version':'1.0', 'operation':operation, 'actor':actor,
                'input':redact(payload), 'warnings':['No repetir efectos remotos sin conciliación.']}
    # Reserva durable ANTES de crear la tarea que llama a los agentes.
    if STORE:
        STORE.save(snapshot, create=True, key=idem, fingerprint=fingerprint)
    REGISTRO[id_] = snapshot
    if idem and not STORE:
        KEYS[idem] = (fingerprint, id_)
    async def avisar(pasos):
        REGISTRO[id_]['pasos'] = deepcopy(pasos)
        guardar(id_)
    async def correr():
        token = trace.set(identity)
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
        if STORE and id_ in REGISTRO and REGISTRO[id_].get('status') != 'running':
            REGISTRO.pop(id_, None)
    task.add_done_callback(finished)
    return obtener(id_)


async def ejecutar_inline(data, *, runner, operation, actor, key=None):
    job = await iniciar(data, runner=runner, operation=operation, actor=actor, key=key)
    task = TASK_IDS.get(job['solicitud_id'])
    if task:
        await asyncio.shield(task)
    return obtener(job['solicitud_id'])


async def cancelar(id_):
    task = TASK_IDS.get(id_)
    if task:
        REGISTRO[id_]['cancel_requested'] = True
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        if id_ in REGISTRO and REGISTRO[id_]['estado'] in ('en_curso', 'en_cola'):
            REGISTRO[id_]['estado'] = 'cancelado'
            guardar(id_)
        TASK_IDS.pop(id_, None)
    return obtener(id_)


async def cerrar():
    global STORE
    for t in list(TAREAS):
        t.cancel()
    if TAREAS:
        await asyncio.gather(*list(TAREAS), return_exceptions=True)
    for id_, r in REGISTRO.items():
        if r['estado'] in ('en_curso', 'en_cola'):
            r['estado'] = 'interrumpido'
            guardar(id_)
    if STORE:
        STORE.close()
        STORE = None
    TASK_IDS.clear()
