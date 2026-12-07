"""Evidencia de operaciones de esta instancia; se pierde al reiniciar y no se simula."""
from datetime import datetime, timezone
from .config import agent_token, secret
import hashlib

LAST = {}


def credential_fingerprint(agent_id, spec):
    parts = [spec.auth_type, spec.deployment_mode, agent_token(agent_id) or ""]
    if agent_id == "evidencias":
        parts.extend([secret("EVIDENCIAS_USUARIO") or "", secret("EVIDENCIAS_CLAVE") or ""])
    return hashlib.sha256("\0".join(parts).encode()).hexdigest()


def record(agent_id, spec, result, configured_url):
    protected = ((agent_id == "dsar" and spec.auth_type == "api_key")
                 or (spec.auth_type == "bearer" and bool(agent_token(agent_id)))
                 or spec.deployment_mode == "private_bridge") and bool(agent_token(agent_id))
    protected = protected or (agent_id == "evidencias" and bool(secret("EVIDENCIAS_USUARIO")) and bool(secret("EVIDENCIAS_CLAVE")))
    res_dict = result.resultado if isinstance(result.resultado, dict) else {}
    remote_info = res_dict.get("trabajo_remoto") if isinstance(res_dict.get("trabajo_remoto"), dict) else {}
    codigo_error = remote_info.get("codigo_error") or res_dict.get("codigo_error")
    auth_failed = codigo_error in ("no_autenticado", "acceso_denegado")
    auth_ok = protected and result.estado in ("completado", "esperando_remoto")
    LAST[agent_id] = {
        "source_commit": spec.source_commit,
        "_credential_fingerprint": credential_fingerprint(agent_id, spec),
        "contract_version": spec.contract_version,
        "configured_url": configured_url,
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "operation_succeeded": result.estado == "completado",
        "contract_validated": result.estado in ("completado", "esperando_remoto"),
        "incompatible": result.estado == "incompatible",
        "authenticated": False if auth_failed else True if auth_ok else None,
    }


def evidence(agent_id, spec, configured_url):
    last = LAST.get(agent_id, {})
    if last.get("_credential_fingerprint") != credential_fingerprint(agent_id, spec):
        return {}
    if (last.get("source_commit"), last.get("contract_version"), last.get("configured_url")) != (
            spec.source_commit, spec.contract_version, configured_url):
        return {}
    return {k:v for k,v in last.items() if k not in ("configured_url", "source_commit", "contract_version", "_credential_fingerprint")}
