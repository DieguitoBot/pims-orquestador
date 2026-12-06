"""Registro declarativo local: no importa código ni descarga contratos."""
import json
import os
from pathlib import Path
from typing import Literal
from pydantic import Field, field_validator
from .contracts import StrictModel

ROOT = Path(__file__).resolve().parents[1]


class AgentSpec(StrictModel):
    id: str = Field(pattern=r"^[a-z][a-z0-9_]{0,39}$")
    name: str | None = None
    enabled: bool = True
    maintenance: bool = False
    protocol: Literal["http", "mcp_stdio", "mcp_http"] = "http"
    adapter: Literal["legacy", "dsar", "pending"] = "pending"
    contract_version: str = "1.0"
    source_commit: str = Field(pattern=r"^[a-f0-9]{40}$")
    deployment_mode: Literal["external", "private_bridge"] = "external"
    base_url_env: str = Field(pattern=r"^[A-Z][A-Z0-9_]+$")
    token_env: str = Field(pattern=r"^[A-Z][A-Z0-9_]+$")
    auth_type: Literal["none", "bearer", "api_key", "session"] = "bearer"
    health_path: str | None = None
    timeout_seconds: float = Field(default=120, ge=1, le=300)
    capabilities: list[str] = Field(default_factory=list)

    @field_validator("health_path")
    @classmethod
    def safe_path(cls, path):
        if path is not None and (not path.startswith("/") or path.startswith("//")
                                 or any(c in path for c in ("?", "#", "..", "\\", "%"))):
            raise ValueError("Ruta de salud inválida")
        return path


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
