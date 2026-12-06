# Plan de integración progresiva

1. **A — Diagnóstico:** fijar commits y matriz; suite base; revisar discrepancias. Entregables de auditoría preceden a cambios de código.
2. **B — Contratos y aislamiento:** registro declarativo de ocho agentes; conservar IDs de panel (evidencias corresponde a auditoria_tif, incidentes a privacidad, consentimientos a auditoria, soa_studio a soa; no renombrar esquemas). Contrato local v1, transporte común seguro, adaptadores y estados diferenciados. Una versión local no implica soporte nativo de ese sobre en cada agente.
3. **C — Historial:** migración manual de objetos core, eventos y snapshots; cuenta runtime sin DDL. Persistir antes del efecto externo. Idempotencia por identidad/operación/clave; conflicto si cambia entrada. Recuperación como interrupted; sin replay automático de POST.
4. **D — Agentes:** primero Riesgos V3 e Incidentes, después consultas de Terceros y Evidencias. Adaptar DSAR según código; Consentimientos, Coach y SoA solo al acordar operaciones permitidas y revisión humana. MCP debe quedar explícitamente pendiente donde no exista cliente. Probar cada commit en ensayo, nunca seguir main automáticamente.
5. **E — Despliegue:** contenedor no root, un worker, red externa pims_backend, sin PostgreSQL adicional ni puertos públicos. Auth y roles, allowlist por host, secretos por archivos. Concurrencia acotada; ningún LLM en orquestador.
6. **F — Validación:** regresión local, contratos con MockTransport, persistencia/reinicio/idempotencia, permisos y fallos. Luego ensayo PostgreSQL 17 aislado y prueba distribuida con casos ficticios. Ensayo VPS y promoción requieren autorización separada.

## Puertas de aceptación por agente

Registrado → configurado → adaptador disponible → transporte accesible → autenticación comprobada → contrato de operación válido → operación exitosa. Guardar evidencia con commit, fecha y límite de la comprobación. Una sonda de salud no completa esta cadena. Estado degraded es preferible a online sin prueba suficiente. Un cambio de contrato no compatible se bloquea sin cambiar silenciosamente el adaptador.

Cada equipo confirma URL privada, puerto real, versión/commit, operación y esquema, identidad de servicio, dependencias IA, almacenamiento actual, efectos externos y mecanismo de idempotencia. Sin servicio disponible, conservar registro pendiente y ejecutar otras tareas.

## Migraciones de los agentes (trabajo posterior)

No mover datos V3 ni cambiar pims_riesgos_experimental; inventariar tablas, backups y conteos con su responsable, ensayar export/import en copia, probar rollback y reconciliar IDs antes de proponer cualquier migración. Coach, SoA y Terceros conservan SQLite. Nunca mapear matriz 4×4 a 5×5 ni ISO 27001:2022 a 27701:2025 de forma implícita.

## Ensayo y rollback

Revisar SQL y permisos por administrador designado; aplicar solo en BD de ensayo. Arranque comprueba versión existente, no ejecuta DDL. Probar reinicio con tarea activa, historial y clave duplicada. En fallo detener nuevas ejecuciones, conciliar efectos externos y volver a imagen/configuración anterior compatible con el esquema; conservar core. El down SQL es destructivo y se reserva para ensayo vacío o autorización expresa tras respaldo.
