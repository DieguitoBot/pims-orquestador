# Matriz de compatibilidad de agentes

Inspección remota de código: 2026-12-06. Todos los commits son de `main` consultado en GitHub; **ningún servicio distribuido fue ejecutado**. Un contrato leído no acredita disponibilidad, corpus, credenciales ni persistencia real. Los puertos son valores de desarrollo, no puertos que deban publicarse.

## 1. Evidencias

| Campo | Evidencia |
|---|---|
| Repositorio | https://github.com/jhuamaniCond/auditoria-agente-tif-2 |
| Rama / commit inspeccionado | main / `d43a46411765ca3b1265b5c0bc3d10291b0e8a14` |
| Lenguaje/framework | Python / Flask + MCP |
| Puerto de desarrollo | 5000 web; 9000 MCP |
| Protocolo | HTTP + MCP stdio/streamable HTTP |
| Endpoints/herramientas verificados en código | GET /api/sesion, /api/agente/resumen; POST /login; tools estado_expediente, matriz_cobertura, verificar_integridad, registrar_evidencia |
| Autenticación | Sesión web; MCP necesita protección privada |
| Base actual | PostgreSQL; backend alternativo de archivos |
| Dependencias IA | Ollama, FAISS, LangGraph |
| Preparación real inicial | Adaptador HTTP de consulta existente; MCP pendiente |
| Limitaciones/riesgos | Resumen del expediente general, no prueba del incidente. verificar_integridad MCP anota bitácora |
| Cambios requeridos | Confirmar cuenta de servicio y alcance, no habilitar registros/aprobaciones |
| Responsable de confirmar contrato | jhuamaniCond + mantenedor del orquestador |

Fuentes leídas: [Entregable-3/agente/servidor_web.py](https://github.com/jhuamaniCond/auditoria-agente-tif-2/blob/d43a46411765ca3b1265b5c0bc3d10291b0e8a14/Entregable-3/agente/servidor_web.py), [Entregable-3/agente/servidor_mcp.py](https://github.com/jhuamaniCond/auditoria-agente-tif-2/blob/d43a46411765ca3b1265b5c0bc3d10291b0e8a14/Entregable-3/agente/servidor_mcp.py), [Entregable-3/agente/autenticacion.py](https://github.com/jhuamaniCond/auditoria-agente-tif-2/blob/d43a46411765ca3b1265b5c0bc3d10291b0e8a14/Entregable-3/agente/autenticacion.py), [Entregable-3/agente/servidor_produccion.py](https://github.com/jhuamaniCond/auditoria-agente-tif-2/blob/d43a46411765ca3b1265b5c0bc3d10291b0e8a14/Entregable-3/agente/servidor_produccion.py), [Entregable-3/pruebas/test_mcp.py](https://github.com/jhuamaniCond/auditoria-agente-tif-2/blob/d43a46411765ca3b1265b5c0bc3d10291b0e8a14/Entregable-3/pruebas/test_mcp.py), [Entregable-3/pruebas/test_documentos_pims.py](https://github.com/jhuamaniCond/auditoria-agente-tif-2/blob/d43a46411765ca3b1265b5c0bc3d10291b0e8a14/Entregable-3/pruebas/test_documentos_pims.py), [BD/db.py](https://github.com/jhuamaniCond/auditoria-agente-tif-2/blob/d43a46411765ca3b1265b5c0bc3d10291b0e8a14/BD/db.py), [BD/migracion_documentos_pims.sql](https://github.com/jhuamaniCond/auditoria-agente-tif-2/blob/d43a46411765ca3b1265b5c0bc3d10291b0e8a14/BD/migracion_documentos_pims.sql), [Entregable-3/requirements.txt](https://github.com/jhuamaniCond/auditoria-agente-tif-2/blob/d43a46411765ca3b1265b5c0bc3d10291b0e8a14/Entregable-3/requirements.txt).

Ramas consultadas: `main` (d43a46411765). PR abiertos: ninguno en la consulta.

## 2. Consentimientos

| Campo | Evidencia |
|---|---|
| Repositorio | https://github.com/Dan-Ar5/Auditoria |
| Rama / commit inspeccionado | main / `39af04543d780e7ef510fc730707a0e848066752` |
| Lenguaje/framework | Python / http.server + FastMCP |
| Puerto de desarrollo | 8765 |
| Protocolo | HTTP NDJSON + MCP stdio |
| Endpoints/herramientas verificados en código | GET /api/estado, /api/pendientes; POST /api/auditar; mcp_tool_retrieve_norms, mcp_tool_check_exceptions, mcp_tool_analyze_evidence, mcp_tool_emit_audit_report, mcp_tool_audit_consent |
| Autenticación | Sin autenticación HTTP observada; puente privado necesario |
| Base actual | JSON local HITL y gobernanza |
| Dependencias IA | BM25; Ollama opcional; backends de recuperación |
| Preparación real inicial | Adaptador especializado pendiente |
| Limitaciones/riesgos | PENDIENTE_REVISION_AUDITOR, APROBADO, RECHAZADO y EMITIDO no equivalen a autorización institucional |
| Cambios requeridos | Parser NDJSON acotado, identidad del revisor y puente; no invocar /api/decidir |
| Responsable de confirmar contrato | Dan-Ar5 + mantenedor del orquestador |

Fuentes leídas: [dashboard.py](https://github.com/Dan-Ar5/Auditoria/blob/39af04543d780e7ef510fc730707a0e848066752/dashboard.py), [mcp_server.py](https://github.com/Dan-Ar5/Auditoria/blob/39af04543d780e7ef510fc730707a0e848066752/mcp_server.py), [agente/hitl.py](https://github.com/Dan-Ar5/Auditoria/blob/39af04543d780e7ef510fc730707a0e848066752/agente/hitl.py), [agente/models.py](https://github.com/Dan-Ar5/Auditoria/blob/39af04543d780e7ef510fc730707a0e848066752/agente/models.py), [agente/backends.py](https://github.com/Dan-Ar5/Auditoria/blob/39af04543d780e7ef510fc730707a0e848066752/agente/backends.py), [requirements.txt](https://github.com/Dan-Ar5/Auditoria/blob/39af04543d780e7ef510fc730707a0e848066752/requirements.txt).

Ramas consultadas: `main` (39af04543d78), `validacion-skill-entrega2` (3ceda897a1f5). PR abiertos: ninguno en la consulta.

## 3. DSAR

| Campo | Evidencia |
|---|---|
| Repositorio | https://github.com/JeremyCruzGallegos/agente-dsar-iso27701 |
| Rama / commit inspeccionado | main / `a9420a4839c2d86d546c3eec1f796478ae6d1017` |
| Lenguaje/framework | Python / Flask + SQLAlchemy |
| Puerto de desarrollo | 5000 |
| Protocolo | HTTP REST |
| Endpoints/herramientas verificados en código | POST /api/case-analysis; GET /api/health; /api/agent/status exige DPO |
| Autenticación | X-API-Key; roles service y dpo |
| Base actual | SQLite por defecto; PostgreSQL en Compose propio (16) |
| Dependencias IA | RAG normativo; proveedor LLM configurable |
| Preparación real inicial | Contrato de análisis verificable por código; no servicio real |
| Limitaciones/riesgos | Sobre status/data; case, scope, history; rutas DPO no admiten clave service |
| Cambios requeridos | Adaptar sobre y límites, conservar evidence/citations/notice; no adoptar su Compose con otra BD/n8n |
| Responsable de confirmar contrato | JeremyCruzGallegos + mantenedor del orquestador |

Fuentes leídas: [backend/dsar_api/api/cases.py](https://github.com/JeremyCruzGallegos/agente-dsar-iso27701/blob/a9420a4839c2d86d546c3eec1f796478ae6d1017/backend/dsar_api/api/cases.py), [backend/dsar_api/api/health.py](https://github.com/JeremyCruzGallegos/agente-dsar-iso27701/blob/a9420a4839c2d86d546c3eec1f796478ae6d1017/backend/dsar_api/api/health.py), [backend/dsar_api/security.py](https://github.com/JeremyCruzGallegos/agente-dsar-iso27701/blob/a9420a4839c2d86d546c3eec1f796478ae6d1017/backend/dsar_api/security.py), [backend/dsar_api/models/dsar_request.py](https://github.com/JeremyCruzGallegos/agente-dsar-iso27701/blob/a9420a4839c2d86d546c3eec1f796478ae6d1017/backend/dsar_api/models/dsar_request.py), [backend/dsar_api/config.py](https://github.com/JeremyCruzGallegos/agente-dsar-iso27701/blob/a9420a4839c2d86d546c3eec1f796478ae6d1017/backend/dsar_api/config.py), [backend/dsar_api/services/case_service.py](https://github.com/JeremyCruzGallegos/agente-dsar-iso27701/blob/a9420a4839c2d86d546c3eec1f796478ae6d1017/backend/dsar_api/services/case_service.py), [backend/tests/test_case_analysis.py](https://github.com/JeremyCruzGallegos/agente-dsar-iso27701/blob/a9420a4839c2d86d546c3eec1f796478ae6d1017/backend/tests/test_case_analysis.py), [compose.yaml](https://github.com/JeremyCruzGallegos/agente-dsar-iso27701/blob/a9420a4839c2d86d546c3eec1f796478ae6d1017/compose.yaml).

Ramas consultadas: `feat/correcciones-pims-entrega3` (27d93f1616fc), `feat/documentos-derechos` (ab6cbc453ad0), `feat/dpo-ia-guiada` (f2a5e319e381), `feat/pims-matricula` (fce1ce45745a), `main` (a9420a4839c2). PR abiertos: [#5](https://github.com/JeremyCruzGallegos/agente-dsar-iso27701/pull/5) — Agregar documentos de derechos de titulares (PIMS UNSA) y corpus legal; [#4](https://github.com/JeremyCruzGallegos/agente-dsar-iso27701/pull/4) — Entrega 3: trazabilidad del PIMS, citas por apartado y seguimiento de oposición.

## 4. Incidentes

| Campo | Evidencia |
|---|---|
| Repositorio | https://github.com/jherson2024/agente_privacidad |
| Rama / commit inspeccionado | main / `2f092e9f82a74088df1c4f8e83f61fe57eb1037c` |
| Lenguaje/framework | Python / Flask |
| Puerto de desarrollo | 5000 |
| Protocolo | HTTP REST |
| Endpoints/herramientas verificados en código | POST /api/analizar; POST /api/chat; GET /api/incidentes; / como sonda HTTP |
| Autenticación | Sin autenticación de servicio observada |
| Base actual | PostgreSQL psycopg2, nombre por defecto gestitel |
| Dependencias IA | Ollama y RAG |
| Preparación real inicial | Adaptador existente compatible por lectura |
| Limitaciones/riesgos | descripcion_evento hasta 2000; errores 502/503/504; resultado preliminar con validacion_humana |
| Cambios requeridos | Puente privado y prueba de salida actual; no inventar /health |
| Responsable de confirmar contrato | jherson2024 + mantenedor del orquestador |

Fuentes leídas: [app.py](https://github.com/jherson2024/agente_privacidad/blob/2f092e9f82a74088df1c4f8e83f61fe57eb1037c/app.py), [app/__init__.py](https://github.com/jherson2024/agente_privacidad/blob/2f092e9f82a74088df1c4f8e83f61fe57eb1037c/app/__init__.py), [app/database.py](https://github.com/jherson2024/agente_privacidad/blob/2f092e9f82a74088df1c4f8e83f61fe57eb1037c/app/database.py), [app/routes/incidents.py](https://github.com/jherson2024/agente_privacidad/blob/2f092e9f82a74088df1c4f8e83f61fe57eb1037c/app/routes/incidents.py), [app/services/analysis_service.py](https://github.com/jherson2024/agente_privacidad/blob/2f092e9f82a74088df1c4f8e83f61fe57eb1037c/app/services/analysis_service.py), [app/services/incident_service.py](https://github.com/jherson2024/agente_privacidad/blob/2f092e9f82a74088df1c4f8e83f61fe57eb1037c/app/services/incident_service.py).

Ramas consultadas: `main` (2f092e9f82a7). PR abiertos: ninguno en la consulta.

## 5. Privacy Coach

| Campo | Evidencia |
|---|---|
| Repositorio | https://github.com/DrN25/Privacy-Coach-Agent-ISO-27701 |
| Rama / commit inspeccionado | main / `df24e45de0d3eb606984f4e103be1d15ac060301` |
| Lenguaje/framework | Python / FastAPI + LangGraph + MCP |
| Puerto de desarrollo | 8000 |
| Protocolo | HTTP + MCP stdio |
| Endpoints/herramientas verificados en código | GET /api/status; POST /api/chat; tools dspm_get_status, dspm_classify_column, graphrag_query_normative, coach_consult |
| Autenticación | Basic en production salvo /api/status |
| Base actual | SQLite WAL y ATTACH; importador PostgreSQL → SQLite no es backend PostgreSQL |
| Dependencias IA | OpenRouter; grafo y agentes internos |
| Preparación real inicial | Adaptador pendiente; no reimplementar internos |
| Limitaciones/riesgos | Herramientas de remediación/reset/ingesta tienen efectos; no exponerlas |
| Cambios requeridos | Acordar operación de lectura/análisis, Basic o puente y pruebas; preservar SQLite |
| Responsable de confirmar contrato | DrN25 + mantenedor del orquestador |

Fuentes leídas: [src/backend/api/main.py](https://github.com/DrN25/Privacy-Coach-Agent-ISO-27701/blob/df24e45de0d3eb606984f4e103be1d15ac060301/src/backend/api/main.py), [src/backend/api/routers/coach.py](https://github.com/DrN25/Privacy-Coach-Agent-ISO-27701/blob/df24e45de0d3eb606984f4e103be1d15ac060301/src/backend/api/routers/coach.py), [src/backend/api/schemas/coach.py](https://github.com/DrN25/Privacy-Coach-Agent-ISO-27701/blob/df24e45de0d3eb606984f4e103be1d15ac060301/src/backend/api/schemas/coach.py), [src/backend/core/security.py](https://github.com/DrN25/Privacy-Coach-Agent-ISO-27701/blob/df24e45de0d3eb606984f4e103be1d15ac060301/src/backend/core/security.py), [src/backend/infrastructure/database/connection.py](https://github.com/DrN25/Privacy-Coach-Agent-ISO-27701/blob/df24e45de0d3eb606984f4e103be1d15ac060301/src/backend/infrastructure/database/connection.py), [src/backend/core/config.py](https://github.com/DrN25/Privacy-Coach-Agent-ISO-27701/blob/df24e45de0d3eb606984f4e103be1d15ac060301/src/backend/core/config.py), [src/mcp_server.py](https://github.com/DrN25/Privacy-Coach-Agent-ISO-27701/blob/df24e45de0d3eb606984f4e103be1d15ac060301/src/mcp_server.py), [run.py](https://github.com/DrN25/Privacy-Coach-Agent-ISO-27701/blob/df24e45de0d3eb606984f4e103be1d15ac060301/run.py).

Ramas consultadas: `devops` (e995ef5c9e35), `main` (df24e45de0d3). PR abiertos: ninguno en la consulta.

## 6. Riesgos V3

| Campo | Evidencia |
|---|---|
| Repositorio | https://github.com/DieguitoBot/agente-riesgos-pims |
| Rama / commit inspeccionado | main / `aa5fed73826bb5576336685e4683ade1b5ae25a1` |
| Lenguaje/framework | Python / Flask |
| Puerto de desarrollo | 8180 |
| Protocolo | HTTP REST |
| Endpoints/herramientas verificados en código | GET /api/status; POST /api/evaluar; GET /api/experimento/evaluaciones; fuentes documentales protegidas |
| Autenticación | Sin auth de ejecución observada; protección documental separada; puente privado |
| Base actual | PostgreSQL propio; preservar pims_riesgos_experimental y PIMS_DATABASE_URL |
| Dependencias IA | Ollama local, FAISS y RAG |
| Preparación real inicial | Adaptador existente; no prueba real en esta auditoría |
| Limitaciones/riesgos | POST guarda evaluación; no tiene garantía de idempotencia remota; matriz 5×5 |
| Cambios requeridos | Fijar V3/commit, no reintentar escrituras; migración de datos aparte |
| Responsable de confirmar contrato | DieguitoBot + mantenedor del orquestador |

Fuentes leídas: [agente_riesgos_pims_v3/app.py](https://github.com/DieguitoBot/agente-riesgos-pims/blob/aa5fed73826bb5576336685e4683ade1b5ae25a1/agente_riesgos_pims_v3/app.py), [agente_riesgos_pims_v3/config.py](https://github.com/DieguitoBot/agente-riesgos-pims/blob/aa5fed73826bb5576336685e4683ade1b5ae25a1/agente_riesgos_pims_v3/config.py), [agente_riesgos_pims_v3/db/repositorio.py](https://github.com/DieguitoBot/agente-riesgos-pims/blob/aa5fed73826bb5576336685e4683ade1b5ae25a1/agente_riesgos_pims_v3/db/repositorio.py), [agente_riesgos_pims_v3/requirements.txt](https://github.com/DieguitoBot/agente-riesgos-pims/blob/aa5fed73826bb5576336685e4683ade1b5ae25a1/agente_riesgos_pims_v3/requirements.txt).

Ramas consultadas: `consolidacion/entrega-final-pims-v3` (fa2d2c4b5e6a), `feature/documentacion-pims-iso27701` (8383bb4b8c84), `feature/pims-documentacion-27701-v3` (2ad8ad8316f6), `feature/rag-faiss-documentos` (50d210e73fe2), `feature/rediseño-ui-ux-pims-v3` (fe5f2564f81a), `limpieza/v3-unica-version` (810fe2962569), `main` (aa5fed73826b), `mantenimiento/ajustes-finales-pims-v3` (249234023d05), `mejora/calidad-reportes-rag` (95e426ef7daf), `mejora/documentos-institucionales-y-gpu` (f496ec6b6041), `mejora/gestion-riesgos-v3` (32a95a5476a7), `trabajo/expediente-privacidad-unsa` (dba3449acb05). PR abiertos: ninguno en la consulta.

## 7. SoA

| Campo | Evidencia |
|---|---|
| Repositorio | https://github.com/gcarrillov/SOA_estudio_agente_AUDITORIA |
| Rama / commit inspeccionado | main / `e93b0a47e982d4218c184af77bc4a9959f5cdc4f` |
| Lenguaje/framework | Python / FastAPI; frontend separado |
| Puerto de desarrollo | 8000 backend (Dockerfile) |
| Protocolo | HTTP REST |
| Endpoints/herramientas verificados en código | GET /api/health; GET /api/agent/catalog; POST /api/agent/run (goal, skill, params) |
| Autenticación | JWT; catálogo y ejecución protegidos |
| Base actual | SQLite |
| Dependencias IA | Gemini, RAG y GraphRAG; fallback extractivo |
| Preparación real inicial | Adaptador de ejecución pendiente |
| Limitaciones/riesgos | Núcleo ISO/IEC 27001:2022; skills pueden escribir |
| Cambios requeridos | Acordar skill seguro y JWT de servicio, preservar norma/edición; no convertir controles |
| Responsable de confirmar contrato | gcarrillov + mantenedor del orquestador |

Fuentes leídas: [backend/app/main.py](https://github.com/gcarrillov/SOA_estudio_agente_AUDITORIA/blob/e93b0a47e982d4218c184af77bc4a9959f5cdc4f/backend/app/main.py), [backend/app/routers/agent.py](https://github.com/gcarrillov/SOA_estudio_agente_AUDITORIA/blob/e93b0a47e982d4218c184af77bc4a9959f5cdc4f/backend/app/routers/agent.py), [backend/app/security.py](https://github.com/gcarrillov/SOA_estudio_agente_AUDITORIA/blob/e93b0a47e982d4218c184af77bc4a9959f5cdc4f/backend/app/security.py), [backend/app/config.py](https://github.com/gcarrillov/SOA_estudio_agente_AUDITORIA/blob/e93b0a47e982d4218c184af77bc4a9959f5cdc4f/backend/app/config.py), [backend/app/db.py](https://github.com/gcarrillov/SOA_estudio_agente_AUDITORIA/blob/e93b0a47e982d4218c184af77bc4a9959f5cdc4f/backend/app/db.py), [backend/app/kb/frameworks.py](https://github.com/gcarrillov/SOA_estudio_agente_AUDITORIA/blob/e93b0a47e982d4218c184af77bc4a9959f5cdc4f/backend/app/kb/frameworks.py), [backend/app/llm.py](https://github.com/gcarrillov/SOA_estudio_agente_AUDITORIA/blob/e93b0a47e982d4218c184af77bc4a9959f5cdc4f/backend/app/llm.py), [backend/Dockerfile](https://github.com/gcarrillov/SOA_estudio_agente_AUDITORIA/blob/e93b0a47e982d4218c184af77bc4a9959f5cdc4f/backend/Dockerfile).

Ramas consultadas: `main` (e93b0a47e982). PR abiertos: ninguno en la consulta.

## 8. Terceros

| Campo | Evidencia |
|---|---|
| Repositorio | https://github.com/S-kkipie/agente-terceros-dpa |
| Rama / commit inspeccionado | main / `3e2599bdf789e94497259995f741cbc9d3f8ede4` |
| Lenguaje/framework | Python / Flask + MCP |
| Puerto de desarrollo | 5000 |
| Protocolo | HTTP + MCP stdio |
| Endpoints/herramientas verificados en código | GET /api/estado, /api/proveedores, /api/proveedores/<int:pid>; tools list_processors, check_dpa_status, evaluate_vendor, processors_in_breach |
| Autenticación | Sin auth HTTP observada; puente privado |
| Base actual | SQLite |
| Dependencias IA | FAISS, embeddings Ollama; varios proveedores LLM |
| Preparación real inicial | Adaptador HTTP de consulta existente |
| Limitaciones/riesgos | Matriz 4×4; aprobación humana mediante rutas propias no habilitadas |
| Cambios requeridos | Identidad de servicio, confirmar proveedor/DPA; nunca convertir 4×4 a 5×5 |
| Responsable de confirmar contrato | S-kkipie + mantenedor del orquestador |

Fuentes leídas: [src/agente_terceros/app.py](https://github.com/S-kkipie/agente-terceros-dpa/blob/3e2599bdf789e94497259995f741cbc9d3f8ede4/src/agente_terceros/app.py), [src/agente_terceros/mcp_server.py](https://github.com/S-kkipie/agente-terceros-dpa/blob/3e2599bdf789e94497259995f741cbc9d3f8ede4/src/agente_terceros/mcp_server.py), [src/agente_terceros/riesgo.py](https://github.com/S-kkipie/agente-terceros-dpa/blob/3e2599bdf789e94497259995f741cbc9d3f8ede4/src/agente_terceros/riesgo.py), [src/agente_terceros/config.py](https://github.com/S-kkipie/agente-terceros-dpa/blob/3e2599bdf789e94497259995f741cbc9d3f8ede4/src/agente_terceros/config.py), [src/agente_terceros/db.py](https://github.com/S-kkipie/agente-terceros-dpa/blob/3e2599bdf789e94497259995f741cbc9d3f8ede4/src/agente_terceros/db.py), [src/agente_terceros/llm.py](https://github.com/S-kkipie/agente-terceros-dpa/blob/3e2599bdf789e94497259995f741cbc9d3f8ede4/src/agente_terceros/llm.py).

Ramas consultadas: `main` (3e2599bdf789). PR abiertos: ninguno en la consulta.

## Cambios fuera de main

DSAR PR #4 y #5: se leyeron diffs de archivos; incorporan trazabilidad de oposición, modelo de solicitudes, fuentes/citas y documentos. No adoptados. Privacy Coach `devops`: 42 commits detrás, ninguno adelante. Consentimientos `validacion-skill-entrega2`: 13 detrás. Riesgos `consolidacion/entrega-final-pims-v3`: 3 detrás; comparación por SHA tras rechazo del URL con barra. Otras ramas de Riesgos enumeradas, no auditadas íntegramente; no se afirma equivalencia. Inventarios recursivos sin truncamiento. No se ejecutaron suites de agentes, migraciones, modelos ni corpus externos.

