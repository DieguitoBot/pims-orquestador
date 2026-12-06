# Contratos del orquestador v1

El sobre de app/contracts.py pertenece al orquestador. No representa una versión nativa anunciada por cada grupo. ResultadoAgente mantiene agente/estado/resultado/error y añade contrato. Las rutas antiguas se conservan; los POST ahora registran su ejecución e identidad.

## Identidad y resultados

request_id, correlation_id y execution_id son UUID generados al reservar una ejecución. Se propagan como X-Request-ID, X-Correlation-ID y X-Execution-ID a los servicios. solicitud_id conserva su significado público de ID de ejecución. Si un agente ignora cabeceras, no se afirma trazabilidad dentro de sus procesos.

Exchange incluye contract_version=1.0, timestamp UTC, status, input/output, provenance, references, warnings/errors. Referencias pueden declarar standard, edition, version, document_id y locator. verified es false salvo evidencia explícita; una fuente recuperada no acredita una conclusión. Native output conserva los datos y citas originales; no se normalizan escalas ni equivalencias normativas.

Provenance distingue observed, user_provided, model_inference, recommendation, human_decision, confirmed, pending. Esta versión etiqueta entrada proporcionada y salida pendiente de contraste; no eleva respuestas de IA a confirmed. review_status se conserva, y un PENDIENTE_REVISION_AUDITOR explícito produce waiting_for_human. No hay endpoint para aprobar decisiones institucionales.

## Adaptadores

AgentAdapter define health, capabilities, validate_contract, execute, normalize_response. validate_contract comprueba soporte **local**, devuelve remote_validated=false. La validación remota de operación se obtiene al aceptar una salida con el esquema esperado; no se realiza un POST de prueba al pulsar salud.

| Adaptador | Entrada / validación de salida |
|---|---|
| Riesgos | Modelo 5×5; objeto JSON con puntaje o experimento_id; errores nativos no se convierten en éxito. Compatible con respuestas parciales históricas. |
| Incidentes | descripcion_evento; objeto con evento/categoria/resumen/clasificacion. No acredita calidad del análisis. |
| Terceros | IDs enteros positivos; ficha debe coincidir con ID; catálogo lista. Solo consulta. |
| Evidencias | Resumen debe incluir cobertura e integridad; sesión o puente. Solo consulta. |
| DSAR | case hasta 4000, scope normativa/pims/registros, hasta 8 mensajes; status=success, data con answer, mode, evidence y citations. Se preservan campos adicionales nativos. |
| Pendiente | Consentimientos, Privacy Coach, SoA y todos los transportes MCP: ninguna llamada ni proceso. |

Las salidas heredadas tienen validación estructural mínima compatible, no un JSON Schema completo de todas las variantes nativas. Ampliar fixtures con los responsables antes de acreditar compatibilidad de versiones nuevas. La fuente fijada es el commit inspeccionado, no una atestación criptográfica del servidor desplegado.

Errores se normalizan sin cuerpo remoto ni excepciones internas. HTTP 200 con error nativo, JSON inválido, redirecciones, respuestas mayores de 2 MB o compresión no acordada no se consideran operación correcta. Sin retries automáticos. Timeout total y de transporte de 1–300 s por agente; sonda 3 s; consultas 15 s. Cancelar detiene espera local, no revierte efectos remotos.

## Registro y estados

config/agents.json: enabled, maintenance, protocol, adapter, contract_version, source_commit, URL/token por nombre de variable, auth_type, health_path, timeout y capacidades. No contiene secretos ni código importable. PIMS_REGISTRY_FILE permite un archivo revisado de reemplazo. Cambios se promueven mediante ensayo y reinicio sin tareas activas; no editar en caliente durante un flujo.

registered identifica configuración pendiente de comprobar; not_configured carece de URL; adapter_pending no ejecuta; disabled/maintenance bloquean; offline no responde; incompatible indica contrato/URL no soportado; degraded indica evidencia incompleta. online requiere sonda accesible, salida de operación validada y evidencia de autenticación en una ruta protegida acordada.

reachable, authenticated, contract_validated y operation_succeeded son hechos diferentes. null significa no comprobado. La observación de última operación vive en la instancia; tras reinicio se vuelve a comprobar. Los resultados históricos sí permanecen en PostgreSQL. El contrato válido de una respuesta no demuestra vigencia del corpus ni conformidad ISO.

## Ejecuciones y flujos

Estados canónicos: running, completed, partially_completed, failed, waiting_for_agent, waiting_for_human, cancelled, interrupted. Los campos españoles permanecen para el panel existente. completed significa procesamiento terminado; no aprobación institucional. Un timeout puede ocultar una escritura exitosa remota: revisar historial antes de una solicitud nueva.

Idempotency-Key es obligatoria para POST de ejecución en producción, 8–128 caracteres seguros. Se asocia a identidad + operación + clave; la huella de entrada impide reutilizar la clave con otro caso (409). La misma clave devuelve el resultado original incluso tras reinicio. Cambiar clave puede crear otro efecto externo: no es exactly-once distribuido.

GET /api/ejecuciones lista metadatos paginados; GET /api/ejecuciones/{id} recupera snapshot; POST /api/ejecuciones/{id}/cancelar cancela espera. Un índice único y un advisory lock PostgreSQL garantizan una instancia y una ejecución activa. Sin PostgreSQL, memoria y límite 30/TTL una hora; sin durabilidad.

GET /api/v1/flujos lista DAG de config/flows.json. POST /api/v1/flujos/{id} recibe {"contract_version":"1.0","inputs":{"proveedor":{"proveedor_id":4},"expediente":{}}}. Las dependencias y ciclos se validan; paralelismo máximo 2. Los flujos históricos conservan la transferencia de contexto atribuido hacia Riesgos; el motor genérico no inventa mapeos ni mezcla resultados automáticamente.

No hay reanudación automática ni replay remoto después de reinicio. Se recupera el historial y se marca interrupted. Reanudar exige reconciliar efectos y diseñar una operación idempotente del equipo; está pendiente por seguridad.
