-- Rollback MANUAL de migración 002 (solo si no existen filas en estados nuevos o tras conciliarlas).
BEGIN;
DROP INDEX IF EXISTS core.executions_waiting_remote;
UPDATE core.executions
   SET status = CASE
       WHEN status IN ('agent_unconfigured', 'adapter_pending') THEN 'waiting_for_agent'
       WHEN status = 'waiting_remote_job' THEN 'interrupted'
       ELSE status
   END
 WHERE status IN ('agent_unconfigured', 'adapter_pending', 'waiting_remote_job');
ALTER TABLE core.executions DROP CONSTRAINT IF EXISTS executions_status_check;
ALTER TABLE core.executions ADD CONSTRAINT executions_status_check CHECK (status IN (
    'running',
    'completed',
    'partially_completed',
    'failed',
    'waiting_for_agent',
    'waiting_for_human',
    'cancelled',
    'interrupted'
));
DELETE FROM core.schema_migrations WHERE version = 2;
COMMIT;
