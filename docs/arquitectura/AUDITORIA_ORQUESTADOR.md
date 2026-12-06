# Auditoría inicial — 2026-12-06

## Base y procedimiento

Repositorio local completo inventariado (app, web, scripts, tests, docs, dependencias y configuración de ejemplo; fuentes tipográficas binarias no ejecutables). Rama inicial `mejora/integracion-pims-vps`, commit `434f5abaae0e2f8bead538e6695dcac350877487`. Árbol limpio, sin cambios locales que respaldar. Rama de trabajo: `mejora/auditoria-integracion-progresiva`. Crear la rama requirió permiso del entorno porque .git estaba montado solo lectura. Sin push/merge.

Antes de editar implementación se ejecutó `python -m unittest discover -s tests -v`: 3 errores de importación por falta de httpx. Se creó /tmp/pims-audit-venv e instalaron las dependencias declaradas. La suite quedó bloqueada en el hilo de TestClient dentro del sandbox; fuera del sandbox terminó: **21 tests, OK**, 0.091 s. Todos usan mocks; no demuestra integración distribuida. Se conserva esta línea base para comparación.

Se consultaron metadatos, main/commit, árboles recursivos, ramas y PR abiertos de ocho repositorios mediante GitHub. Ver matriz con enlaces inmutables. La infraestructura VPS descrita por el usuario se trata como información proporcionada, no como inspección técnica propia.

## Arquitectura y funcionalidades existentes

FastAPI sirve panel HTML/JS/CSS local y API; registro Python de ocho agentes. Adaptadores de Incidentes/Riesgos POST y consultas Terceros/Evidencias GET con login de sesión. Flujo corto Incidentes → Riesgos se detiene ante fallo del primero. Objetivo de proveedor coordina cuatro etapas y conserva resultados parciales, procedencia contextual y revisión humana; matrices separadas. No requiere LLM del orquestador.

executions.py usa diccionario, tareas asyncio, TTL de una hora y máximo 30; permite un objetivo activo. Reinicio pierde todo el historial central. API individual no comparte ese límite. Panel muestra progreso y descargas sin localStorage. Puente de grupos usa allowlist de rutas y token, destino loopback. Utilidades generan/importan fichas privadas.

## Hallazgos y prioridad

| Prioridad | Hallazgo | Consecuencia |
|---|---|---|
| Alta | Panel/API sin auth ni roles | Cualquiera con acceso puede ejecutar y consultar resultados |
| Alta | Sin persistencia/idempotencia durable | Reinicio y reenvíos pueden perder seguimiento o duplicar escrituras remotas |
| Alta | URLs de ejecución sin validación central | Riesgo SSRF por configuración errónea; validación del catálogo no protege ejecución |
| Alta | Respuestas POST aceptan cualquier JSON, sin límites de streaming | Contrato incompatible puede parecer completado; consumo de memoria |
| Alta | Sin identidad uniforme ni versiones | Difícil atribuir cada llamada y detectar cambios |
| Media | Comprobación HTTP solo status code | No verifica autenticación, esquema de salida, modelo ni corpus |
| Media | Evidencias /api/sesion responde aunque no haya sesión | Un 200 no acredita autorización |
| Media | Puente limita respuesta después de cargarla | Límite tardío de memoria |
| Media | Dependencias con rangos amplios, sin contenedor | Despliegue no reproducible |
| Media | Cuatro adaptadores pendientes | No equivale a ocho integraciones |

README menciona seis pendientes en un diagrama aunque hay cuatro adaptadores; los textos de memoria son correctos para v0.3 y necesitarán actualización con persistencia. La prueba real previa de Riesgos mencionada por documentación histórica no se repitió aquí. No se debe usar como resultado de esta auditoría.

## Decisiones de evolución

Conservar rutas, modelos españoles, panel y dos flujos existentes; agregar contrato v1 y estados explícitos sin retirar compatibilidad. Registro declarativo revisado por operador, sin carga remota de plugins. Adaptadores independientes con transporte HTTP acotado. MCP queda pendiente hasta implementar y validar un cliente/puente real; no ejecutar comandos stdio suministrados por usuarios.

PostgreSQL 17 únicamente para historial del orquestador, en core y con cuenta pims_orquestador. No copiar tablas de agentes. Migración manual separada del arranque. Memoria para desarrollo y backend SQLite únicamente para pruebas de durabilidad aisladas. Un worker y una ejecución mutante activa, sin cola externa.

Idempotencia local durable no proporciona exactly-once remoto: si la conexión cae después de un POST, marcar resultado incierto y exigir conciliación humana. Al reiniciar, interrumpir ejecuciones activas sin repetirlas.

## No verificado / decisiones externas

Permisos definitivos core, disponibilidad del VPS, respaldo/restauración de core, proxy/HTTPS, autenticación real, capacidad y consumo de modelos, puentes desplegados, corpus y semántica normativa institucional. No se verificó conformidad ISO ni equivalencia de controles. Requiere equipos y responsables del PIMS. Ningún dato de producción ni contraseña solicitado.
