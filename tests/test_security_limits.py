"""Seguridad aislada: identidades ficticias, reloj controlado, ninguna BD/red externa."""
import asyncio
import base64
import hashlib
import os
import threading
import unittest
from unittest.mock import patch

import httpx
from starlette.responses import JSONResponse

from app.security import SecurityMiddleware, identify, MAX_AUTHORIZATION, MAX_BODY
from app.security_limits import Budget, Limits


def basic(username="reader", password="fictitious-password"):
    return "Basic " + base64.b64encode(f"{username}:{password}".encode()).decode()


class Clock:
    now = 0.0

    def __call__(self):
        return self.now


class SecurityLimitsTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        salt = b"fictitious-salt!"
        digest = hashlib.scrypt(b"fictitious-password", salt=salt, n=16384, r=8, p=1).hex()
        cls.identities = {
            "reader": {"role": "viewer", "password_hash": salt.hex() + ":" + digest,
                       "token_sha256": hashlib.sha256(b"fake-reader-token").hexdigest()},
            "other": {"role": "operator", "token_sha256": hashlib.sha256(b"fake-other-token").hexdigest()},
        }

    async def asyncSetUp(self):
        self.env = patch.dict(os.environ, {"PIMS_ENV": "test"})
        self.env.start()
        self.users = patch("app.security.users", return_value=self.identities)
        self.users_mock = self.users.start()
        self.clock = Clock()
        self.limits = Limits(self.clock)
        self.hold = None

        async def endpoint(scope, receive, send):
            if self.hold:
                await self.hold.wait()
            await JSONResponse({"actor": scope.get("state", {}).get("actor")})(scope, receive, send)

        self.middleware = SecurityMiddleware(endpoint, self.limits)
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=self.middleware), base_url="http://local")

    async def asyncTearDown(self):
        await self.client.aclose()
        self.users.stop()
        self.env.stop()
        self.assertEqual(self.limits.requests.active, 0)
        self.assertEqual(self.limits.auth.active, 0)
        self.assertEqual(self.limits.scrypt.active, 0)

    async def get(self, header="Bearer fake-reader-token", path="/api/agentes", **kwargs):
        return await self.client.get(path, headers={"Authorization": header, **kwargs})

    async def test_basic_and_bearer_valid(self):
        for header in (basic(), "bAsIc " + basic().split(" ")[1], "Bearer fake-reader-token"):
            response = await self.get(header)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["actor"], "reader")

    async def test_four_parallel_basic_requests_are_supported(self):
        results = await asyncio.gather(*(self.get(basic()) for _ in range(4)))
        self.assertEqual([response.status_code for response in results], [200] * 4)

    async def test_credential_removal_takes_effect_without_restart(self):
        self.assertEqual((await self.get()).status_code, 200)
        self.users_mock.return_value = {"other": self.identities["other"]}
        self.assertEqual((await self.get()).status_code, 401)
        self.assertEqual((await self.get(basic())).status_code, 401)

    async def test_development_without_auth_preserves_local_actor(self):
        self.users_mock.return_value = None
        response = await self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["actor"], "local-development")

    async def test_invalid_credentials_keep_challenge_without_echo(self):
        for header in ("", "Basic invalid", basic(password="wrong"), basic(username="unknown"),
                       "Bearer wrong", "Bearer ", "Digest unknown", "Basic /w=="):
            response = await self.get(header)
            self.assertEqual(response.status_code, 401)
            self.assertIn("Basic realm=", response.headers["WWW-Authenticate"])
            self.assertEqual(response.json(), {"detail": "Autenticación requerida"})

    async def test_raw_header_limit_before_users_or_crypto(self):
        with patch("app.security.hashlib.scrypt") as expensive, patch("app.security.hashlib.sha256") as digest:
            response = await self.get("Basic " + "A" * MAX_AUTHORIZATION)
            self.assertEqual(response.status_code, 431)
            self.users_mock.assert_not_called()
            expensive.assert_not_called()
            digest.assert_not_called()

    async def test_credential_limits_before_hashes(self):
        headers = (basic("x" * 257), basic(password="x" * 1025),
                   basic(password="ñ" * 513), "Bearer " + "x" * 2049)
        with patch("app.security.hashlib.scrypt") as expensive, patch("app.security.hashlib.sha256") as digest:
            for header in headers:
                self.assertEqual((await self.get(header)).status_code, 401)
            expensive.assert_not_called()
            digest.assert_not_called()

    async def test_credential_boundaries_and_colon_in_password(self):
        username, password = "ñ" * 128, "a:" + "x" * 1022
        identities = {username: {"role": "admin", "password_hash": "00:expected"}}
        with patch("app.security.hashlib.scrypt") as expensive:
            expensive.return_value.hex.return_value = "expected"
            self.assertEqual(identify(basic(username, password), identities), (username, "admin"))
            expensive.assert_called_once()
        token = "t" * 2048
        identities = {"limit": {"role": "viewer", "token_sha256": hashlib.sha256(token.encode()).hexdigest()}}
        self.assertEqual(identify("Bearer " + token, identities), ("limit", "viewer"))

    async def test_duplicate_authorization_rejected(self):
        response = await self.client.get("/api/agentes", headers=[("Authorization", basic()),
                                                               ("Authorization", "Bearer fake-reader-token")])
        self.assertEqual(response.status_code, 401)
        self.users_mock.assert_not_called()

    async def test_auth_budget_429_and_timed_recovery(self):
        self.limits.auth = Budget(2, 1, 32, self.clock)
        self.assertEqual((await self.get("Bearer wrong")).status_code, 401)
        self.assertEqual((await self.get("Bearer wrong")).status_code, 401)
        response = await self.get()
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.headers["Retry-After"], "1")
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        for _ in range(10):
            self.assertEqual((await self.get("Bearer wrong")).status_code, 429)
        self.clock.now += 1
        self.assertEqual((await self.get()).status_code, 200)

    async def test_scrypt_budget_before_cost_and_bearer_still_works(self):
        self.limits.scrypt = Budget(1, 1, 2, self.clock)
        self.assertEqual((await self.get(basic(password="wrong"))).status_code, 401)
        with patch("app.security.hashlib.scrypt") as expensive:
            self.assertEqual((await self.get(basic())).status_code, 429)
            expensive.assert_not_called()
        self.assertEqual((await self.get()).status_code, 200)
        self.clock.now += 1
        self.assertEqual((await self.get(basic())).status_code, 200)

    async def test_failures_do_not_create_account_lockout(self):
        for _ in range(3):
            self.assertEqual((await self.get(basic(password="wrong"))).status_code, 401)
        self.assertEqual(self.limits.identities, {})
        self.assertEqual((await self.get(basic())).status_code, 200)

    async def test_identity_shared_by_basic_and_bearer_not_by_ip(self):
        self.limits.identities["reader"] = Budget(1, 1, 8, self.clock)
        self.assertEqual((await self.get()).status_code, 200)
        self.assertEqual((await self.get(basic())).status_code, 429)
        self.assertEqual((await self.get("Bearer fake-other-token")).status_code, 200)
        self.clock.now += 1
        self.assertEqual((await self.get()).status_code, 200)

    async def test_proxy_headers_cannot_reset_budget(self):
        self.limits.auth = Budget(1, 1, 32, self.clock)
        self.assertEqual((await self.get("Bearer wrong", **{"X-Forwarded-For": "1.1.1.1"})).status_code, 401)
        self.assertEqual((await self.get(**{"X-Forwarded-For": "2.2.2.2", "Forwarded": "for=3.3.3.3"})).status_code, 429)

    async def test_health_public_assets_and_docs_private(self):
        self.assertEqual((await self.client.get("/health")).status_code, 200)
        for path in ("/", "/assets/panel.js", "/docs", "/openapi.json", "/health/"):
            self.assertEqual((await self.client.get(path)).status_code, 401)
        self.assertEqual((await self.get(path="/assets/panel.js")).status_code, 200)

    async def test_health_does_not_verify_basic(self):
        with patch("app.security.hashlib.scrypt") as expensive:
            self.assertEqual((await self.get(basic(), path="/health")).status_code, 200)
            expensive.assert_not_called()
        self.users_mock.assert_not_called()

    async def test_global_budget_also_bounds_health(self):
        self.limits.requests = Budget(1, 1, 32, self.clock)
        self.assertEqual((await self.client.get("/health")).status_code, 200)
        self.assertEqual((await self.client.get("/health")).status_code, 429)
        self.clock.now += 1
        self.assertEqual((await self.client.get("/health")).status_code, 200)

    async def test_401_and_403_roles_and_origin(self):
        for method, path, header, expected in (
            ("GET", "/api/admin/configuracion", "Bearer wrong", 401),
            ("GET", "/api/admin/configuracion", "Bearer fake-reader-token", 403),
            ("POST", "/api/ejecuciones", "Bearer fake-reader-token", 403),
            ("POST", "/api/ejecuciones", "Bearer fake-other-token", 200),
        ):
            self.assertEqual((await self.client.request(method, path, headers={"Authorization": header})).status_code, expected)
        response = await self.client.post("/api/ejecuciones", headers={"Authorization": "Bearer fake-other-token", "Origin": "https://foreign.example"})
        self.assertEqual(response.status_code, 403)

    async def test_body_limit_chunked_and_timeout_release_slots(self):
        async def chunks():
            yield b"x" * MAX_BODY
            yield b"x"
        response = await self.client.post("/api/ejecuciones", headers={"Authorization": "Bearer fake-other-token"}, content=chunks())
        self.assertEqual(response.status_code, 413)
        async def slow():
            yield b""
            await asyncio.Event().wait()
        with patch("app.security.BODY_TIMEOUT", 0.01):
            response = await self.client.post("/api/ejecuciones", headers={"Authorization": "Bearer fake-other-token"}, content=slow())
        self.assertEqual(response.status_code, 408)
        self.assertEqual(self.limits.identities["other"].active, 0)
        self.assertEqual((await self.get()).status_code, 200)

    async def test_concurrent_identity_work_rejected_without_queue(self):
        self.hold = asyncio.Event()
        self.limits.identities["reader"] = Budget(120, 10, 2, self.clock)
        tasks = [asyncio.create_task(self.get()) for _ in range(2)]
        try:
            while self.limits.identities["reader"].active < 2:
                await asyncio.sleep(0)
            self.assertEqual((await self.get()).status_code, 429)
        finally:
            self.hold.set()
            results = await asyncio.gather(*tasks)
        self.assertTrue(all(r.status_code == 200 for r in results))
        self.assertEqual((await self.get()).status_code, 200)

    async def test_global_concurrency_releases_on_exception_and_cancel(self):
        self.hold = asyncio.Event()
        self.limits.requests = Budget(200, 40, 1, self.clock)
        task = asyncio.create_task(self.get())
        while self.limits.requests.active < 1:
            await asyncio.sleep(0)
        self.assertEqual((await self.client.get("/health")).status_code, 429)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.hold.set()
        with patch.object(self.middleware, "serve", side_effect=RuntimeError("fixture")):
            with self.assertRaises(RuntimeError):
                await self.get()
        self.assertEqual((await self.get()).status_code, 200)

    async def test_scrypt_concurrency_and_client_cancellation(self):
        started, finish = threading.Event(), threading.Event()
        def slow_verify(*args):
            started.set()
            finish.wait(5)
            return ("reader", "viewer")
        self.limits.scrypt = Budget(16, 4, 1, self.clock)
        with patch("app.security.verify", side_effect=slow_verify):
            task = asyncio.create_task(self.get(basic()))
            try:
                while not started.is_set():
                    await asyncio.sleep(0.001)
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task
                self.assertEqual(self.limits.scrypt.active, 1)
                self.assertEqual((await self.get(basic())).status_code, 429)
                # /health funciona mientras scrypt sigue en el thread.
                self.assertEqual((await self.client.get("/health")).status_code, 200)
            finally:
                finish.set()
                for _ in range(1000):
                    if self.limits.scrypt.active == 0:
                        break
                    await asyncio.sleep(0.001)
        self.assertEqual((await self.get(basic())).status_code, 200)

    async def test_identity_map_bounded_and_idle_reclaimed(self):
        for i in range(1024):
            self.assertIsNotNone(self.limits.identity(str(i)))
        self.assertIsNone(self.limits.identity("new"))
        self.clock.now += 120
        self.assertIsNotNone(self.limits.identity("new"))
        self.assertEqual(len(self.limits.identities), 1)
