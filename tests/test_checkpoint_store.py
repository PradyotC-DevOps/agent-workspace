"""Unit tests for memory/checkpoint_store.py."""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from memory.checkpoint_store import (
    add_memory,
    connect,
    get_last_checkpoint,
    get_latest_checkpoint,
    init_schema,
    record_checkpoint,
    search_memory,
)


class CheckpointStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self.tmp.name) / "test_memory.db")
        self.conn = connect(self.db_path)
        init_schema(self.conn, dim=4)

    def tearDown(self) -> None:
        self.conn.close()
        self.tmp.cleanup()

    def test_wal_and_foreign_keys_enabled(self) -> None:
        journal_mode = self.conn.execute("PRAGMA journal_mode;").fetchone()[0]
        fk_enabled = self.conn.execute("PRAGMA foreign_keys;").fetchone()[0]
        self.assertEqual(journal_mode.lower(), "wal")
        self.assertEqual(fk_enabled, 1)

    def test_foreign_key_rejects_orphan_checkpoint(self) -> None:
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute(
                "INSERT INTO checkpoints (run_id, step_index, step_name, status, created_at) "
                "VALUES ('missing-run', 1, 'step', 'done', 0.0)"
            )

    def test_record_and_resume_checkpoint(self) -> None:
        cid = record_checkpoint(
            self.conn,
            run_id="run-1",
            step_index=1,
            step_name="step-a",
            status="done",
            goal="test-goal",
            summary="First step",
            prompt_tokens=10,
            completion_tokens=5,
        )
        self.assertGreater(cid, 0)
        last = get_last_checkpoint(self.conn, "run-1")
        self.assertIsNotNone(last)
        self.assertEqual(last["step_name"], "step-a")
        self.assertEqual(get_latest_checkpoint(self.conn)["id"], cid)

    def test_add_and_search_memory(self) -> None:
        doc_id = add_memory(
            self.conn,
            content="isolated workspace",
            embedding=[0.1, 0.2, 0.3, 0.4],
            run_id="run-1",
            source="test",
        )
        self.assertGreater(doc_id, 0)
        hits = search_memory(self.conn, [0.1, 0.2, 0.3, 0.4], limit=1)
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["content"], "isolated workspace")
        self.assertAlmostEqual(hits[0]["distance"], 0.0, places=5)

    def test_add_memory_is_atomic_on_dim_mismatch(self) -> None:
        with self.assertRaises(Exception):
            add_memory(
                self.conn,
                content="bad vector",
                embedding=[0.1, 0.2],  # wrong dim (expected 4)
                run_id="run-1",
            )
        count = self.conn.execute("SELECT COUNT(*) FROM memory_docs;").fetchone()[0]
        self.assertEqual(count, 0)


if __name__ == "__main__":
    unittest.main()
