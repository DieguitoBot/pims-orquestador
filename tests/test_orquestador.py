import asyncio
import json
import os
import unittest
from unittest.mock import patch

import httpx

from app.adapters import ejecutar_http
from app.models import EvaluacionIncidente
from app.registry import AGENTS
from app.workflows import flujo_incidente_riesgo


class IntegracionSimulada(unittest.IsolatedAsyncioTestCase):
    async def test_catalogo_ocho(self):
        self.assertEqual(len(AGENTS), 8)
        self.assertEqual(sum(a["integracion"] == "adaptador_inicial" for a in AGENTS.values()), 2)

    async def test_flujo_secuencial(self):
        llamadas = []
        polls = 0
        def handler(req):
            nonlocal polls
            body = json.loads(req.content) if req.content else None
            llamadas.append((req.method, req.url.path, body))
            if req.url.path == "/api/analizar":
                return httpx.Response(200, json={"categoria": "exposicion", "severidad": "alta"})
            if req.method == "POST" and req.url.path == "/api/evaluaciones/asincronas":
                self.assertIn("Idempotency-Key", req.headers)
                return httpx.Response(
                    202,
                    headers={"Location": "/api/evaluaciones/asincronas/job-seq-1", "Retry-After": "0.05"},
                    json={"trabajo_id": "job-seq-1", "estado": "pendiente"},
                )
            if req.method == "GET" and req.url.path == "/api/evaluaciones/asincronas/job-seq-1":
                polls += 1
                return httpx.Response(
                    200,
                    json={"trabajo_id": "job-seq-1", "estado": "completado", "resultado": {"puntaje": 12, "nivel": "alto"}},
                )
            return httpx.Response(404)
        transport = httpx.MockTransport(handler)
        with patch.dict(os.environ, {"INCIDENTES_URL": "http://mock", "RIESGOS_URL": "http://mock"}):
            async with httpx.AsyncClient(transport=transport) as client:
                r = await flujo_incidente_riesgo(EvaluacionIncidente(
                    descripcion="Fuga de datos personales de estudiantes",
                    probabilidad=3, impacto=4), client)
        self.assertEqual(r["estado"], "completado")
        self.assertEqual([(m, p) for m, p, _ in llamadas], [
            ("POST", "/api/analizar"),
            ("POST", "/api/evaluaciones/asincronas"),
            ("GET", "/api/evaluaciones/asincronas/job-seq-1"),
        ])
        self.assertEqual(llamadas[0][2], {"descripcion_evento": "Fuga de datos personales de estudiantes"})
        self.assertTrue(llamadas[1][2]["exigir_ia"])
        self.assertEqual(llamadas[1][2]["probabilidad"], 3)
        self.assertIn("exposicion", llamadas[1][2]["descripcion"])

    async def test_falla_incidente_sin_activar_riesgos(self):
        llamadas = []
        def handler(req):
            llamadas.append(req.url.path)
            return httpx.Response(503, json={"error": "no disponible"})
        with patch.dict(os.environ, {"INCIDENTES_URL": "http://mock", "RIESGOS_URL": "http://mock"}):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                r = await flujo_incidente_riesgo(EvaluacionIncidente(
                    descripcion="Fuga de datos personales de estudiantes",
                    probabilidad=3, impacto=4), client)
        self.assertEqual(r["estado"], "incompleto")
        self.assertEqual(llamadas, ["/api/analizar"])


if __name__ == "__main__":
    unittest.main()
