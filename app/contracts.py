"""Sobre local v1. No se impone este formato a los servicios nativos."""
from datetime import datetime, timezone
from typing import Any, Literal
from uuid import UUID, uuid4
from pydantic import BaseModel, ConfigDict, Field, model_validator

AgentState = Literal["registered", "not_configured", "adapter_pending", "offline",
                     "online", "degraded", "incompatible", "maintenance", "disabled"]
ExecutionState = Literal[
    "running",
    "waiting_remote_job",
    "completed",
    "partially_completed",
    "failed",
    "waiting_for_agent",
    "agent_unconfigured",
    "adapter_pending",
    "waiting_for_human",
    "cancelled",
    "interrupted",
]

RemoteJobTerminalState = Literal["completado", "fallido", "interrumpido", "cancelado"]
RemoteJobState = Literal["pendiente", "en_curso", "completado", "fallido", "interrumpido", "cancelado"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Reference(StrictModel):
    source: str
    document_id: str | None = None
    standard: str | None = None
    edition: str | None = None
    version: str | None = None
    locator: str | None = None
    verified: bool = False


class Provenance(StrictModel):
    kind: Literal["observed", "user_provided", "model_inference", "recommendation",
                  "human_decision", "confirmed", "pending"]
    source: str
    identifiers: dict[str, str] = Field(default_factory=dict)
    approval_status: str | None = None


class Exchange(StrictModel):
    request_id: UUID = Field(default_factory=uuid4)
    correlation_id: UUID = Field(default_factory=uuid4)
    execution_id: UUID = Field(default_factory=uuid4)
    agent_id: str
    contract_version: Literal["1.0"] = "1.0"
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    status: ExecutionState
    input: dict[str, Any] = Field(default_factory=dict)
    output: Any = None
    provenance: list[Provenance] = Field(default_factory=list)
    references: list[Reference] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


class DSARHistory(StrictModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)


class DSARInput(StrictModel):
    case: str = Field(min_length=3, max_length=4000)
    scope: Literal["normativa", "pims", "registros"] = "normativa"
    history: list[DSARHistory] = Field(default_factory=list, max_length=8)


class RiskOutput(BaseModel):
    model_config = ConfigDict(extra="allow", strict=True)
    puntaje: int | None = Field(default=None, ge=1, le=25)
    experimento_id: str | int | None = None

    @model_validator(mode="after")
    def has_result(self):
        if self.puntaje is None and not self.experimento_id:
            raise ValueError("Resultado de riesgos ausente")
        return self


class IncidentOutput(BaseModel):
    model_config = ConfigDict(extra="allow", strict=True)
    evento: str | None = None
    categoria: str | None = None
    resumen: str | None = None
    clasificacion: str | None = None

    @model_validator(mode="after")
    def has_result(self):
        if not any((self.evento, self.categoria, self.resumen, self.clasificacion)):
            raise ValueError("Resultado de incidente ausente")
        return self


class AsyncJobOutput(BaseModel):
    """Respuesta del contrato asíncrono del agente remoto (p. ej. Riesgos V3)."""
    model_config = ConfigDict(extra="allow")
    trabajo_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,128}$")
    estado: RemoteJobState
    reutilizado: bool = False
    evaluacion_id: str | None = None
    evaluacion_objetivo_id: str | None = None
    consulta_url: str | None = None
    cancelar_url: str | None = None
    reporte_url: str | None = None
    codigo_error: str | None = None
    error: str | None = None
    detalle_estado: str | None = None
    duracion_segundos: float | None = None
    cancelacion_solicitada: bool = False
    cancelacion_remota_confirmada: bool | None = None
    inferencia_iniciada: bool | None = None
    resultado: Any = None
    trazabilidad: dict[str, Any] | None = None
