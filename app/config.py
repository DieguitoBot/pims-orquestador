"""Configuración no sensible y URLs de agentes por variables de entorno."""
import os
import math
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")


def agent_url(agent_id: str) -> str | None:
    from .agent_specs import spec
    item = spec(agent_id)
    return (os.getenv(item.base_url_env, "").rstrip("/") or None) if item else None


def agent_token(agent_id: str) -> str | None:
    from .agent_specs import spec
    item = spec(agent_id)
    return secret(item.token_env) if item else None


def secret(name):
    path = os.getenv(name + "_FILE")
    return Path(path).read_text(encoding="utf-8").strip() if path else os.getenv(name, "") or None


def production():
    return os.getenv("PIMS_ENV", "development") == "production"


def timeout_seconds() -> float:
    try:
        valor = float(os.getenv("AGENT_TIMEOUT_SECONDS", "300"))
        return max(1.0, min(valor, 300.0)) if math.isfinite(valor) else 300.0
    except ValueError:
        return 300.0
