"""Opt-in: únicamente el socket del contenedor efímero documentado en /tmp."""
import os
import time
import unittest
from pathlib import Path
from uuid import uuid4
from app.storage import SQLStore, StorageError

SOCKET = os.getenv("PIMS_TEST_PG_SOCKET", "")


@unittest.skipUnless(SOCKET == "/tmp/pims-orq-pg17-socket", "Requiere PostgreSQL 17 efímero explícito, sin producción")
class PostgreSQL17Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import psycopg
        cls.admin = psycopg.connect(host=SOCKET, dbname="pims", user="postgres", autocommit=True)
        version = cls.admin.execute("SHOW server_version_num").fetchone()[0]
        if not version.startswith("17"):
            raise RuntimeError("Fixture requiere PostgreSQL 17")
        # Este fixture debe estar vacío: falla si encuentra objetos preexistentes.
        cls.admin.execute("CREATE ROLE pims_orquestador LOGIN")
        cls.admin.execute("CREATE SCHEMA core")
        cls.admin.execute("CREATE SCHEMA restricted_agent")
        cls.admin.execute("CREATE TABLE restricted_agent.private_data (id integer)")
        cls.admin.execute(Path("migrations/001_core.up.sql").read_text())
        cls.admin.execute(Path("migrations/001_core.grants.sql").read_text())
        cls.dsn = f"host={SOCKET} dbname=pims user=pims_orquestador"

    @classmethod
    def tearDownClass(cls):
        # Rollback probado solo en esta base efímera creada por el fixture.
        cls.admin.execute(Path("migrations/001_core.down.sql").read_text())
        cls.admin.close()

    def test_runtime_least_privilege_and_single_instance(self):
        import psycopg
        store = SQLStore(self.dsn)
        try:
            with self.assertRaises(StorageError):
                SQLStore(self.dsn)
            for sql in ("CREATE TABLE core.forbidden(id int)",
                        "SELECT * FROM restricted_agent.private_data",
                        "TRUNCATE core.executions",
                        "DELETE FROM core.execution_events",
                        "UPDATE core.schema_migrations SET version=2"):
                with self.subTest(sql=sql):
                    with psycopg.connect(self.dsn, autocommit=True) as c:
                        with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                            c.execute(sql)
        finally:
            store.close()

    def test_jsonb_history_events_and_duplicate_reservation(self):
        key = str(uuid4())
        snapshot = {"solicitud_id":key,"status":"running","estado":"en_curso",
                    "actualizado":time.time(),"pasos":[],"contract_version":"1.0"}
        store = SQLStore(self.dsn)
        try:
            store.save(snapshot,create=True,key=key,fingerprint="same-input")
            with self.assertRaises(StorageError):
                store.save({**snapshot,"solicitud_id":str(uuid4())},create=True,key=key,fingerprint="same-input")
            snapshot.update(status="completed",estado="completado")
            store.save(snapshot)
            self.assertEqual(store.get(key)["status"],"completed")
            self.assertEqual(store.by_key(key)[0],"same-input")
        finally:
            store.close()
        store = SQLStore(self.dsn)
        try:
            self.assertEqual(store.get(key)["contract_version"],"1.0")
            self.assertTrue(any(r["solicitud_id"] == key for r in store.list()))
        finally:
            store.close()
        events = self.admin.execute("SELECT count(*) FROM core.execution_events WHERE execution_id=%s",(key,)).fetchone()[0]
        self.assertEqual(events,2)
