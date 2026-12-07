"""Adaptadores independientes (síncronos y asíncronos). MCP pendiente de cliente real, sin subprocess."""
from abc import ABC, abstractmethod
import asyncio
import hashlib
import re
from time import time
from uuid import uuid4
import httpx
from pydantic import ValidationError
from .agent_specs import spec, gate
from .config import agent_url
from .contracts import Exchange, Provenance, Reference, DSARInput, RiskOutput, AsyncJobOutput
from .models import ResultadoAgente
from .tracing import trace
from .transport import bounded_request, auth_headers, validate_url, parse_retry_after

SAFE_JOB_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
UNCERTAIN_REMOTE_CODES = {
    "timeout_ollama_incierto",
    "timeout_envio_incierto",
    "worker_interrumpido",
    "tiempo_maximo_excedido",
    "trabajo_remoto_no_encontrado",
    "tiempo_espera_orquestador_excedido",
    "transporte_envio_incierto",
}


def deterministic_idempotency_key(execution_id: str, step_id: str, agent_id: str) -> str:
    """Genera una Idempotency-Key determinista por ejecución y paso (8-128 chars seguros)."""
    raw = f"{execution_id}\0{step_id}\0{agent_id}".encode("utf-8")
    digest = hashlib.sha256(raw).hexdigest()[:40]
    safe_agent = re.sub(r"[^A-Za-z0-9_-]", "", agent_id)[:20] or "agent"
    return f"pims.{safe_agent}.{digest}"


def canonical_status_for_estado(estado: str) -> str:
    """Mapea estados internos de adaptador a estados canónicos explícitos."""
    mapping = {
        "completado": "completed",
        "esperando_remoto": "waiting_remote_job",
        "no_configurado": "agent_unconfigured",
        "adapter_pending": "adapter_pending",
        "no_integrado": "adapter_pending",
        "maintenance": "waiting_for_agent",
        "disabled": "waiting_for_agent",
        "waiting_for_agent": "waiting_for_agent",
        "interrumpido": "interrupted",
        "cancelado": "cancelled",
        "en_curso": "running",
        "en_cola": "running",
    }
    return mapping.get(estado, "failed")


class AgentAdapter(ABC):
    def __init__(self, agent_id):
        self.agent_id = agent_id

    async def capabilities(self):
        item = spec(self.agent_id)
        return item.capabilities if item else []

    async def validate_contract(self):
        # Es una comprobación LOCAL de soporte, no una llamada remota.
        return {"supported": gate(self.agent_id) is None, "remote_validated": False,
                "contract_version": spec(self.agent_id).contract_version if spec(self.agent_id) else None}

    async def health(self, client=None):
        from .status import comprobar_agentes
        data = await comprobar_agentes(client)
        return next(a for a in data["agentes"] if a["id"] == self.agent_id)

    @abstractmethod
    async def execute(self, request, client=None):
        ...

    async def normalize_response(self, result, request=None):
        from .redaction import redact
        from .observations import record
        identity = trace.get() or {k: str(uuid4()) for k in ("request_id", "correlation_id", "execution_id")}
        status = canonical_status_for_estado(result.estado)
        result.resultado = redact(result.resultado)
        item = spec(self.agent_id)
        if item:
            record(self.agent_id, item, result, agent_url(self.agent_id))
        output = result.resultado if isinstance(result.resultado, dict) else {}
        approval = output.get("review_status", "not_verified_by_orchestrator")
        if not isinstance(approval, str):
            approval = "not_verified_by_orchestrator"
        if approval == "PENDIENTE_REVISION_AUDITOR":
            status = "waiting_for_human"
        references = []
        sources = output.get("evidence", []) if self.agent_id == "dsar" else output.get("fuentes_rag", [])
        for source in sources if isinstance(sources, list) else []:
            if isinstance(source, dict) and (source.get("source") or source.get("archivo")):
                references.append(Reference(source=str(source.get("source") or source["archivo"]),
                    document_id=str(source.get("source_id") or source.get("sha256") or source.get("id") or "") or None,
                    locator=str(source.get("section") or source.get("pagina") or "") or None))
        warnings = [
            "Respuesta atribuida al agente; no constituye aprobación institucional.",
            "El servicio nativo puede no conservar los identificadores HTTP de trazabilidad.",
        ]
        if status == "interrupted":
            warnings.append("Estado remoto incierto; conciliar el trabajo remoto antes de repetir.")
        elif status == "waiting_remote_job":
            warnings.append("Trabajo asíncrono en progreso en el agente remoto; consultar periódicamente hasta estado terminal.")
        envelope = Exchange(**identity, agent_id=self.agent_id, status=status,
            input=redact(request or {}), output=result.resultado, references=references,
            errors=[result.error] if result.error else [],
            provenance=[Provenance(kind="user_provided", source="request"),
                Provenance(kind="pending", source=self.agent_id, approval_status=approval,
                    identifiers={"inspected_source_commit": item.source_commit} if item else {})],
            warnings=warnings)
        result.contrato = envelope.model_dump(mode="json")
        return result


class PendingAdapter(AgentAdapter):
    async def execute(self, request, client=None):
        return await self.normalize_response(ResultadoAgente(agente=self.agent_id,
            estado=gate(self.agent_id) or "adapter_pending",
            error="Adaptador o protocolo pendiente; no se ejecutó ninguna herramienta"), request)


class LegacyHTTPAdapter(AgentAdapter):
    async def execute(self, request, client=None):
        from .adapters import _ejecutar_http
        if gate(self.agent_id):
            return await PendingAdapter(self.agent_id).execute(request, client)
        return await self.normalize_response(await _ejecutar_http(self.agent_id, request, client), request)


class DSARAdapter(AgentAdapter):
    async def execute(self, request, client=None):
        if gate(self.agent_id):
            return await PendingAdapter(self.agent_id).execute(request, client)
        try:
            payload = DSARInput.model_validate(request).model_dump()
        except ValidationError:
            return await self.normalize_response(ResultadoAgente(agente=self.agent_id,
                estado="requiere_datos", error="DSAR requiere case, scope y history válidos"))
        url = agent_url(self.agent_id)
        if not url:
            return await self.normalize_response(ResultadoAgente(agente=self.agent_id,
                estado="no_configurado", error="Falta URL del agente"))
        async def call(c):
            validate_url(url)
            r = await bounded_request(c, "POST", url + "/api/case-analysis",
                json=payload, headers=auth_headers(self.agent_id), timeout=spec(self.agent_id).timeout_seconds)
            r.raise_for_status()
            data = r.json()
            output = data.get("data") if isinstance(data, dict) else None
            if data.get("status") != "success" or not isinstance(output, dict):
                raise ValueError()
            if (not isinstance(output.get("answer"), str) or not isinstance(output.get("evidence"), list)
                    or not isinstance(output.get("citations"), list) or not isinstance(output.get("mode"), str)):
                raise ValueError()
            return ResultadoAgente(agente=self.agent_id, estado="completado", resultado=output)
        try:
            if client is None:
                async with httpx.AsyncClient(trust_env=False) as c:
                    result = await call(c)
            else:
                result = await call(client)
        except (ValueError, AttributeError, TypeError):
            result = ResultadoAgente(agente=self.agent_id, estado="incompatible", error="Contrato DSAR incompatible")
        except (httpx.HTTPError, TimeoutError):
            result = ResultadoAgente(agente=self.agent_id, estado="error",
                error="DSAR no completó la operación; verificar disponibilidad y credencial service")
        return await self.normalize_response(result, request)


class AsyncHTTPAdapter(AgentAdapter):
    """Adaptador HTTP asíncrono (202 + sondeo + reconciliación + cancelación explícita)."""

    def _config(self):
        item = spec(self.agent_id)
        if item is None or item.async_config is None:
            raise ValueError("Configuración asíncrona ausente")
        return item, item.async_config

    def _safe_job_id(self, job_id: str | None) -> str:
        if not isinstance(job_id, str) or not SAFE_JOB_ID_RE.fullmatch(job_id):
            raise ValueError("Identificador de trabajo remoto inválido")
        return job_id

    def _extract_error_meta(self, response: httpx.Response) -> tuple[str | None, str | None]:
        try:
            data = response.json()
        except ValueError:
            return None, None
        if not isinstance(data, dict):
            return None, None
        codigo = data.get("codigo") or data.get("codigo_error")
        msg = data.get("error") or data.get("detail")
        return (str(codigo)[:80] if isinstance(codigo, str) else None,
                str(msg)[:300] if isinstance(msg, str) else None)

    def _build_remote_meta(self, job: AsyncJobOutput, *, step_id: str, idempotency_key: str | None,
                           http_status: int, retry_after: float | None,
                           existing: dict | None = None) -> dict:
        now = time()
        base = dict(existing or {})
        cfg = self._config()[1]
        poll_delay = retry_after if retry_after is not None else cfg.poll_interval_seconds
        base.update({
            "agent_id": self.agent_id,
            "step_id": step_id,
            "trabajo_id": job.trabajo_id,
            "estado_remoto": job.estado,
            "reutilizado": bool(job.reutilizado),
            "evaluacion_id": job.evaluacion_id,
            "evaluacion_objetivo_id": job.evaluacion_objetivo_id,
            "reporte_url": job.reporte_url,
            "codigo_error": job.codigo_error,
            "detalle_estado": job.detalle_estado,
            "duracion_segundos": job.duracion_segundos,
            "cancelacion_solicitada": bool(job.cancelacion_solicitada),
            "cancelacion_remota_confirmada": job.cancelacion_remota_confirmada,
            "inferencia_iniciada": job.inferencia_iniciada,
            "incierto": job.estado == "interrumpido" or (job.codigo_error in UNCERTAIN_REMOTE_CODES),
            "last_http_status": http_status,
            "retry_after_seconds": retry_after,
            "poll_interval_seconds": cfg.poll_interval_seconds,
            "max_poll_seconds": cfg.max_poll_seconds,
            "next_poll_at": now + poll_delay if job.estado in ("pendiente", "en_curso") else None,
            "updated_at": now,
        })
        base.setdefault("submitted_at", now)
        base.setdefault("poll_attempts", 0)
        if idempotency_key:
            base["idempotency_key"] = idempotency_key
        if isinstance(job.trazabilidad, dict):
            base["trazabilidad_remota"] = job.trazabilidad
        return base

    def _interpret_job(self, job: AsyncJobOutput, *, step_id: str, idempotency_key: str | None,
                       http_status: int, retry_after: float | None,
                       existing: dict | None = None) -> ResultadoAgente:
        meta = self._build_remote_meta(
            job, step_id=step_id, idempotency_key=idempotency_key,
            http_status=http_status, retry_after=retry_after, existing=existing,
        )
        if job.estado in ("pendiente", "en_curso"):
            return ResultadoAgente(
                agente=self.agent_id,
                estado="esperando_remoto",
                resultado={"trabajo_remoto": meta},
            )
        if job.estado == "completado":
            payload = job.resultado
            if not isinstance(payload, dict):
                return ResultadoAgente(
                    agente=self.agent_id,
                    estado="incompatible",
                    resultado={"trabajo_remoto": meta},
                    error="El trabajo remoto terminó sin resultado estructurado válido",
                )
            if payload.get("error"):
                return ResultadoAgente(
                    agente=self.agent_id,
                    estado="error",
                    resultado={"trabajo_remoto": meta},
                    error="El agente informó un error en el resultado final",
                )
            if self.agent_id == "riesgos":
                try:
                    RiskOutput.model_validate(payload)
                except ValidationError:
                    return ResultadoAgente(
                        agente=self.agent_id,
                        estado="incompatible",
                        resultado={"trabajo_remoto": meta},
                        error="El resultado final de Riesgos no cumple el contrato RiskOutput",
                    )
            enriched = dict(payload)
            enriched["trabajo_remoto"] = meta
            return ResultadoAgente(agente=self.agent_id, estado="completado", resultado=enriched)
        if job.estado == "cancelado":
            meta["cancelacion_remota_confirmada"] = True
            return ResultadoAgente(
                agente=self.agent_id,
                estado="cancelado",
                resultado={"trabajo_remoto": meta},
                error=job.error or "Trabajo remoto cancelado antes de completarse.",
            )
        if job.estado == "interrumpido":
            meta["incierto"] = True
            code = job.codigo_error or "interrumpido_remoto"
            msg = job.error or f"Trabajo remoto interrumpido ({code}); estado de inferencia incierto. Conciliar antes de repetir."
            return ResultadoAgente(
                agente=self.agent_id,
                estado="interrumpido",
                resultado={"trabajo_remoto": meta},
                error=msg,
            )
        code = job.codigo_error or "fallo_remoto"
        msg = job.error or f"Trabajo remoto fallido ({code})."
        return ResultadoAgente(
            agente=self.agent_id,
            estado="error",
            resultado={"trabajo_remoto": meta},
            error=msg,
        )

    def _classify_http_error(self, response: httpx.Response, *, context: str,
                             step_id: str, idempotency_key: str | None = None,
                             existing: dict | None = None) -> ResultadoAgente:
        code = response.status_code
        remote_code, remote_msg = self._extract_error_meta(response)
        retry_after = parse_retry_after(response.headers.get("Retry-After"), default=5.0) if "Retry-After" in response.headers else None
        meta = dict(existing or {})
        meta.update({
            "agent_id": self.agent_id,
            "step_id": step_id,
            "last_http_status": code,
            "retry_after_seconds": retry_after,
            "updated_at": time(),
        })
        if idempotency_key:
            meta["idempotency_key"] = idempotency_key
        if code in (400, 422):
            meta["codigo_error"] = remote_code or "solicitud_invalida"
            return ResultadoAgente(agente=self.agent_id, estado="error", resultado={"trabajo_remoto": meta},
                                   error=f"HTTP {code}: entrada o trazabilidad rechazada por el agente.")
        if code == 401:
            meta["codigo_error"] = remote_code or "no_autenticado"
            return ResultadoAgente(agente=self.agent_id, estado="error", resultado={"trabajo_remoto": meta},
                                   error="HTTP 401: autenticación rechazada por el agente remoto.")
        if code == 403:
            meta["codigo_error"] = remote_code or "acceso_denegado"
            return ResultadoAgente(agente=self.agent_id, estado="error", resultado={"trabajo_remoto": meta},
                                   error="HTTP 403: permiso u origen rechazado por el agente remoto.")
        if code == 404:
            if context == "poll":
                meta["codigo_error"] = remote_code or "trabajo_remoto_no_encontrado"
                meta["incierto"] = True
                return ResultadoAgente(agente=self.agent_id, estado="interrumpido", resultado={"trabajo_remoto": meta},
                                       error="HTTP 404: trabajo remoto no encontrado durante conciliación; revisar historial del agente.")
            meta["codigo_error"] = remote_code or "endpoint_no_encontrado"
            return ResultadoAgente(agente=self.agent_id, estado="incompatible", resultado={"trabajo_remoto": meta},
                                   error="HTTP 404: ruta asíncrona no disponible en el agente remoto.")
        if code == 409:
            meta["codigo_error"] = remote_code or "conflicto_remoto"
            return ResultadoAgente(agente=self.agent_id, estado="error", resultado={"trabajo_remoto": meta},
                                   error=f"HTTP 409: conflicto de idempotencia o estado en el agente ({meta['codigo_error']}).")
        if code == 429:
            meta["codigo_error"] = remote_code or "cola_saturada"
            wait_hint = f" Reintentar tras {int(retry_after)} s." if retry_after else ""
            if context == "poll":
                meta["next_poll_at"] = time() + (retry_after or 15.0)
                return ResultadoAgente(agente=self.agent_id, estado="esperando_remoto", resultado={"trabajo_remoto": meta})
            return ResultadoAgente(agente=self.agent_id, estado="error", resultado={"trabajo_remoto": meta},
                                   error=f"HTTP 429: capacidad o cola saturada en el agente.{wait_hint}")
        if code == 503:
            meta["codigo_error"] = remote_code or "servicio_no_disponible"
            wait_hint = f" Esperar {int(retry_after)} s." if retry_after else ""
            if context == "poll":
                meta["next_poll_at"] = time() + (retry_after or 10.0)
                return ResultadoAgente(agente=self.agent_id, estado="esperando_remoto", resultado={"trabajo_remoto": meta})
            return ResultadoAgente(agente=self.agent_id, estado="error", resultado={"trabajo_remoto": meta},
                                   error=f"HTTP 503: agente o base de datos temporalmente no disponible.{wait_hint}")
        meta["codigo_error"] = remote_code or f"http_{code}"
        detail = f" ({remote_msg})" if remote_msg else ""
        return ResultadoAgente(agente=self.agent_id, estado="error", resultado={"trabajo_remoto": meta},
                               error=f"HTTP {code} del agente remoto{detail}")

    async def submit(self, request, *, step_id: str = "main", client=None) -> ResultadoAgente:
        if gate(self.agent_id):
            return await PendingAdapter(self.agent_id).execute(request, client)
        url = agent_url(self.agent_id)
        if not url:
            return await self.normalize_response(
                ResultadoAgente(agente=self.agent_id, estado="no_configurado", error="Falta URL del agente"), request
            )
        try:
            validate_url(url)
            _, cfg = self._config()
        except ValueError:
            return await self.normalize_response(
                ResultadoAgente(agente=self.agent_id, estado="error", error="URL o configuración asíncrona no permitida"), request
            )
        identity = trace.get() or {k: str(uuid4()) for k in ("request_id", "correlation_id", "execution_id")}
        idem_key = deterministic_idempotency_key(str(identity["execution_id"]), step_id, self.agent_id)
        headers = auth_headers(self.agent_id)
        headers["Idempotency-Key"] = idem_key

        async def _send(c: httpx.AsyncClient):
            return await bounded_request(
                c, "POST", url + cfg.submit_path, json=request, headers=headers,
                timeout=cfg.http_timeout_seconds, max_response=cfg.max_response_bytes,
            )

        try:
            if client is None:
                async with httpx.AsyncClient(timeout=cfg.http_timeout_seconds, trust_env=False) as c:
                    response = await _send(c)
            else:
                response = await _send(client)
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:
            result = ResultadoAgente(
                agente=self.agent_id, estado="error",
                error=f"Conexión fallida antes de iniciar el trabajo remoto: {type(e).__name__}",
                resultado={"trabajo_remoto": {"agent_id": self.agent_id, "step_id": step_id,
                                              "idempotency_key": idem_key, "incierto": False,
                                              "codigo_error": "conexion_fallida"}},
            )
            return await self.normalize_response(result, request)
        except (httpx.TimeoutException, TimeoutError):
            result = ResultadoAgente(
                agente=self.agent_id, estado="interrumpido",
                error="Tiempo de espera agotado al enviar solicitud asíncrona; estado remoto incierto. Conciliar antes de repetir.",
                resultado={"trabajo_remoto": {"agent_id": self.agent_id, "step_id": step_id,
                                              "estado_remoto": "incierto", "idempotency_key": idem_key,
                                              "incierto": True, "codigo_error": "timeout_envio_incierto"}},
            )
            return await self.normalize_response(result, request)
        except httpx.RequestError as e:
            result = ResultadoAgente(
                agente=self.agent_id, estado="interrumpido",
                error=f"Error de transporte tras enviar solicitud ({type(e).__name__}); estado remoto incierto. Conciliar antes de repetir.",
                resultado={"trabajo_remoto": {"agent_id": self.agent_id, "step_id": step_id,
                                              "estado_remoto": "incierto", "idempotency_key": idem_key,
                                              "incierto": True, "codigo_error": "transporte_envio_incierto"}},
            )
            return await self.normalize_response(result, request)
        except ValueError:
            result = ResultadoAgente(agente=self.agent_id, estado="incompatible",
                                     error="Respuesta inválida o demasiado grande")
            return await self.normalize_response(result, request)

        if response.status_code not in (200, 202):
            result = self._classify_http_error(response, context="submit", step_id=step_id, idempotency_key=idem_key)
            return await self.normalize_response(result, request)

        try:
            data = response.json()
        except ValueError:
            return await self.normalize_response(
                ResultadoAgente(agente=self.agent_id, estado="error", error="El agente no devolvió JSON"), request
            )
        if not isinstance(data, dict):
            return await self.normalize_response(
                ResultadoAgente(agente=self.agent_id, estado="incompatible", error="Respuesta JSON incompatible"), request
            )
        if data.get("error") and "trabajo_id" not in data:
            return await self.normalize_response(
                ResultadoAgente(agente=self.agent_id, estado="error", error="El agente informó un error en su respuesta."), request
            )

        retry_after = parse_retry_after(response.headers.get("Retry-After"), default=cfg.poll_interval_seconds) if "Retry-After" in response.headers else None
        if response.status_code == 202 or "trabajo_id" in data:
            try:
                job = AsyncJobOutput.model_validate(data)
            except ValidationError:
                return await self.normalize_response(
                    ResultadoAgente(agente=self.agent_id, estado="incompatible",
                                    error="Respuesta asíncrona no cumple el contrato de trabajo remoto"), request
                )
            result = self._interpret_job(
                job, step_id=step_id, idempotency_key=idem_key,
                http_status=response.status_code, retry_after=retry_after,
            )
            return await self.normalize_response(result, request)

        # Compatibilidad opcional si un servicio en pruebas responde HTTP 200 síncrono directo con RiskOutput
        if self.agent_id == "riesgos":
            try:
                RiskOutput.model_validate(data)
            except ValidationError:
                return await self.normalize_response(
                    ResultadoAgente(agente=self.agent_id, estado="incompatible",
                                    error="Respuesta 200 sin trabajo_id ni RiskOutput válido"), request
                )
        return await self.normalize_response(
            ResultadoAgente(agente=self.agent_id, estado="completado", resultado=data), request
        )

    async def poll_once(self, remote_job: dict, *, client=None, request=None) -> ResultadoAgente:
        step_id = str(remote_job.get("step_id") or "main")
        idem_key = remote_job.get("idempotency_key")
        url = agent_url(self.agent_id)
        if not url:
            return await self.normalize_response(
                ResultadoAgente(agente=self.agent_id, estado="no_configurado",
                                resultado={"trabajo_remoto": remote_job}, error="Falta URL del agente"), request
            )
        try:
            validate_url(url)
            _, cfg = self._config()
            job_id = self._safe_job_id(remote_job.get("trabajo_id"))
        except ValueError:
            return await self.normalize_response(
                ResultadoAgente(agente=self.agent_id, estado="incompatible",
                                resultado={"trabajo_remoto": remote_job},
                                error="Identificador o ruta de trabajo remoto inválida"), request
            )

        submitted_at = float(remote_job.get("submitted_at") or time())
        max_poll = float(remote_job.get("max_poll_seconds") or cfg.max_poll_seconds)
        if (time() - submitted_at) > max_poll:
            meta = dict(remote_job)
            meta.update({
                "estado_remoto": "incierto",
                "incierto": True,
                "codigo_error": "tiempo_espera_orquestador_excedido",
                "next_poll_at": None,
                "updated_at": time(),
            })
            return await self.normalize_response(
                ResultadoAgente(
                    agente=self.agent_id, estado="interrumpido", resultado={"trabajo_remoto": meta},
                    error="Tiempo máximo de espera del orquestador agotado; el trabajo remoto podría continuar. Conciliar manualmente.",
                ), request
            )

        status_path = cfg.status_path_template.format(trabajo_id=job_id)
        headers = auth_headers(self.agent_id)
        updated_meta = dict(remote_job)
        updated_meta["poll_attempts"] = int(updated_meta.get("poll_attempts") or 0) + 1

        async def _get(c: httpx.AsyncClient):
            return await bounded_request(
                c, "GET", url + status_path, headers=headers,
                timeout=cfg.http_timeout_seconds, max_response=cfg.max_response_bytes,
            )

        try:
            if client is None:
                async with httpx.AsyncClient(timeout=cfg.http_timeout_seconds, trust_env=False) as c:
                    response = await _get(c)
            else:
                response = await _get(client)
        except (httpx.RequestError, TimeoutError) as e:
            updated_meta["last_poll_error"] = type(e).__name__
            updated_meta["next_poll_at"] = time() + min(30.0, cfg.poll_interval_seconds * 2)
            updated_meta["updated_at"] = time()
            return await self.normalize_response(
                ResultadoAgente(agente=self.agent_id, estado="esperando_remoto",
                                resultado={"trabajo_remoto": updated_meta}), request
            )
        except ValueError:
            return await self.normalize_response(
                ResultadoAgente(agente=self.agent_id, estado="incompatible",
                                resultado={"trabajo_remoto": updated_meta},
                                error="Respuesta de sondeo inválida o demasiado grande"), request
            )

        if response.status_code != 200:
            result = self._classify_http_error(
                response, context="poll", step_id=step_id,
                idempotency_key=idem_key, existing=updated_meta,
            )
            return await self.normalize_response(result, request)

        try:
            data = response.json()
            job = AsyncJobOutput.model_validate(data)
        except (ValueError, ValidationError):
            return await self.normalize_response(
                ResultadoAgente(agente=self.agent_id, estado="incompatible",
                                resultado={"trabajo_remoto": updated_meta},
                                error="Respuesta de estado asíncrono inválida"), request
            )

        retry_after = parse_retry_after(response.headers.get("Retry-After"), default=cfg.poll_interval_seconds) if "Retry-After" in response.headers else None
        result = self._interpret_job(
            job, step_id=step_id, idempotency_key=idem_key,
            http_status=response.status_code, retry_after=retry_after, existing=updated_meta,
        )
        return await self.normalize_response(result, request)

    async def cancel_remote(self, remote_job: dict, *, client=None) -> dict:
        url = agent_url(self.agent_id)
        if not url:
            return {"ok": False, "http_status": None, "cancelacion_remota_confirmada": False,
                    "error": "Falta URL del agente remoto."}
        try:
            validate_url(url)
            _, cfg = self._config()
            job_id = self._safe_job_id(remote_job.get("trabajo_id"))
        except ValueError as exc:
            return {"ok": False, "http_status": None, "cancelacion_remota_confirmada": False,
                    "error": str(exc)}
        cancel_path = cfg.cancel_path_template.format(trabajo_id=job_id)
        headers = auth_headers(self.agent_id)

        async def _post(c: httpx.AsyncClient):
            return await bounded_request(
                c, "POST", url + cancel_path, headers=headers,
                timeout=cfg.http_timeout_seconds, max_response=cfg.max_response_bytes,
            )

        try:
            if client is None:
                async with httpx.AsyncClient(timeout=cfg.http_timeout_seconds, trust_env=False) as c:
                    response = await _post(c)
            else:
                response = await _post(client)
        except (httpx.RequestError, TimeoutError, ValueError) as e:
            return {"ok": False, "http_status": None, "cancelacion_remota_confirmada": False,
                    "error": f"No se pudo contactar al agente para cancelar ({type(e).__name__})."}

        retry_after = parse_retry_after(response.headers.get("Retry-After"), default=5.0) if "Retry-After" in response.headers else None
        if response.status_code in (200, 202):
            try:
                data = response.json()
                job = AsyncJobOutput.model_validate(data)
            except (ValueError, ValidationError):
                return {"ok": False, "http_status": response.status_code,
                        "cancelacion_remota_confirmada": False,
                        "error": "Respuesta de cancelación remota inválida."}
            interpreted = self._interpret_job(
                job, step_id=str(remote_job.get("step_id") or "main"),
                idempotency_key=remote_job.get("idempotency_key"),
                http_status=response.status_code, retry_after=retry_after, existing=remote_job,
            )
            confirmed = job.estado == "cancelado" or bool(job.cancelacion_remota_confirmada)
            return {
                "ok": True,
                "http_status": response.status_code,
                "estado_remoto": job.estado,
                "cancelacion_solicitada": bool(job.cancelacion_solicitada or response.status_code == 202),
                "cancelacion_remota_confirmada": confirmed,
                "inferencia_iniciada": bool(job.inferencia_iniciada) if job.inferencia_iniciada is not None else (response.status_code == 202),
                "retry_after_seconds": retry_after,
                "resultado_interpretado": interpreted,
            }

        remote_code, remote_msg = self._extract_error_meta(response)
        return {
            "ok": False,
            "http_status": response.status_code,
            "cancelacion_remota_confirmada": False,
            "codigo_error": remote_code or f"http_{response.status_code}",
            "retry_after_seconds": retry_after,
            "error": remote_msg or f"HTTP {response.status_code} al solicitar cancelación remota.",
        }

    async def execute(self, request, client=None, *, step_id: str = "main",
                      on_remote_job=None, wait_for_completion: bool = True):
        submitted = await self.submit(request, step_id=step_id, client=client)
        if submitted.estado != "esperando_remoto":
            return submitted
        remote_meta = (submitted.resultado or {}).get("trabajo_remoto", {})
        if on_remote_job is not None:
            await on_remote_job(remote_meta)
        if not wait_for_completion:
            return submitted
        _, cfg = self._config()
        current = submitted
        while current.estado == "esperando_remoto":
            meta = (current.resultado or {}).get("trabajo_remoto", {})
            next_at = meta.get("next_poll_at")
            delay = max(0.05, float(next_at - time())) if isinstance(next_at, (int, float)) else cfg.poll_interval_seconds
            await asyncio.sleep(min(delay, 60.0))
            current = await self.poll_once(meta, client=client, request=request)
            if on_remote_job is not None:
                updated_meta = (current.resultado or {}).get("trabajo_remoto")
                if isinstance(updated_meta, dict):
                    await on_remote_job(updated_meta)
        return current


def adapter_for(agent_id):
    item = spec(agent_id)
    cls = PendingAdapter if not item or gate(agent_id) else {
        "legacy": LegacyHTTPAdapter,
        "dsar": DSARAdapter,
        "async_http": AsyncHTTPAdapter,
    }.get(item.adapter, PendingAdapter)
    return cls(agent_id)
