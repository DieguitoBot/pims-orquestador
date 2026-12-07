"""Pruebas del adaptador asíncrono (Objetivo B) y gestión de estados/cancelación (Objetivo C)."""
import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path
from time import time
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

from app import executions
from app.adapter_runtime import AsyncHTTPAdapter, deterministic_idempotency_key
from app.adapters import ejecutar_http
from app.main import app
from app.tracing import trace

VALID_RISK_INPUT = {
    "descripcion": "Exposición accidental de registros académicos en servidor compartido.",
    "probabilidad": 4,
    "impacto": 4,
    "rol_privacidad": "responsable",
    "exigir_ia": True,
}


class AsyncAdapterContractTests(unittest.IsolatedAsyncioTestCase):
    async def test_submit_202_idempotency_trace_and_poll_completion(self):
        seen = []
        identity = {k: str(uuid4()) for k in ("request_id", "correlation_id", "execution_id")}
        expected_key = deterministic_idempotency_key(identity["execution_id"], "paso_riesgos", "riesgos")
        self.assertEqual(expected_key, deterministic_idempotency_key(identity["execution_id"], "paso_riesgos", "riesgos"))
        self.assertNotEqual(expected_key, deterministic_idempotency_key(identity["execution_id"], "otro_paso", "riesgos"))

        poll_count = 0

        def handler(req: httpx.Request):
            nonlocal poll_count
            seen.append((req.method, req.url.path, dict(req.headers)))
            self.assertEqual(req.headers["authorization"], "Bearer token-riesgos-test")
            self.assertEqual(req.headers["x-request-id"], identity["request_id"])
            self.assertEqual(req.headers["x-correlation-id"], identity["correlation_id"])
            self.assertEqual(req.headers["x-execution-id"], identity["execution_id"])
            if req.method == "POST" and req.url.path == "/api/evaluaciones/asincronas":
                self.assertEqual(req.headers["idempotency-key"], expected_key)
                return httpx.Response(
                    202,
                    headers={"Location": "/api/evaluaciones/asincronas/job-abc-123", "Retry-After": "0.05"},
                    json={"trabajo_id": "job-abc-123", "estado": "pendiente", "reutilizado": False},
                )
            if req.method == "GET" and req.url.path == "/api/evaluaciones/asincronas/job-abc-123":
                poll_count += 1
                if poll_count == 1:
                    return httpx.Response(
                        200,
                        headers={"Retry-After": "0.05"},
                        json={"trabajo_id": "job-abc-123", "estado": "en_curso"},
                    )
                return httpx.Response(
                    200,
                    json={
                        "trabajo_id": "job-abc-123",
                        "estado": "completado",
                        "evaluacion_id": "eval-999",
                        "resultado": {"puntaje": 16, "nivel": "Alto", "experimento_id": "eval-999"},
                    },
                )
            return httpx.Response(404)

        tok = trace.set(identity)
        try:
            with patch.dict(os.environ, {"RIESGOS_URL": "http://riesgos", "RIESGOS_TOKEN": "token-riesgos-test"}):
                async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
                    res = await ejecutar_http("riesgos", VALID_RISK_INPUT, c, step_id="paso_riesgos")
        finally:
            trace.reset(tok)

        self.assertEqual(res.estado, "completado")
        self.assertEqual(res.contrato["status"], "completed")
        self.assertEqual(res.resultado["puntaje"], 16)
        self.assertEqual(res.resultado["trabajo_remoto"]["trabajo_id"], "job-abc-123")
        self.assertEqual([x[0] for x in seen], ["POST", "GET", "GET"])

    async def test_http_error_codes_and_retry_after(self):
        cases = [
            (400, {"error": "Payload inválido"}, "error", "solicitud_invalida"),
            (401, {"error": "No autenticado"}, "error", "no_autenticado"),
            (403, {"error": "Acceso denegado", "codigo": "acceso_denegado"}, "error", "acceso_denegado"),
            (404, {"error": "No existe"}, "incompatible", "endpoint_no_encontrado"),
            (409, {"error": "Conflicto", "codigo": "conflicto_idempotencia"}, "error", "conflicto_idempotencia"),
            (429, {"error": "Cola llena", "codigo": "cola_llena"}, "error", "cola_llena"),
            (503, {"error": "BD caída"}, "error", "servicio_no_disponible"),
        ]
        with patch.dict(os.environ, {"RIESGOS_URL": "http://riesgos", "RIESGOS_TOKEN": "token-riesgos-test"}):
            for status_code, body, expected_estado, expected_code in cases:
                with self.subTest(status_code=status_code):
                    headers = {"Retry-After": "30"} if status_code in (429, 503) else {}
                    async with httpx.AsyncClient(
                        transport=httpx.MockTransport(lambda r, sc=status_code, b=body, h=headers: httpx.Response(sc, json=b, headers=h))
                    ) as c:
                        res = await AsyncHTTPAdapter("riesgos").submit(VALID_RISK_INPUT, client=c)
                    self.assertEqual(res.estado, expected_estado)
                    meta = res.resultado["trabajo_remoto"]
                    self.assertEqual(meta["codigo_error"], expected_code)
                    if status_code in (429, 503):
                        self.assertEqual(meta["retry_after_seconds"], 30.0)

    async def test_uncertain_remote_inference_timeout_ollama_incierto(self):
        def handler(req: httpx.Request):
            if req.method == "GET":
                return httpx.Response(
                    200,
                    json={
                        "trabajo_id": "ea1e16b4-87bf-4f3d-bc26-012efd75682f",
                        "estado": "interrumpido",
                        "codigo_error": "timeout_ollama_incierto",
                        "error": "Tiempo agotado durante inferencia en Ollama; estado remoto incierto.",
                    },
                )
            return httpx.Response(404)

        remote = {
            "agent_id": "riesgos",
            "step_id": "main",
            "trabajo_id": "ea1e16b4-87bf-4f3d-bc26-012efd75682f",
            "submitted_at": time(),
        }
        with patch.dict(os.environ, {"RIESGOS_URL": "http://riesgos"}):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
                res = await AsyncHTTPAdapter("riesgos").poll_once(remote, client=c)
        self.assertEqual(res.estado, "interrumpido")
        self.assertEqual(res.contrato["status"], "interrupted")
        self.assertTrue(res.resultado["trabajo_remoto"]["incierto"])
        self.assertEqual(res.resultado["trabajo_remoto"]["codigo_error"], "timeout_ollama_incierto")

    async def test_poll_429_and_503_backoff_without_failing_immediately(self):
        with patch.dict(os.environ, {"RIESGOS_URL": "http://riesgos"}):
            for status_code in (429, 503):
                remote = {"agent_id": "riesgos", "step_id": "main", "trabajo_id": "job-1", "submitted_at": time()}
                async with httpx.AsyncClient(
                    transport=httpx.MockTransport(lambda r, sc=status_code: httpx.Response(sc, headers={"Retry-After": "12"}))
                ) as c:
                    res = await AsyncHTTPAdapter("riesgos").poll_once(remote, client=c)
                self.assertEqual(res.estado, "esperando_remoto")
                self.assertEqual(res.resultado["trabajo_remoto"]["retry_after_seconds"], 12.0)

    async def test_response_size_limit_enforced_on_async_poll(self):
        class Oversized(httpx.AsyncByteStream):
            async def __aiter__(self):
                for _ in range(10):
                    yield b"a" * 500_000

        remote = {"agent_id": "riesgos", "step_id": "main", "trabajo_id": "job-big", "submitted_at": time()}
        with patch.dict(os.environ, {"RIESGOS_URL": "http://riesgos"}):
            async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, stream=Oversized()))) as c:
                res = await AsyncHTTPAdapter("riesgos").poll_once(remote, client=c)
        self.assertEqual(res.estado, "incompatible")


class DurableRecoveryAndCancellationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self.tmp.name) / "async_orchestrator.sqlite")
        self.env = patch.dict(
            os.environ,
            {
                "PIMS_ENV": "test",
                "PIMS_SQLITE_TEST_PATH": self.db_path,
                "PIMS_DATABASE_URL": "",
                "PIMS_DATABASE_URL_FILE": "",
                "RIESGOS_URL": "http://riesgos",
                "RIESGOS_TOKEN": "token-riesgos-test",
            },
        )
        self.env.start()
        executions.REGISTRO.clear()
        executions.KEYS.clear()
        executions.TASK_IDS.clear()
        executions.preparar()

    async def asyncTearDown(self):
        await executions.cerrar()
        executions.REGISTRO.clear()
        executions.KEYS.clear()
        executions.TASK_IDS.clear()
        self.env.stop()
        self.tmp.cleanup()

    async def test_waiting_remote_job_survives_restart_and_reconciles_without_repost(self):
        post_calls = 0

        def submit_handler(req: httpx.Request):
            nonlocal post_calls
            if req.method == "POST":
                post_calls += 1
                return httpx.Response(
                    202,
                    headers={"Retry-After": "5"},
                    json={"trabajo_id": "job-restart-1", "estado": "en_curso"},
                )
            return httpx.Response(404)

        async def runner(data, notify):
            async with httpx.AsyncClient(transport=httpx.MockTransport(submit_handler)) as c:
                return await ejecutar_http("riesgos", data, c, step_id="riesgos", wait_for_completion=False)

        submitted = await executions.ejecutar_inline(
            VALID_RISK_INPUT, runner=runner, operation="agent:riesgos", actor="operator", key="idem-restart-01"
        )
        self.assertEqual(submitted["status"], "waiting_remote_job")
        self.assertEqual(submitted["trabajo_remoto"]["trabajo_id"], "job-restart-1")
        self.assertEqual(submitted["acciones_disponibles"], ["ver", "cancelar", "conciliar"])
        self.assertEqual(post_calls, 1)

        # Simular reinicio completo del orquestador
        await executions.cerrar()
        executions.REGISTRO.clear()
        executions.KEYS.clear()
        executions.preparar()

        recovered = executions.obtener(submitted["solicitud_id"])
        self.assertEqual(recovered["status"], "waiting_remote_job")
        self.assertIn(submitted["solicitud_id"], executions.REGISTRO)

        # Reconciliar tras reinicio (solo GET, cero reenvíos POST)
        def poll_handler(req: httpx.Request):
            self.assertEqual(req.method, "GET")
            self.assertEqual(req.url.path, "/api/evaluaciones/asincronas/job-restart-1")
            return httpx.Response(
                200,
                json={
                    "trabajo_id": "job-restart-1",
                    "estado": "completado",
                    "evaluacion_id": "eval-reconciled-1",
                    "resultado": {"puntaje": 16, "nivel": "Alto", "experimento_id": "eval-reconciled-1"},
                },
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(poll_handler)) as c:
            reconciled = await executions.conciliar(submitted["solicitud_id"], client=c)
        self.assertEqual(reconciled["status"], "completed")
        self.assertEqual(reconciled["resultado"]["puntaje"], 16)
        self.assertEqual(reconciled["acciones_disponibles"], ["ver"])
        self.assertEqual(post_calls, 1)

    async def test_explicit_remote_cancellation_confirmed_200_and_pending_202(self):
        # Caso 1: trabajo pendiente -> agente confirma 200 cancelado
        executions.STORE.save(
            {
                "solicitud_id": "exec-cancel-pending",
                "execution_id": "exec-cancel-pending",
                "request_id": str(uuid4()),
                "correlation_id": str(uuid4()),
                "estado": "esperando_remoto",
                "status": "waiting_remote_job",
                "actualizado": time(),
                "trabajo_remoto": {"agent_id": "riesgos", "step_id": "main", "trabajo_id": "job-pend-1", "estado_remoto": "pendiente"},
            },
            create=True,
            key="k-cancel-1",
            fingerprint="fp1",
        )
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda r: httpx.Response(
                    200,
                    json={
                        "trabajo_id": "job-pend-1",
                        "estado": "cancelado",
                        "cancelacion_solicitada": True,
                        "cancelacion_remota_confirmada": True,
                        "inferencia_iniciada": False,
                    },
                )
            )
        ) as c:
            res = await executions.cancelar("exec-cancel-pending", client=c)
        self.assertEqual(res["status"], "cancelled")
        self.assertTrue(res["cancelacion_remota_confirmada"])

        # Caso 2: trabajo en_curso -> agente responde 202 (inferencia ya iniciada)
        executions.STORE.save(
            {
                "solicitud_id": "exec-cancel-running",
                "execution_id": "exec-cancel-running",
                "request_id": str(uuid4()),
                "correlation_id": str(uuid4()),
                "estado": "esperando_remoto",
                "status": "waiting_remote_job",
                "actualizado": time(),
                "trabajo_remoto": {"agent_id": "riesgos", "step_id": "main", "trabajo_id": "job-run-1", "estado_remoto": "en_curso"},
            },
            create=True,
            key="k-cancel-2",
            fingerprint="fp2",
        )
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda r: httpx.Response(
                    202,
                    json={
                        "trabajo_id": "job-run-1",
                        "estado": "en_curso",
                        "cancelacion_solicitada": True,
                        "cancelacion_remota_confirmada": False,
                        "inferencia_iniciada": True,
                    },
                )
            )
        ) as c:
            res2 = await executions.cancelar("exec-cancel-running", client=c)
        self.assertEqual(res2["_http_status"], 202)
        self.assertEqual(res2["status"], "waiting_remote_job")
        self.assertFalse(res2["cancelacion_remota_confirmada"])
        self.assertTrue(res2["inferencia_iniciada"])

    async def test_historical_pending_adapter_execution_rejects_cancel_with_409_and_is_unmodified(self):
        # Reproduce exactamente el caso histórico 467f5b68-4679-444d-85ba-e178e78dbf13
        historical_id = "467f5b68-4679-444d-85ba-e178e78dbf13"
        historical_snapshot = {
            "solicitud_id": historical_id,
            "execution_id": historical_id,
            "request_id": str(uuid4()),
            "correlation_id": str(uuid4()),
            "operation": "agent:consentimientos",
            "estado": "adapter_pending",
            "status": "waiting_for_agent",
            "actualizado": time(),
            "error": "Adaptador o protocolo pendiente; no se ejecutó ninguna herramienta",
        }
        executions.STORE.save(historical_snapshot, create=True, key="hist-key", fingerprint="hist-fp")

        # Verificar vista de lectura sin modificar la fila histórica en BD
        loaded = executions.obtener(historical_id)
        self.assertEqual(loaded["status"], "waiting_for_agent")
        self.assertEqual(loaded["estado_canonico"], "adapter_pending")
        self.assertEqual(loaded["acciones_disponibles"], ["ver"])

        # Cancelar DEBE fallar con InvalidTransitionError (HTTP 409) y NO devolver 200 engañoso
        with self.assertRaises(executions.InvalidTransitionError):
            await executions.cancelar(historical_id)

        # La fila histórica en BD sigue intacta
        raw_db = executions.STORE.get(historical_id)
        self.assertEqual(raw_db["status"], "waiting_for_agent")
        self.assertEqual(raw_db["estado"], "adapter_pending")

    async def test_http_endpoint_cancel_returns_409_for_non_cancellable_states_and_202_for_async_submit(self):
        historical_id = "467f5b68-4679-444d-85ba-e178e78dbf13"
        executions.STORE.save(
            {
                "solicitud_id": historical_id,
                "execution_id": historical_id,
                "request_id": str(uuid4()),
                "correlation_id": str(uuid4()),
                "operation": "agent:consentimientos",
                "estado": "adapter_pending",
                "status": "waiting_for_agent",
                "actualizado": time(),
            },
            create=True,
            key="hist-http-key",
            fingerprint="hist-http-fp",
        )
        with TestClient(app) as client:
            r_cancel = client.post(f"/api/ejecuciones/{historical_id}/cancelar")
            self.assertEqual(r_cancel.status_code, 409)
            self.assertIn("adapter_pending", r_cancel.json()["detail"])

            # Agente no configurado produce status='agent_unconfigured' y acciones=['ver']
            with patch.dict(os.environ, {"RIESGOS_URL": ""}):
                r_unconf = client.post("/api/agentes/riesgos/ejecutar", json={"entrada": VALID_RISK_INPUT})
                self.assertEqual(r_unconf.status_code, 200)
                body_unconf = r_unconf.json()
                self.assertEqual(body_unconf["status"], "agent_unconfigured")
                self.assertEqual(body_unconf["acciones_disponibles"], ["ver"])
                r_cancel_unconf = client.post(f"/api/ejecuciones/{body_unconf['solicitud_id']}/cancelar")
                self.assertEqual(r_cancel_unconf.status_code, 409)

            # Envío asíncrono real de riesgos devuelve HTTP 202 sin mantener abierta la petición HTTP
            def mock_submit(req: httpx.Request):
                return httpx.Response(
                    202,
                    headers={"Location": "/api/evaluaciones/asincronas/job-http-202", "Retry-After": "5"},
                    json={"trabajo_id": "job-http-202", "estado": "pendiente"},
                )

            real_client = httpx.AsyncClient(transport=httpx.MockTransport(mock_submit))
            with patch("app.adapter_runtime.httpx.AsyncClient", return_value=real_client):
                r_async = client.post("/api/agentes/riesgos/ejecutar", json={"entrada": VALID_RISK_INPUT})
            self.assertEqual(r_async.status_code, 202)
            self.assertEqual(r_async.headers["retry-after"], "5")
            self.assertTrue(r_async.headers["location"].startswith("/api/ejecuciones/"))
            body_async = r_async.json()
            self.assertEqual(body_async["status"], "waiting_remote_job")
            self.assertEqual(body_async["trabajo_remoto"]["trabajo_id"], "job-http-202")
            self.assertEqual(body_async["acciones_disponibles"], ["ver", "cancelar", "conciliar"])


if __name__ == "__main__":
    unittest.main()
