"""
SQLite persistence for request tracking and async callback state.
"""
from datetime import datetime
from pathlib import Path
from typing import Any
import aiosqlite
import json
import os

DB_PATH = Path(os.environ.get("DB_PATH", "data/requests.db"))


async def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS requests (
                id TEXT PRIMARY KEY,
                mode TEXT NOT NULL,
                created_at TEXT NOT NULL,
                completed_at TEXT,
                callback_at TEXT,
                callback_url TEXT,
                callback_attempts INTEGER DEFAULT 0,
                callback_status TEXT,
                result TEXT,
                error TEXT
            )
        """)
        await db.execute(
            "CREATE INDEX IF NOT EXISTS idx_requests_mode ON requests(mode)"
        )
        await db.execute(
            "CREATE INDEX IF NOT EXISTS idx_requests_created ON requests(created_at)"
        )
        await db.commit()


async def insert_request(
    request_id: str,
    mode: str,
    callback_url: str | None = None,
) -> None:
    now = datetime.utcnow().isoformat() + "Z"
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """INSERT INTO requests (id, mode, created_at, callback_url, callback_status)
               VALUES (?, ?, ?, ?, ?)""",
            (
                request_id,
                mode,
                now,
                callback_url,
                "pending" if callback_url else None,
            ),
        )
        await db.commit()


async def update_sync_completed(request_id: str, result: dict[str, Any]) -> None:
    now = datetime.utcnow().isoformat() + "Z"
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE requests SET completed_at = ?, result = ? WHERE id = ?",
            (now, json.dumps(result), request_id),
        )
        await db.commit()


async def update_async_work_done(request_id: str, result: dict[str, Any]) -> None:
    now = datetime.utcnow().isoformat() + "Z"
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE requests SET completed_at = ?, result = ? WHERE id = ?",
            (now, json.dumps(result), request_id),
        )
        await db.commit()


async def update_callback_delivered(request_id: str) -> None:
    now = datetime.utcnow().isoformat() + "Z"
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """UPDATE requests SET callback_at = ?, callback_status = 'delivered',
               callback_attempts = callback_attempts + 1 WHERE id = ?""",
            (now, request_id),
        )
        await db.commit()


async def update_callback_attempt(request_id: str, failed: bool = False) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        if failed:
            await db.execute(
                """UPDATE requests SET callback_attempts = callback_attempts + 1,
                   callback_status = 'failed' WHERE id = ?""",
                (request_id,),
            )
        else:
            await db.execute(
                "UPDATE requests SET callback_attempts = callback_attempts + 1 WHERE id = ?",
                (request_id,),
            )
        await db.commit()


def _row_to_record(row: tuple) -> dict[str, Any]:
    return {
        "id": row[0],
        "mode": row[1],
        "created_at": row[2],
        "completed_at": row[3],
        "callback_at": row[4],
        "callback_url": row[5],
        "callback_attempts": row[6] or 0,
        "callback_status": row[7],
        "result": json.loads(row[8]) if row[8] else None,
        "error": row[9],
    }


async def list_requests(mode: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        if mode:
            cursor = await db.execute(
                "SELECT * FROM requests WHERE mode = ? ORDER BY created_at DESC LIMIT ?",
                (mode, limit),
            )
        else:
            cursor = await db.execute(
                "SELECT * FROM requests ORDER BY created_at DESC LIMIT ?",
                (limit,),
            )
        rows = await cursor.fetchall()
    return [_row_to_record(tuple(r)) for r in rows]


async def get_request(request_id: str) -> dict[str, Any] | None:
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "SELECT * FROM requests WHERE id = ?",
            (request_id,),
        )
        row = await cursor.fetchone()
    if not row:
        return None
    return _row_to_record(tuple(row))
