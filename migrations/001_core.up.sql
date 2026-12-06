-- Aplicación MANUAL en ensayo, con identidad migradora autorizada; nunca runtime.
BEGIN;
CREATE TABLE core.schema_migrations (
    version integer PRIMARY KEY,
    applied_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE core.executions (
    id text PRIMARY KEY,
    idem_key text UNIQUE,
    fingerprint text NOT NULL,
    status text NOT NULL CHECK (status IN (
        'running','completed','partially_completed','failed','waiting_for_agent',
        'waiting_for_human','cancelled','interrupted')),
    snapshot jsonb NOT NULL,
    updated double precision NOT NULL
);
CREATE UNIQUE INDEX executions_one_running ON core.executions(status) WHERE status='running';
CREATE INDEX executions_updated ON core.executions(updated DESC);
CREATE TABLE core.execution_events (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    execution_id text NOT NULL REFERENCES core.executions(id),
    status text NOT NULL,
    created double precision NOT NULL
);
CREATE INDEX execution_events_execution ON core.execution_events(execution_id, id);
INSERT INTO core.schema_migrations(version) VALUES (1);
COMMIT;
