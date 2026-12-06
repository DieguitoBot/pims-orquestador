"""Adaptadores independientes. MCP pendiente de cliente real, sin subprocess."""
from abc import ABC, abstractmethod
from uuid import uuid4
import httpx
from pydantic import ValidationError
from .agent_specs import spec, gate
from .config import agent_url
from .contracts import Exchange, Provenance, Reference, DSARInput
from .models import ResultadoAgente
from .tracing import trace
from .transport import bounded_request, auth_headers, validate_url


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
        good = result.estado == "completado"
        status = "completed" if good else "waiting_for_agent" if result.estado in (
            "no_configurado", "no_integrado", "adapter_pending", "maintenance", "disabled") else "failed"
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
        envelope = Exchange(**identity, agent_id=self.agent_id, status=status,
            input=redact(request or {}), output=result.resultado, references=references,
            errors=[result.error] if result.error else [],
            provenance=[Provenance(kind="user_provided", source="request"),
                Provenance(kind="pending", source=self.agent_id, approval_status=approval,
                    identifiers={"inspected_source_commit": item.source_commit} if item else {})],
            warnings=["Respuesta atribuida al agente; no constituye aprobación institucional.",
                      "El servicio nativo puede no conservar los identificadores HTTP de trazabilidad."])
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


def adapter_for(agent_id):
    item = spec(agent_id)
    cls = PendingAdapter if not item or gate(agent_id) else {
        "legacy": LegacyHTTPAdapter, "dsar": DSARAdapter}.get(item.adapter, PendingAdapter)
    return cls(agent_id)
