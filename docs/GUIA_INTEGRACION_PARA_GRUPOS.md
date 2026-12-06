# Integración de cada grupo con PIMS

Cada grupo ejecuta **solo su agente y sus dependencias**. No necesita instalar los otros siete ni migrar su base. El orquestador consume una API privada; no copia código ni accede directamente a sus tablas.

## Ficha que debe entregar el responsable

Enviar por canal privado: ID del agente, responsable, repositorio, rama y **SHA de commit ensayado**, versión de contrato, URL privada, puerto real, operación/método/ruta o herramienta MCP, ejemplo de entrada/salida con datos ficticios, autenticación, timeout esperado, dependencias IA y almacenamiento actual. Declarar efectos externos, estados humanos, límites, errores y si soporta idempotencia.

Nunca enviar contraseñas administrativas, archivos .env completos, DNI, expedientes, contratos reales ni documentos completos al repositorio. La identidad debe ser de servicio y tener solo los permisos necesarios. Los secretos se entregan por canal privado o se conservan en el puente del grupo.

## Contratos existentes que se conservarán

| Grupo | Operación inspeccionada / situación |
|---|---|
| Evidencias | GET /api/agente/resumen; sesión web o puente. Cobertura general no acredita un incidente concreto. |
| Consentimientos | POST /api/auditar con texto y nombre, respuesta NDJSON. Adaptador de colaboración pendiente; MCP stdio también pendiente. |
| DSAR | POST /api/case-analysis con case, scope, history; X-API-Key service. Sobre status/data. Adaptador local preparado con mocks. |
| Incidentes | POST /api/analizar con descripcion_evento hasta 2000 caracteres. |
| Privacy Coach | GET /api/status disponible; operación de análisis por acordar. Mantener SQLite y agentes internos. |
| Riesgos V3 | POST /api/evaluar; mantener BD y documentos originales. El POST puede guardar datos: no repetir sin consultar historial. |
| SoA | /api/agent/catalog y /api/agent/run con JWT; skill seguro por acordar. Conservar ISO/IEC 27001:2022. |
| Terceros | GET /api/proveedores y /api/proveedores/{id}. Mantener matriz 4×4 y decisiones de Legal. |

Estos endpoints se verificaron en **código**, no contra servicios desplegados. Consultar [matriz con commits y fuentes](arquitectura/MATRIZ_COMPATIBILIDAD_AGENTES.md). No es obligatorio inventar /health ni implementar el sobre v1 dentro del agente: el adaptador traduce el contrato nativo. Si ya existe versión o endpoint de capacidades, incluirlo en la ficha; si no existe, declarar el commit y el contrato revisado.

## Autenticación y pruebas locales

1. Arrancar agente con sus instrucciones, en loopback. Probar su operación con un caso ficticio y guardar salida de ejemplo sin secretos.
2. Si carece de autenticación adecuada, usar el puente de allowlist descrito en [CONECTAR_GRUPOS](CONECTAR_GRUPOS.md). El token Bearer del puente es distinto del secreto nativo. DSAR directo usa X-API-Key; mediante puente, el registro del orquestador debe usar auth_type=bearer y deployment_mode=private_bridge.
3. Compartir solo la URL privada acordada. El servidor no sigue redirects y rechaza URLs con credenciales, rutas base, query o fragmentos. No exponer 5432, Ollama, pgAdmin ni n8n.
4. Diego fija URL/commit en una configuración de ensayo, ejecuta contrato con mocks y después una prueba real individual. Probar ausencia de servicio, credencial incorrecta, timeout y respuesta incompatible. Conservar los IDs de solicitud y evaluación.
5. Antes del VPS, hacer una prueba conjunta con datos ficticios y comprobar el resultado en el historial **nativo**. Una sonda HTTP 200 no significa integración completa.

Para el puente, desde una copia del orquestador:

```bash
# Linux
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
.venv/bin/python scripts/preparar_grupo.py incidentes --puerto 5000
.venv/bin/python -m uvicorn scripts.puente_grupo:app --host 127.0.0.1 --port 9100
```

```powershell
# Windows PowerShell (sin cambiar la política de ejecución)
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
.\.venv\Scripts\python.exe scripts/preparar_grupo.py incidentes --puerto 5000
.\.venv\Scripts\python.exe -m uvicorn scripts.puente_grupo:app --host 127.0.0.1 --port 9100
```

Sustituir grupo y puerto por los **reales**. No ejecutar importadores sobre un .env que deba conservarse sin revisar: scripts/conectar_grupo.py actualiza las claves de ese grupo. En esta modernización no se ejecutó sobre archivos .env existentes.

## IA, cambios y aprobaciones

Declarar modelo/proveedor, embeddings, RAM/CPU aproximada, corpus requerido, modo sin IA y ubicación de inferencia. El VPS no ejecutará ocho modelos grandes por defecto.

Un cambio incompatible exige nueva versión/ficha y ejemplos de contrato; avisar antes de promoverlo, mantener versión anterior si es viable y desactivar temporalmente el agente durante la transición. No se despliega automáticamente el último main.

Conservar referencias, documento/versión, norma/edición, fuentes, citas e IDs de incidente/riesgo/proveedor/DSAR. Una recomendación no es una decisión. En Consentimientos preservar PENDIENTE_REVISION_AUDITOR, APROBADO y RECHAZADO con revisor y fecha; el orquestador no llama rutas de aprobación. La matriz 4×4 de Terceros no se transforma en 5×5.

Si el agente no funciona todavía, enviar ficha incompleta con pendientes y mantenerlo desactivado o adapter_pending. No crear respuestas ficticias. Los demás agentes pueden seguir operando.
