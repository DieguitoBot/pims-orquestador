-- Revisar y ejecutar manualmente por dueño de objetos / administrador designado.
-- El esquema core ya debe existir y NO pertenecer a la cuenta runtime.
BEGIN;
REVOKE ALL ON core.executions, core.execution_events, core.schema_migrations FROM PUBLIC;
GRANT CONNECT ON DATABASE pims TO pims_orquestador;
GRANT USAGE ON SCHEMA core TO pims_orquestador;
GRANT SELECT, INSERT, UPDATE ON core.executions TO pims_orquestador;
GRANT SELECT, INSERT ON core.execution_events TO pims_orquestador;
GRANT SELECT ON core.schema_migrations TO pims_orquestador;
GRANT USAGE ON SEQUENCE core.execution_events_id_seq TO pims_orquestador;
-- Sin CREATE, DELETE, TRUNCATE, ownership ni permisos en esquemas de agentes.
COMMIT;
