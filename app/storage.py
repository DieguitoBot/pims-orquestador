"""Snapshots y eventos transaccionales. PostgreSQL runtime no ejecuta DDL."""
import json
import sqlite3
from contextlib import contextmanager
from .redaction import redact

V1_STATUS_FALLBACK = {
    "agent_unconfigured": "waiting_for_agent",
    "adapter_pending": "waiting_for_agent",
    "waiting_remote_job": "running",
}


class StorageError(RuntimeError):
    pass


class SQLStore:
    def __init__(self, dsn=None, *, sqlite_path=None):
        self.dsn, self.sqlite_path = dsn, sqlite_path
        self.prefix = "" if sqlite_path else "core."
        self.placeholder = "?" if sqlite_path else "%s"
        self.lease = None
        self.schema_version = 2
        if sqlite_path:
            # Exclusivamente backend de pruebas; nunca migración productiva.
            with self.connection() as c:
                c.executescript("""
                    CREATE TABLE IF NOT EXISTS executions (
                        id TEXT PRIMARY KEY, idem_key TEXT UNIQUE, fingerprint TEXT NOT NULL,
                        status TEXT NOT NULL, snapshot TEXT NOT NULL, updated REAL NOT NULL);
                    CREATE UNIQUE INDEX IF NOT EXISTS one_running ON executions(status) WHERE status='running';
                    CREATE TABLE IF NOT EXISTS execution_events (
                        id INTEGER PRIMARY KEY, execution_id TEXT NOT NULL,
                        status TEXT NOT NULL, created REAL NOT NULL);
                """)
        else:
            import psycopg
            from psycopg.conninfo import conninfo_to_dict
            try:
                options = conninfo_to_dict(dsn)
            except Exception:
                raise StorageError("Configuración PostgreSQL inválida") from None
            if options.get("user") != "pims_orquestador" or options.get("dbname") != "pims":
                raise StorageError("Usar identidad pims_orquestador y base pims")
            try:
                self.lease = psycopg.connect(dsn, connect_timeout=5, autocommit=True,
                    options="-c statement_timeout=5000 -c lock_timeout=3000")
                if self.lease.execute("SHOW server_version_num").fetchone()[0][:2] != "17":
                    raise StorageError("Se requiere PostgreSQL 17")
                if not self.lease.execute("SELECT pg_try_advisory_lock(277012025)").fetchone()[0]:
                    raise StorageError("Otra instancia del orquestador ya está activa")
                version = self.lease.execute("SELECT max(version) FROM core.schema_migrations").fetchone()[0]
                if version not in (1, 2):
                    raise StorageError("Migración core pendiente o incompatible")
                self.schema_version = int(version)
            except Exception:
                self.close()
                raise StorageError("No se pudo verificar esquema o exclusividad de core") from None

    @contextmanager
    def connection(self):
        try:
            if self.lease is not None:
                # Una instancia que perdió su cerrojo no debe seguir escribiendo.
                self.lease.execute("SELECT 1")
            if self.sqlite_path:
                c = sqlite3.connect(self.sqlite_path, timeout=3)
            else:
                import psycopg
                c = psycopg.connect(self.dsn, connect_timeout=5,
                                    options="-c statement_timeout=5000 -c lock_timeout=3000")
            try:
                with c:
                    yield c
            finally:
                c.close()
        except Exception as exc:
            if isinstance(exc, (ValueError, StorageError)):
                raise
            raise StorageError("Historial central no disponible; no repetir acciones remotas") from None

    def _decode(self, value):
        return json.loads(value) if isinstance(value, str) else value

    def _db_status(self, canonical_status: str) -> str:
        if not self.sqlite_path and self.schema_version == 1:
            return V1_STATUS_FALLBACK.get(canonical_status, canonical_status)
        return canonical_status

    def get(self, id_):
        with self.connection() as c:
            row = c.execute(f"SELECT snapshot FROM {self.prefix}executions WHERE id={self.placeholder}", (id_,)).fetchone()
        return self._decode(row[0]) if row else None

    def by_key(self, key):
        with self.connection() as c:
            row = c.execute(f"SELECT fingerprint,snapshot FROM {self.prefix}executions WHERE idem_key={self.placeholder}", (key,)).fetchone()
        return (row[0], self._decode(row[1])) if row else None

    def list(self, limit=100, offset=0, *, summaries=False):
        fields = ("solicitud_id", "execution_id", "request_id", "correlation_id",
                  "estado", "status", "actualizado", "operation", "contract_version",
                  "trabajo_remoto")
        if summaries:
            columns = ",".join(
                f"json_extract(snapshot, '$.{k}')" if self.sqlite_path else f"snapshot->'{k}'" if k == "trabajo_remoto" else f"snapshot->>'{k}'"
                for k in fields)
        else:
            columns = "snapshot"
        with self.connection() as c:
            rows = c.execute(f"SELECT {columns} FROM {self.prefix}executions ORDER BY updated DESC LIMIT {self.placeholder} OFFSET {self.placeholder}",
                             (limit, offset)).fetchall()
        if summaries:
            items = []
            for row in rows:
                entry = dict(zip(fields, row))
                if isinstance(entry.get("trabajo_remoto"), str):
                    try:
                        entry["trabajo_remoto"] = json.loads(entry["trabajo_remoto"])
                    except ValueError:
                        entry["trabajo_remoto"] = None
                if isinstance(entry.get("actualizado"), str):
                    try:
                        entry["actualizado"] = float(entry["actualizado"])
                    except ValueError:
                        pass
                items.append(entry)
            return items
        return [self._decode(row[0]) for row in rows]

    def running(self):
        with self.connection() as c:
            rows = c.execute(f"SELECT snapshot FROM {self.prefix}executions WHERE status='running'").fetchall()
        items = [self._decode(row[0]) for row in rows]
        return [item for item in items if item.get("status") != "waiting_remote_job"]

    def waiting_remote(self):
        with self.connection() as c:
            if not self.sqlite_path and self.schema_version == 1:
                rows = c.execute(f"SELECT snapshot FROM {self.prefix}executions WHERE snapshot->>'status'='waiting_remote_job'").fetchall()
            else:
                rows = c.execute(f"SELECT snapshot FROM {self.prefix}executions WHERE status='waiting_remote_job'").fetchall()
        return [self._decode(row[0]) for row in rows]

    def save(self, snapshot, *, create=False, key=None, fingerprint=None):
        clean = redact(snapshot)
        db_status = self._db_status(clean["status"])
        values = (db_status, json.dumps(clean, ensure_ascii=False), clean["actualizado"], clean["solicitud_id"])
        with self.connection() as c:
            if create:
                marks = ",".join([self.placeholder] * 6)
                c.execute(f"INSERT INTO {self.prefix}executions(id,idem_key,fingerprint,status,snapshot,updated) VALUES({marks})",
                          (clean["solicitud_id"], key, fingerprint, *values[:3]))
            else:
                p = self.placeholder
                c.execute(f"UPDATE {self.prefix}executions SET status={p},snapshot={p},updated={p} WHERE id={p}", values)
            marks = ",".join([self.placeholder] * 3)
            c.execute(f"INSERT INTO {self.prefix}execution_events(execution_id,status,created) VALUES({marks})",
                      (clean["solicitud_id"], clean["status"], clean["actualizado"]))

    def close(self):
        if self.lease:
            self.lease.close()
            self.lease = None
