-- DESTRUCTIVO: solo ensayo vacío o autorización expresa tras respaldo verificable.
-- Rollback de aplicación normalmente NO necesita ejecutar este archivo.
BEGIN;
DROP TABLE core.execution_events;
DROP TABLE core.executions;
DROP TABLE core.schema_migrations;
COMMIT;
