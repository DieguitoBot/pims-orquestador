# Informe final — 2026-12-06

Rama: mejora/auditoria-integracion-progresiva. Base: 434f5abaae0e2f8bead538e6695dcac350877487. Cambios locales listos para revisión, sin commit nuevo, push ni merge. Árbol inicial limpio. No se accedió al VPS ni se modificaron repositorios externos o .env existentes.

## IMPLEMENTADO

Conservados panel, cuatro adaptadores originales y ambos flujos históricos. Registro JSON de ocho agentes con versiones/commits, desactivación y mantenimiento; interfaz de adaptadores, sobre Pydantic v1, trazabilidad HTTP y DSAR individual. MCP, Consentimientos, Coach y SoA permanecen explícitamente pendientes.

Persistencia opcional PostgreSQL 17 en core: snapshots/eventos, claves idempotentes, reserva anterior al efecto externo, una instancia/ejecución activa, recuperación interrupted sin replay. Memoria para desarrollo y SQLite solo para pruebas aisladas. Historial paginado y cancelación local en API/panel. DAG configurable con dependencias y paralelismo máximo 2.

Autenticación Basic/Bearer con hashes y roles; límites de entrada/respuesta, URLs permitidas, resolución fijada en producción, bloqueo de redirects/proxies heredados, timeouts y secretos por archivos. No se automatizan aprobaciones humanas ni conversiones de matrices/normas.

Dockerfile no root con base fijada por digest, dependencias fijadas, Compose privado en pims_backend y desarrollo loopback. Migraciones y grants manuales; no PostgreSQL adicional en despliegue.

## VERIFICADO LOCALMENTE

- Línea base original: 21 pruebas aprobadas tras instalar dependencias en /tmp. Primer intento falló por falta de httpx; TestClient se bloqueó dentro del sandbox y funcionó fuera.
- Suite final: 42 descubiertas, **40 aprobadas y 2 omitidas por requerir fixture PostgreSQL explícito**, en 0.408 s.
- Las **2 pruebas PostgreSQL se ejecutaron aparte y aprobaron** con PostgreSQL 17 real, efímero, sin red ni puertos: migración/rollback, JSONB, eventos, duplicados, exclusión de instancia y permisos mínimos. No es producción ni prueba distribuida de agentes.
- DOM ampliado aprobado: catálogo, navegación, flujos, salida segura, DSAR, historial, clave idempotente y ocho agentes desconectados.
- Compose producción/desarrollo: config --quiet correcto. Docker construido; smoke HTTP real dentro del contenedor: UID 10001, health 200, ocho agentes y panel, filesystem de solo lectura y sin puertos publicados.
- Imagen local final: sha256:fd6d2b5b4dde5afde3c10db9d3037109ab088d1333a0309e210b759bb5dcd5a7.
- Compilación Python, sintaxis JS y git diff --check correctos. Advertencia de deprecación TestClient/httpx no bloqueante.

## PREPARADO PERO NO PROBADO CON AGENTES REALES

Los contratos se contrastaron con código y commits de GitHub, no con ocho servicios desplegados. Adaptador DSAR y endurecimiento HTTP usan mocks. Autenticación de servicio, certificados/SNI, corpus, inferencia y persistencia nativa necesitan ensayo individual. Las salidas heredadas tienen validación estructural compatible, no cobertura de todas las variantes posibles. No se acredita conformidad ISO.

## PENDIENTE DE LOS OTROS EQUIPOS

Confirmar ficha de contrato/commit, operaciones, identidad, errores, aprobación humana y efectos externos. Implementar adaptaciones especializadas restantes y cliente MCP real. Las ramas adicionales de Riesgos se enumeraron; no todas fueron auditadas íntegramente. DSAR tiene PR abiertos no adoptados.

No hay reanudación automática: está pendiente un contrato remoto de idempotencia y conciliación. Se conserva historial y se marca interrupted. La idempotencia central no garantiza exactly-once distribuido ni evita duplicados enviados con una clave nueva.

## PENDIENTE DE DESPLIEGUE

Autorizar y ensayar SQL/grants en VPS, montar secretos con permisos para UID 10001, verificar autenticación TCP, configurar proxy HTTPS/hosts/orígenes y límites de tráfico. Fijar retención, restauración y copias externas automáticas. Los roles comparten historial PIMS; no hay aislamiento por expediente ni SSO. Los snapshots pueden contener información personal autorizada; la redacción de secretos no anonimiza texto libre.

## Documentación y archivos

- Diagnóstico, incompatibilidades, fuentes/commits y plan: AUDITORIA_ORQUESTADOR.md, MATRIZ_COMPATIBILIDAD_AGENTES.md, PLAN_INTEGRACION_PROGRESIVA.md.
- Contratos y limitaciones: CONTRATOS_V1.md.
- Compañeros: ../GUIA_INTEGRACION_PARA_GRUPOS.md.
- Procedimiento de despliegue y rollback: ../DESPLIEGUE_VPS.md.
- Nuevos módulos: app/agent_specs.py, adapter_runtime.py, contracts.py, transport.py, tracing.py, security.py, redaction.py, storage.py, flow_engine.py, observations.py.
- Evolucionados: app/main.py, config.py, adapters.py, consultations.py, cooperation.py, executions.py, models.py, status.py; panel HTML/JS; puente_grupo.py.
- Configuración: config/agents.json, config/flows.json, deploy/runtime.env.example, .env.example, requirements.lock, requirements.txt, Dockerfile, .dockerignore, compose.yaml, compose.dev.yaml, .gitignore.
- Migraciones: migrations/001_core.up.sql, 001_core.grants.sql, 001_core.down.sql. El down elimina historial: no usar como rollback normal.
- Pruebas: tests/test_modernization.py, test_postgres_isolated.py, panel_dom.cjs; suite original conservada. Utilidad scripts/crear_identidad.py. README y guías anteriores actualizados.

Para revisar: git diff y git status --short. Para repetir suite: python -m unittest discover -s tests -v con requirements.lock instalado. Las instrucciones del VPS son un procedimiento futuro, no acciones ejecutadas.

## Cierre de revisión

Corregida la correspondencia de estados individuales con el sobre v1; añadido timeout al cerrojo PostgreSQL y rechazo de versiones de migración futuras. Se verificó autenticación Basic con hash scrypt. Suite final y DOM repetidos tras estas correcciones; PostgreSQL aislado: 2 pruebas OK en 0.167 s. Documento histórico VALIDACION_PANEL actualizado. No hay tareas locales de implementación pendientes identificadas; los pendientes externos se mantienen explícitos arriba.
