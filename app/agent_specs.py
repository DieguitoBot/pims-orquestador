"""Registro declarativo local: no importa código ni descarga contratos."""
import json
import os
from pathlib import Path
from typing import Literal
from pydantic import Field, field_validator, model_validator
from .contracts import StrictModel

ROOT = Path(__file__).resolve().parents[1]


def _validate_relative_path(path: str | None, *, require_job_placeholder: bool = False) -> str | None:
    if path is None:
        return None
    if (not path.startswith("/") or path.startswith("//")
            or any(c in path for c in ("?", "#", "..", "\\", "%"))):
        raise ValueError("Ruta relativa inválida")
    if require_job_placeholder and "{trabajo_id}" not in path:
        raise ValueError("La plantilla de ruta debe incluir {trabajo_id}")
    return path


class AsyncAdapterConfig(StrictModel):
    submit_path: str
    status_path_template: str
    cancel_path_template: str
    list_path: str | None = None
    poll_interval_seconds: float = Field(default=5.0, ge=0.05, le=60.0)
    max_poll_seconds: float = Field(default=1800.0, ge=1.0, le=7200.0)
    http_timeout_seconds: float = Field(default=30.0, ge=1.0, le=120.0)
    max_response_bytes: int = Field(default=2_000_000, ge=1024, le=10_000_000)

    @field_validator("submit_path", "list_path")
    @classmethod
    def safe_static_path(cls, path):
        return _validate_relative_path(path)

    @field_validator("status_path_template", "cancel_path_template")
    @classmethod
    def safe_template_path(cls, path):
        return _validate_relative_path(path, require_job_placeholder=True)


class AgentSpec(StrictModel):
    id: str = Field(pattern=r"^[a-z][a-z0-9_]{0,39}$")
    name: str | None = None
    enabled: bool = True
    maintenance: bool = False
    protocol: Literal["http", "mcp_stdio", "mcp_http"] = "http"
    adapter: Literal["legacy", "dsar", "async_http", "pending"] = "pending"
    execution_mode: Literal["sync", "async"] = "sync"
    contract_version: str = "1.0"
    source_commit: str = Field(pattern=r"^[a-f0-9]{40}$")
    deployment_mode: Literal["external", "private_bridge"] = "external"
    base_url_env: str = Field(pattern=r"^[A-Z][A-Z0-9_]+$")
    token_env: str = Field(pattern=r"^[A-Z][A-Z0-9_]+$")
    auth_type: Literal["none", "bearer", "api_key", "session"] = "bearer"
    health_path: str | None = None
    timeout_seconds: float = Field(default=120, ge=1, le=300)
    capabilities: list[str] = Field(default_factory=list)
    async_config: AsyncAdapterConfig | None = None

    @field_validator("health_path")
    @classmethod
    def safe_path(cls, path):
        return _validate_relative_path(path)

    @model_validator(mode="after")
    def validate_async_mode(self):
        if (self.adapter == "async_http" or self.execution_mode == "async") and self.async_config is None:
            raise ValueError("Agente asíncrono requiere async_config")
        return self


def specs():
    path = Path(os.getenv("PIMS_REGISTRY_FILE", str(ROOT / "config/agents.json")))
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("registry_version") != "1.0":
        raise ValueError("Versión de registro no soportada")
    items = [AgentSpec.model_validate(item) for item in data["agents"]]
    if len({a.id for a in items}) != len(items):
        raise ValueError("ID de agente duplicado")
    return {a.id: a for a in items}


def spec(agent_id):
    return specs().get(agent_id)


def gate(agent_id):
    item = spec(agent_id)
    if item is None:
        return "adapter_pending"
    if not item.enabled:
        return "disabled"
    if item.maintenance:
        return "maintenance"
    if item.adapter == "pending" or item.protocol != "http":
        return "adapter_pending"
    if item.contract_version != "1.0":
        return "incompatible"
    return None
