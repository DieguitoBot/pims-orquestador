"""Adaptadores HTTP de prueba. Contratos definitivos sujetos a validación."""
from contextvars import ContextVar
from typing import Any

import httpx

from .config import agent_url, timeout_seconds
from .agent_specs import spec, gate
from .transport import auth_headers, bounded_request, validate_url
from .models import ResultadoAgente
from .contracts import RiskOutput, IncidentOutput

PATHS = {"incidentes": "/api/analizar", "riesgos": "/api/evaluar"}
ASYNC_WAIT_COMPLETION: ContextVar[bool] = ContextVar("pims_async_wait_completion", default=True)
REMOTE_JOB_CALLBACK: ContextVar[Any] = ContextVar("pims_remote_job_callback", default=None)


async def _ejecutar_http(
    agent_id: str, entrada: dict[str, Any], client: httpx.AsyncClient | None = None
) -> ResultadoAgente:
    if agent_id in {"terceros", "evidencias"}:
        from .consultations import consultar
        return await consultar(agent_id, entrada, client)
    if agent_id not in PATHS:
        return ResultadoAgente(agente=agent_id, estado="no_integrado", error="Adaptador no implementado")
    url = agent_url(agent_id)
    if not url:
        return ResultadoAgente(agente=agent_id, estado="no_configurado", error="Falta URL del agente")
    try:
        validate_url(url)
    except ValueError:
        return ResultadoAgente(agente=agent_id, estado="error", error="URL de servicio no permitida")
    headers = auth_headers(agent_id)
    async def enviar(c: httpx.AsyncClient):
        return await bounded_request(c, "POST", url + PATHS[agent_id], json=entrada,
            headers=headers, timeout=min(timeout_seconds(), spec(agent_id).timeout_seconds))
    try:
        if client is None:
            async with httpx.AsyncClient(timeout=timeout_seconds(), trust_env=False) as c:
                response = await enviar(c)
        else:
            response = await enviar(client)
        response.raise_for_status()
        try:
            data = response.json()
        except ValueError:
            return ResultadoAgente(agente=agent_id, estado="error", error="El agente no devolvió JSON")
        if isinstance(data, dict) and data.get("error"):
            return ResultadoAgente(agente=agent_id, estado="error",
                                   error="El agente informó un error en su respuesta.")
        (RiskOutput if agent_id == "riesgos" else IncidentOutput).model_validate(data)
        return ResultadoAgente(agente=agent_id, estado="completado", resultado=data)
    except (httpx.TimeoutException, TimeoutError):
        return ResultadoAgente(agente=agent_id, estado="error", error="Tiempo de espera agotado")
    except httpx.HTTPStatusError as e:
        return ResultadoAgente(agente=agent_id, estado="error", error=f"HTTP {e.response.status_code} del agente")
    except httpx.RequestError as e:
        return ResultadoAgente(agente=agent_id, estado="error", error=f"Conexión fallida: {type(e).__name__}")
    except ValueError:
        return ResultadoAgente(agente=agent_id, estado="incompatible", error="Respuesta inválida o demasiado grande")


async def ejecutar_http(agent_id, entrada, client=None, *, step_id="main",
                        on_remote_job=None, wait_for_completion=None):
    from .adapter_runtime import adapter_for, AsyncHTTPAdapter
    adapter = adapter_for(agent_id)
    if isinstance(adapter, AsyncHTTPAdapter):
        wait_flag = ASYNC_WAIT_COMPLETION.get() if wait_for_completion is None else wait_for_completion
        cb = REMOTE_JOB_CALLBACK.get() if on_remote_job is None else on_remote_job
        return await adapter.execute(
            entrada, client, step_id=step_id,
            on_remote_job=cb, wait_for_completion=wait_flag,
        )
    return await adapter.execute(entrada, client)
