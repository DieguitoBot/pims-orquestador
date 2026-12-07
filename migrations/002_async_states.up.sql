-- Aplicación MANUAL en ventana controlada con identidad migradora autorizada; nunca runtime.
-- Amplía estados explícitos en core.executions conservando compatibilidad con filas históricas (p. ej. waiting_for_agent).
BEGIN;
ALTER TABLE core.executions DROP CONSTRAINT IF EXISTS executions_status_check;
ALTER TABLE core.executions ADD CONSTRAINT executions_status_check CHECK (status IN (
    'running',
    'waiting_remote_job',
    'completed',
    'partially_completed',
    'failed',
    'waiting_for_agent',
    'agent_unconfigured',
    'adapter_pending',
    'waiting_for_human',
    'cancelled',
    'interrupted'
));
CREATE INDEX IF NOT EXISTS executions_waiting_remote
    ON core.executions(updated DESC)
    WHERE status = 'waiting_remote_job';
INSERT INTO core.schema_migrations(version) VALUES (2)
    ON CONFLICT (version) DO NOTHING;
COMMIT;
