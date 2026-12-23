"""Lightweight sqlite-vec checkpoint, token-log, summary, and RAG memory store."""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import struct
import time
from pathlib import Path

import sqlite_vec


DEFAULT_DB_PATH = os.environ.get("AGENT_MEMORY_DB", "/data/memory/agent_memory.db")
EMBED_DIM = int(os.environ.get("AGENT_EMBED_DIM", "8"))  # Swap to e.g. 384/768/1536 for real models.


def serialize_f32(vector: list[float]) -> bytes:
    return struct.pack(f"{len(vector)}f", *vector)


def connect(db_path: str = DEFAULT_DB_PATH) -> sqlite3.Connection:
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.enable_load_extension(True)
    sqlite_vec.load(conn)
    conn.enable_load_extension(False)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


def init_schema(conn: sqlite3.Connection, dim: int = EMBED_DIM) -> None:
    conn.executescript(
        f"""
        CREATE TABLE IF NOT EXISTS runs (
            run_id TEXT PRIMARY KEY,
            goal TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'running',
            created_at REAL NOT NULL,
            updated_at REAL NOT NULL
        );

        CREATE TABLE IF NOT EXISTS checkpoints (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id TEXT NOT NULL,
            step_index INTEGER NOT NULL,
            step_name TEXT NOT NULL,
            status TEXT NOT NULL,
            summary TEXT,
            payload_json TEXT,
            prompt_tokens INTEGER NOT NULL DEFAULT 0,
            completion_tokens INTEGER NOT NULL DEFAULT 0,
            created_at REAL NOT NULL,
            FOREIGN KEY (run_id) REFERENCES runs(run_id)
        );

        CREATE VIRTUAL TABLE IF NOT EXISTS memory_vectors USING vec0(
            embedding float[{dim}]
        );

        CREATE TABLE IF NOT EXISTS memory_docs (
            doc_id INTEGER PRIMARY KEY,
            run_id TEXT,
            source TEXT,
            content TEXT NOT NULL,
            created_at REAL NOT NULL
        );
        """
    )
    conn.commit()


def record_checkpoint(
    conn: sqlite3.Connection,
    *,
    run_id: str,
    step_index: int,
    step_name: str,
    status: str,
    goal: str | None = None,
    summary: str = "",
    payload: dict | None = None,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
) -> int:
    now = time.time()
    conn.execute(
        """
        INSERT INTO runs (run_id, goal, status, created_at, updated_at)
        VALUES (?, ?, 'running', ?, ?)
        ON CONFLICT(run_id) DO UPDATE SET updated_at = excluded.updated_at
        """,
        (run_id, goal or step_name, now, now),
    )
    cur = conn.execute(
        """
        INSERT INTO checkpoints (
            run_id, step_index, step_name, status, summary, payload_json,
            prompt_tokens, completion_tokens, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            run_id,
            step_index,
            step_name,
            status,
            summary,
            json.dumps(payload or {}),
            prompt_tokens,
            completion_tokens,
            now,
        ),
    )
    conn.commit()
    return int(cur.lastrowid)


def get_last_checkpoint(conn: sqlite3.Connection, run_id: str) -> dict | None:
    row = conn.execute(
        """
        SELECT * FROM checkpoints
        WHERE run_id = ?
        ORDER BY step_index DESC, id DESC
        LIMIT 1
        """,
        (run_id,),
    ).fetchone()
    return dict(row) if row else None


def add_memory(
    conn: sqlite3.Connection,
    *,
    content: str,
    embedding: list[float],
    run_id: str | None = None,
    source: str = "summary",
) -> int:
    now = time.time()
    with conn:
        cur = conn.execute(
            "INSERT INTO memory_docs (run_id, source, content, created_at) VALUES (?, ?, ?, ?)",
            (run_id, source, content, now),
        )
        doc_id = int(cur.lastrowid)
        conn.execute(
            "INSERT INTO memory_vectors (rowid, embedding) VALUES (?, ?)",
            (doc_id, serialize_f32(embedding)),
        )
    return doc_id


def search_memory(
    conn: sqlite3.Connection, query_embedding: list[float], limit: int = 3
) -> list[dict]:
    rows = conn.execute(
        """
        SELECT d.doc_id, d.run_id, d.source, d.content, v.distance
        FROM memory_vectors v
        JOIN memory_docs d ON d.doc_id = v.rowid
        WHERE v.embedding MATCH ? AND k = ?
        ORDER BY v.distance
        """,
        (serialize_f32(query_embedding), limit),
    ).fetchall()
    return [dict(r) for r in rows]


def run_demo(db_path: str) -> None:
    conn = connect(db_path)
    init_schema(conn)
    run_id = "demo-run"
    record_checkpoint(
        conn,
        run_id=run_id,
        step_index=1,
        step_name="initialize_workspace",
        status="done",
        summary="Initialized isolated Colima/Docker workspace with sqlite-vec.",
        payload={"ok": True},
        prompt_tokens=120,
        completion_tokens=48,
    )
    add_memory(
        conn,
        run_id=run_id,
        source="demo",
        content="Workspace uses Colima (vz) + Docker + sqlite-vec for local checkpoints.",
        embedding=[0.1, 0.2, 0.3, 0.4, 0.1, 0.2, 0.3, 0.4],
    )
    last = get_last_checkpoint(conn, run_id)
    hits = search_memory(conn, [0.1, 0.2, 0.3, 0.4, 0.1, 0.2, 0.3, 0.4], limit=1)
    print(json.dumps({"db_path": db_path, "last_checkpoint": last, "top_hit": hits}, indent=2))


def list_all(conn: sqlite3.Connection) -> dict:
    return {
        "runs": [dict(r) for r in conn.execute("SELECT * FROM runs ORDER BY created_at").fetchall()],
        "checkpoints": [
            dict(r)
            for r in conn.execute(
                "SELECT id, run_id, step_index, step_name, status, summary, prompt_tokens, completion_tokens "
                "FROM checkpoints ORDER BY id"
            ).fetchall()
        ],
        "memory_docs": [
            dict(r)
            for r in conn.execute(
                "SELECT doc_id, run_id, source, content FROM memory_docs ORDER BY doc_id"
            ).fetchall()
        ],
    }


def get_latest_checkpoint(conn: sqlite3.Connection, run_id: str | None = None) -> dict | None:
    if run_id:
        return get_last_checkpoint(conn, run_id)
    row = conn.execute("SELECT * FROM checkpoints ORDER BY id DESC LIMIT 1").fetchone()
    return dict(row) if row else None


def main() -> None:
    parser = argparse.ArgumentParser(description="sqlite-vec agent memory helper")
    parser.add_argument("--db", default=DEFAULT_DB_PATH, help="Path to SQLite DB file")
    parser.add_argument("--demo", action="store_true", help="Run a smoke test")
    parser.add_argument("--list", action="store_true", help="List all runs, checkpoints, and memory docs")
    parser.add_argument(
        "--latest",
        nargs="?",
        const="__any__",
        metavar="RUN_ID",
        help="Show the latest checkpoint (optionally filtered by RUN_ID)",
    )
    args = parser.parse_args()
    if args.demo:
        run_demo(args.db)
        return
    conn = connect(args.db)
    init_schema(conn)
    if args.list:
        print(json.dumps(list_all(conn), indent=2))
    elif args.latest is not None:
        run_id = None if args.latest == "__any__" else args.latest
        print(json.dumps(get_latest_checkpoint(conn, run_id), indent=2))
    else:
        print(f"Initialized schema at {args.db}")


if __name__ == "__main__":
    main()
