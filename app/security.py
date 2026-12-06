"""Autenticación local, roles y límites antes de procesar JSON."""
import base64
import hashlib
import hmac
import json
import logging
import os
from pathlib import Path
from urllib.parse import urlsplit
from starlette.responses import JSONResponse
from .config import production

ROLES = {"viewer", "operator", "admin"}
MAX_BODY = 65536


def users():
    path = os.getenv("PIMS_AUTH_FILE")
    if not path:
        if production():
            raise RuntimeError("PIMS_AUTH_FILE obligatorio")
        return None
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not data or not isinstance(data, dict):
        raise ValueError("Identidades inválidas")
    for name, item in data.items():
        if not name or item.get("role") not in ROLES:
            raise ValueError("Rol inválido")
        if not (item.get("password_hash") or item.get("token_sha256")):
            raise ValueError("Credencial ausente")
    return data


def identify(header, identities):
    if identities is None:
        return "local-development", "admin"
    try:
        scheme, value = header.split(" ", 1)
        if scheme.lower() == "basic":
            username, password = base64.b64decode(value, validate=True).decode().split(":", 1)
            item = identities.get(username, {})
            salt, expected = item.get("password_hash", "").split(":")
            actual = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt),
                                    n=16384, r=8, p=1).hex()
            if hmac.compare_digest(actual, expected):
                return username, item["role"]
        elif scheme.lower() == "bearer":
            digest = hashlib.sha256(value.encode()).hexdigest()
            for username, item in identities.items():
                if hmac.compare_digest(digest, item.get("token_sha256", "")):
                    return username, item["role"]
    except (ValueError, UnicodeError, KeyError):
        pass
    return None


def validate_security():
    users()
    if production() and not os.getenv("PIMS_ALLOWED_HOSTS"):
        raise RuntimeError("PIMS_ALLOWED_HOSTS obligatorio")
    if production() and not os.getenv("PIMS_TRUSTED_HOSTS"):
        raise RuntimeError("PIMS_TRUSTED_HOSTS obligatorio")


class SecurityMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = {k.decode().lower(): v.decode() for k, v in scope["headers"]}
        async def reject(code, message):
            response = JSONResponse({"detail": message}, status_code=code,
                headers={"WWW-Authenticate": 'Basic realm="PIMS", charset="UTF-8"'} if code == 401 else {})
            await response(scope, receive, send)
        if production():
            host = headers.get("host", "").split(":")[0]
            if host not in os.getenv("PIMS_TRUSTED_HOSTS", "").split(","):
                return await reject(400, "Host no permitido")
        if scope["path"] != "/health":
            try:
                actor = identify(headers.get("authorization", ""), users())
            except (OSError, ValueError, RuntimeError):
                return await reject(503, "Autenticación no configurada")
            if actor is None:
                return await reject(401, "Autenticación requerida")
            scope.setdefault("state", {}).update(actor=actor[0], role=actor[1])
            if scope["path"].startswith("/api/admin/") and actor[1] != "admin":
                return await reject(403, "Se requiere rol admin")
            if scope["method"] not in ("GET", "HEAD", "OPTIONS"):
                if actor[1] not in ("operator", "admin"):
                    return await reject(403, "Se requiere rol operator")
                origin = headers.get("origin")
                expected = scope.get("scheme", "http") + "://" + headers.get("host", "")
                allowed = os.getenv("PIMS_ALLOWED_ORIGINS", "").split(",")
                if origin and origin != expected and origin not in allowed:
                    return await reject(403, "Origen no permitido")
        # Acotar también cuerpos chunked, antes de que FastAPI los materialice.
        chunks, length = [], 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            length += len(message.get("body", b""))
            if length > MAX_BODY:
                return await reject(413, "Solicitud demasiado grande")
            chunks.append(message.get("body", b""))
            if not message.get("more_body"):
                break
        consumed = False
        async def bounded_receive():
            nonlocal consumed
            if not consumed:
                consumed = True
                return {"type": "http.request", "body": b"".join(chunks), "more_body": False}
            return await receive()
        async def secure_send(message):
            if message["type"] == "http.response.start":
                message["headers"] = list(message.get("headers", [])) + [
                    (b"cache-control", b"no-store"), (b"x-content-type-options", b"nosniff"),
                    (b"x-frame-options", b"DENY"), (b"referrer-policy", b"no-referrer")]
                if scope["method"] == "POST":
                    logging.getLogger("pims.audit").info("operation actor=%s status=%s",
                        scope.get("state", {}).get("actor", "anonymous"), message["status"])
            await send(message)
        await self.app(scope, bounded_receive, secure_send)
