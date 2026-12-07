"""Comprobaciones de conectividad HTTP; no ejecutan evaluaciones ni inician agentes."""
import asyncio
from datetime import datetime, timezone
from urllib.parse import urlsplit

import httpx

from .config import agent_url, agent_token
from .registry import AGENTS
from .agent_specs import specs, gate
from .transport import validate_url, bounded_request, auth_headers
from .observations import evidence


def url_publica(agent_id):
    url = agent_url(agent_id)
    if not url: return None
    try:
        validate_url(url)
        return url
    except ValueError:
        return None


def catalogo():
    result = []
    for id_, item in specs().items():
        datos = dict(AGENTS.get(id_, {"nombre": id_, "integracion": "pendiente"}))
        if item.name:
            datos["nombre"] = item.name
        if item.adapter == "dsar":
            datos["integracion"] = "adaptador_http"
        elif item.adapter == "async_http":
            datos["integracion"] = "adaptador_asincrono"
        blocked = gate(id_)
        state = blocked or ("registered" if agent_url(id_) else "not_configured")
        observed = evidence(id_, item, agent_url(id_))
        if observed.get("incompatible") and not blocked:
            state = "incompatible"
        result.append(dict(id=id_, **datos, configurado=bool(agent_url(id_)),
            interfaz_url=url_publica(id_), conectividad="sin_comprobar", state=state,
            execution_mode=item.execution_mode,
            capabilities=item.capabilities, contract_version=item.contract_version,
            source_commit=item.source_commit, adapter_implemented=item.adapter != "pending",
            reachable=None, authenticated=observed.get("authenticated"), contract_validated=observed.get("contract_validated", False),
            operation_succeeded=observed.get("operation_succeeded"), last_operation_at=observed.get("checked_at")))
    return result


async def comprobar_agentes(client=None):
    async def comprobar(c, agente):
        if gate(agente["id"]):
            return dict(agente, conectividad="pendiente", detalle="Adaptador pendiente de implementación.")
        if not agent_url(agente["id"]):
            return dict(agente, state="not_configured", conectividad="sin_configurar", detalle="Configura la URL en el .env del orquestador.")
        if not agente["interfaz_url"]:
            return dict(agente, state="incompatible", conectividad="error", detalle="URL HTTP de configuración no válida.")
        headers = auth_headers(agente["id"])
        ruta = specs()[agente["id"]].health_path
        if not ruta:
            return dict(agente, state="degraded", detalle="Sin sonda acordada")
        try:
            respuesta = await bounded_request(c, "GET", agent_url(agente["id"]) + ruta, headers=headers, timeout=3)
            estado = "responde" if respuesta.is_success else "error"
            validated = agente["contract_validated"] and agente["authenticated"] is True and respuesta.is_success
            return dict(agente, conectividad=estado, reachable=True,
                state="incompatible" if respuesta.status_code in (404, 405) or agente["state"] == "incompatible" else "online" if validated else "degraded",
                authenticated=False if respuesta.status_code in (401, 403) else agente["authenticated"],
                detalle=f"HTTP {respuesta.status_code}. Autenticación, contrato de operación y corpus no acreditados por esta sonda.")
        except (httpx.RequestError, TimeoutError, OSError):
            return dict(agente, state="offline", reachable=False, conectividad="no_responde", detalle="No se pudo contactar al servicio en 3 segundos. Comprueba su dirección y arranque.")
        except ValueError:
            return dict(agente, state="incompatible", conectividad="error", detalle="Respuesta inválida o excesiva")
    if client is None:
        async with httpx.AsyncClient(trust_env=False) as c:
            agentes = await asyncio.gather(*(comprobar(c, a) for a in catalogo()))
    else:
        agentes = await asyncio.gather(*(comprobar(client, a) for a in catalogo()))
    return {"comprobado": datetime.now(timezone.utc).isoformat(), "agentes": agentes}
