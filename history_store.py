"""Persistent SQLite correction history store for GrammaFlow (stdlib only)."""

from __future__ import annotations

import csv
import json
import sqlite3
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import TYPE_CHECKING, List, Optional

from config import CONFIG_DIR

if TYPE_CHECKING:
    from ai_engine import GrammarResult

HISTORY_DB_PATH = CONFIG_DIR / "history.db"

_CSV_FIELDS = (
    "id",
    "created_at",
    "mode",
    "process_name",
    "provider",
    "model",
    "fallback_from",
    "latency_ms",
    "tokens_used",
    "original",
    "corrected",
    "summary",
    "custom_instruction",
)


@dataclass
class HistoryEntry:
    id: int
    created_at: str
    original: str
    corrected: str
    summary: str = ""
    provider: str = ""
    model: str = ""
    mode: str = "fix"
    process_name: str = ""
    latency_ms: int = 0
    tokens_used: int = 0
    custom_instruction: str = ""
    fallback_from: str = ""


class HistoryStore:
    """Thread-safe SQLite WAL store for GrammaFlow correction history."""

    def __init__(self, db_path: Path = HISTORY_DB_PATH) -> None:
        self.db_path = Path(db_path)
        self._lock = threading.Lock()
        self._conn: Optional[sqlite3.Connection] = None
        self._ensure_schema()

    def _connect(self) -> sqlite3.Connection:
        if self._conn is None:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(str(self.db_path), check_same_thread=False, timeout=5.0)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            self._conn = conn
        return self._conn

    def _ensure_schema(self) -> None:
        with self._lock:
            conn = self._connect()
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    original TEXT NOT NULL,
                    corrected TEXT NOT NULL,
                    summary TEXT NOT NULL DEFAULT '',
                    provider TEXT NOT NULL DEFAULT '',
                    model TEXT NOT NULL DEFAULT '',
                    mode TEXT NOT NULL DEFAULT 'fix',
                    process_name TEXT NOT NULL DEFAULT '',
                    latency_ms INTEGER NOT NULL DEFAULT 0,
                    tokens_used INTEGER NOT NULL DEFAULT 0,
                    custom_instruction TEXT NOT NULL DEFAULT '',
                    fallback_from TEXT NOT NULL DEFAULT ''
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_history_mode ON history(mode)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_history_created ON history(id DESC)")
            conn.commit()

    def _row_to_entry(self, row: sqlite3.Row) -> HistoryEntry:
        return HistoryEntry(
            id=int(row["id"]),
            created_at=str(row["created_at"]),
            original=str(row["original"]),
            corrected=str(row["corrected"]),
            summary=str(row["summary"]),
            provider=str(row["provider"]),
            model=str(row["model"]),
            mode=str(row["mode"]),
            process_name=str(row["process_name"]),
            latency_ms=int(row["latency_ms"]),
            tokens_used=int(row["tokens_used"]),
            custom_instruction=str(row["custom_instruction"]),
            fallback_from=str(row["fallback_from"]),
        )

    def add(
        self,
        result: "GrammarResult",
        process_name: str = "",
        max_entries: int = 500,
    ) -> Optional[HistoryEntry]:
        """Persist a successful correction result and prune old entries."""
        if getattr(result, "error", "") or not getattr(result, "has_issues", False):
            return None
        created_at = time.strftime("%Y-%m-%d %H:%M:%S")
        fallback_from = str(getattr(result, "fallback_from", "") or "")
        custom_instr = str(getattr(result, "custom_instruction", "") or "")
        proc = (process_name or "").strip()
        keep = max(10, int(max_entries or 500))

        with self._lock:
            conn = self._connect()
            cur = conn.execute(
                """
                INSERT INTO history (
                    created_at, original, corrected, summary, provider, model,
                    mode, process_name, latency_ms, tokens_used, custom_instruction, fallback_from
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    created_at,
                    result.original,
                    result.corrected,
                    result.summary or "",
                    result.provider or "",
                    result.model or "",
                    result.mode or "fix",
                    proc,
                    int(result.latency_ms or 0),
                    int(result.tokens_used or 0),
                    custom_instr,
                    fallback_from,
                ),
            )
            entry_id = int(cur.lastrowid or 0)
            conn.execute(
                """
                DELETE FROM history
                WHERE id NOT IN (SELECT id FROM history ORDER BY id DESC LIMIT ?)
                """,
                (keep,),
            )
            conn.commit()

        return HistoryEntry(
            id=entry_id,
            created_at=created_at,
            original=result.original,
            corrected=result.corrected,
            summary=result.summary or "",
            provider=result.provider or "",
            model=result.model or "",
            mode=result.mode or "fix",
            process_name=proc,
            latency_ms=int(result.latency_ms or 0),
            tokens_used=int(result.tokens_used or 0),
            custom_instruction=custom_instr,
            fallback_from=fallback_from,
        )

    def search(self, query: str = "", mode: str = "", limit: int = 200) -> List[HistoryEntry]:
        """Search history entries by text/app and optional mode filter, newest first."""
        clauses: List[str] = []
        params: List[object] = []

        q = (query or "").strip()
        if q:
            escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            like = f"%{escaped}%"
            clauses.append(
                "(original LIKE ? ESCAPE '\\' OR corrected LIKE ? ESCAPE '\\' "
                "OR summary LIKE ? ESCAPE '\\' OR process_name LIKE ? ESCAPE '\\')"
            )
            params.extend([like, like, like, like])

        m = (mode or "").strip().lower()
        if m and m != "all":
            clauses.append("LOWER(mode) = ?")
            params.append(m)

        sql = "SELECT * FROM history"
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(max(1, int(limit or 200)))

        with self._lock:
            rows = self._connect().execute(sql, params).fetchall()
        return [self._row_to_entry(r) for r in rows]

    def count(self) -> int:
        with self._lock:
            row = self._connect().execute("SELECT COUNT(*) FROM history").fetchone()
            return int(row[0]) if row else 0

    def delete(self, entry_id: int) -> bool:
        with self._lock:
            conn = self._connect()
            cur = conn.execute("DELETE FROM history WHERE id = ?", (int(entry_id),))
            conn.commit()
            return cur.rowcount > 0

    def clear(self) -> None:
        with self._lock:
            conn = self._connect()
            conn.execute("DELETE FROM history")
            conn.commit()

    def export_json(self, path: Path, entries: Optional[List[HistoryEntry]] = None) -> int:
        rows = entries if entries is not None else self.search(limit=10000)
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps([asdict(e) for e in rows], indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        return len(rows)

    def export_csv(self, path: Path, entries: Optional[List[HistoryEntry]] = None) -> int:
        rows = entries if entries is not None else self.search(limit=10000)
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("w", encoding="utf-8-sig", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(_CSV_FIELDS))
            writer.writeheader()
            for entry in rows:
                writer.writerow(asdict(entry))
        return len(rows)

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                try:
                    self._conn.close()
                finally:
                    self._conn = None
