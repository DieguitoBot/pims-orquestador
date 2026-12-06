"""Autenticación local, roles y límites antes de procesar JSON."""
import base64
import asyncio
import hashlib
import hmac
import json
import logging
import os
from pathlib import Path
import anyio
from starlette.responses import JSONResponse
from .config import production
from .security_limits import Limits

ROLES = {"viewer", "operator", "admin"}
MAX_BODY = 65536
MAX_AUTHORIZATION = 4096  # Bytes del valor crudo, antes de decodificar/base64/hash.
MAX_USERNAME = 256
MAX_PASSWORD = 1024
MAX_TOKEN = 2048
BODY_TIMEOUT = 10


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


def parse_authorization(header):
    """Acota credenciales antes de cualquier cálculo criptográfico."""
    try:
        if len(header.encode("utf-8")) > MAX_AUTHORIZATION:
            return None
        scheme, value = header.split(" ", 1)
        if not value:
            return None
        if scheme.lower() == "basic":
            raw = base64.b64decode(value, validate=True)
            username, password = raw.split(b":", 1)
            if not username or len(username) > MAX_USERNAME or len(password) > MAX_PASSWORD:
                return None
            return "basic", (username.decode("utf-8"), password.decode("utf-8"))
        if scheme.lower() == "bearer" and len(value.encode("utf-8")) <= MAX_TOKEN:
            return "bearer", value
    except (ValueError, UnicodeError):
        pass
    return None


def verify(parsed, identities):
    if parsed is None:
        return None
    scheme, value = parsed
    try:
        if scheme == "basic":
            username, password = value
            item = identities.get(username, {})
            salt, expected = item.get("password_hash", "").split(":")
            actual = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt),
                                    n=16384, r=8, p=1).hex()
            if hmac.compare_digest(actual, expected):
                return username, item["role"]
        elif scheme == "bearer":
            digest = hashlib.sha256(value.encode()).hexdigest()
            for username, item in identities.items():
                if hmac.compare_digest(digest, item.get("token_sha256", "")):
                    return username, item["role"]
    except (ValueError, UnicodeError, KeyError):
        pass
    return None


def identify(header, identities):
    if identities is None:
        return "local-development", "admin"
    return verify(parse_authorization(header), identities)


def validate_security():
    users()
    if production() and not os.getenv("PIMS_ALLOWED_HOSTS"):
        raise RuntimeError("PIMS_ALLOWED_HOSTS obligatorio")
    if production() and not os.getenv("PIMS_TRUSTED_HOSTS"):
        raise RuntimeError("PIMS_TRUSTED_HOSTS obligatorio")


class SecurityMiddleware:
    def __init__(self, app, limits=None):
        self.app = app
        self.limits = limits if limits is not None else Limits()

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        retry = self.limits.requests.enter()
        if retry:
            response = JSONResponse({"detail": "Demasiadas solicitudes"}, status_code=429,
                                    headers={"Retry-After": str(retry), "Cache-Control": "no-store"})
            return await response(scope, receive, send)
        try:
            await self.handle(scope, receive, send)
        finally:
            self.limits.requests.leave()

    async def handle(self, scope, receive, send):
        identity_budget = None
        async def reject(code, message, retry=0):
            extra = {"Cache-Control": "no-store"}
            if code == 401:
                extra["WWW-Authenticate"] = 'Basic realm="PIMS", charset="UTF-8"'
            if retry:
                extra["Retry-After"] = str(retry)
            response = JSONResponse({"detail": message}, status_code=code,
                                    headers=extra)
            await response(scope, receive, send)
        # Inspeccionar bytes crudos antes de crear strings o seleccionar una cabecera.
        authorization = [v for k, v in scope["headers"] if k.lower() == b"authorization"]
        if any(len(value) > MAX_AUTHORIZATION for value in authorization):
            return await reject(431, "Cabecera de autorización demasiado grande")
        if len(authorization) > 1:
            return await reject(401, "Autenticación requerida")
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
        if production():
            host = headers.get("host", "").split(":")[0]
            if host not in os.getenv("PIMS_TRUSTED_HOSTS", "").split(","):
                return await reject(400, "Host no permitido")
        if scope["path"] != "/health":
            retry = self.limits.auth.enter()
            if retry:
                return await reject(429, "Demasiados intentos de autenticación", retry)
            try:
                identities = users()
                if identities is None:
                    actor = ("local-development", "admin")
                else:
                    parsed = parse_authorization(headers.get("authorization", ""))
                    if parsed and parsed[0] == "basic":
                        retry = self.limits.scrypt.enter()
                        if retry:
                            return await reject(429, "Autenticación temporalmente ocupada", retry)
                        try:
                            work = asyncio.get_running_loop().run_in_executor(None, verify, parsed, identities)
                        except BaseException:
                            self.limits.scrypt.leave()
                            raise
                        # shield conserva el trabajo al cancelar el cliente. El cupo
                        # pertenece al thread hasta que termina, nunca a la petición.
                        def completed(future):
                            self.limits.scrypt.leave()
                            if not future.cancelled():
                                future.exception()  # Consumir errores si el cliente ya se fue.
                        work.add_done_callback(completed)
                        actor = await asyncio.shield(work)
                    else:
                        actor = verify(parsed, identities)
            except (OSError, ValueError, RuntimeError):
                return await reject(503, "Autenticación no configurada")
            finally:
                self.limits.auth.leave()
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
            identity_budget = self.limits.identity(actor[0])
            retry = identity_budget.enter() if identity_budget else 1
            if retry:
                return await reject(429, "Demasiadas solicitudes de esta identidad", retry)
        try:
            await self.serve(scope, receive, send, reject)
        finally:
            if identity_budget is not None:
                identity_budget.leave()

    async def serve(self, scope, receive, send, reject):
        # Acotar también cuerpos chunked, antes de que FastAPI los materialice.
        chunks, length = [], 0
        try:
            with anyio.fail_after(BODY_TIMEOUT):
                while True:
                    message = await receive()
                    if message["type"] == "http.disconnect":
                        return
                    length += len(message.get("body", b""))
                    if length > MAX_BODY:
                        return await reject(413, "Solicitud demasiado grande")
                    # Evitar lista ilimitada de fragmentos vacíos.
                    if message.get("body"):
                        chunks.append(message["body"])
                    if not message.get("more_body"):
                        break
        except TimeoutError:
            return await reject(408, "Tiempo de recepción agotado")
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
