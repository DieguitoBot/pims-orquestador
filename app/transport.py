"""HTTP limitado, sin redirects, proxies heredados ni retries de POST."""
import asyncio
import ipaddress
import os
import socket
from urllib.parse import urlsplit
import httpx
from .config import production, agent_token
from .agent_specs import spec
from .tracing import trace_headers

MAX_RESPONSE = 2_000_000


class UnsafeURL(ValueError):
    pass


def validate_url(url):
    try:
        u = urlsplit(url)
        if (u.scheme not in ("http", "https") or not u.hostname or u.username or u.password
                or u.path not in ("", "/") or u.query or u.fragment or "\\" in url
                or any(ord(c) < 33 for c in url)):
            raise ValueError()
        _ = u.port
        if u.port in (5432, 11434, 5050, 5678):
            raise ValueError()
        if u.hostname in ("metadata.google.internal",):
            raise ValueError()
        try:
            address = ipaddress.ip_address(u.hostname)
        except ValueError:
            address = None
        if address and (address.is_link_local or address.is_multicast or address.is_unspecified
                        or (address.is_reserved and not address.is_loopback) or getattr(address, "ipv4_mapped", None)):
            raise ValueError()
        allowed = os.getenv("PIMS_ALLOWED_HOSTS", "")
        if (production() or allowed) and u.hostname not in allowed.split(","):
            raise ValueError()
        return u
    except (ValueError, TypeError):
        raise UnsafeURL("URL de servicio no permitida") from None


def auth_headers(agent_id):
    item = spec(agent_id)
    token = agent_token(agent_id)
    headers = trace_headers()
    if token:
        headers["X-API-Key" if item.auth_type == "api_key" else "Authorization"] = (
            token if item.auth_type == "api_key" else "Bearer " + token)
    return headers


async def bounded_request(client, method, url, *, timeout=120, **kwargs):
    parsed = urlsplit(url)
    # Solo las rutas del adaptador se añaden a una URL base validada.
    validate_url(parsed.scheme + "://" + parsed.netloc)
    kwargs.pop("follow_redirects", None)
    headers = dict(kwargs.pop("headers", {}))
    headers["Accept-Encoding"] = "identity"
    extensions = {}
    if production() and not isinstance(client._transport, httpx.MockTransport):
        # Fijar IP de la conexión evita una segunda resolución y DNS rebinding.
        addresses = await asyncio.wait_for(asyncio.get_running_loop().getaddrinfo(
            parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80),
            type=socket.SOCK_STREAM), timeout=min(3, timeout))
        for address in addresses:
            ip = ipaddress.ip_address(address[4][0])
            if ip.is_link_local or ip.is_multicast or ip.is_unspecified or (ip.is_reserved and not ip.is_loopback) or getattr(ip, "ipv4_mapped", None):
                raise UnsafeURL("Destino DNS no permitido")
        ip = addresses[0][4][0]
        headers["Host"] = parsed.netloc
        extensions["sni_hostname"] = parsed.hostname
        url = str(httpx.URL(url).copy_with(host=ip))
    async with asyncio.timeout(timeout) if hasattr(asyncio, "timeout") else _Deadline(timeout):
        async with client.stream(method, url, headers=headers, timeout=timeout,
                                 follow_redirects=False, extensions=extensions, **kwargs) as response:
            if response.headers.get("Content-Encoding", "identity").lower() != "identity":
                raise ValueError("Compresión no admitida en el contrato de transporte")
            chunks, size = [], 0
            async for chunk in response.aiter_bytes():
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ValueError("Respuesta demasiado grande")
                chunks.append(chunk)
            return httpx.Response(response.status_code, headers=response.headers,
                                  content=b"".join(chunks), request=response.request)


class _Deadline:
    """Deadline total para Python 3.10, incluyendo streams que nunca terminan."""
    def __init__(self, seconds):
        self.seconds = seconds
        self.expired = False
    async def __aenter__(self):
        task = asyncio.current_task()
        def cancel():
            self.expired = True
            task.cancel()
        self.handle = asyncio.get_running_loop().call_later(self.seconds, cancel)
    async def __aexit__(self, kind, value, tb):
        self.handle.cancel()
        if kind is asyncio.CancelledError and self.expired:
            raise TimeoutError("Tiempo total agotado") from None
