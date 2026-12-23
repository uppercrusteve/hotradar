from __future__ import annotations

import json
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
  run_id TEXT PRIMARY KEY,
  date TEXT NOT NULL,
  started_at TEXT NOT NULL,
  finished_at TEXT,
  status TEXT NOT NULL,
  note TEXT
);
CREATE TABLE IF NOT EXISTS raw_snapshots (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id TEXT NOT NULL,
  source TEXT NOT NULL,
  fetched_at TEXT NOT NULL,
  payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS items (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id TEXT NOT NULL,
  date TEXT NOT NULL,
  item_id TEXT NOT NULL,
  source TEXT NOT NULL,
  source_label TEXT NOT NULL,
  rank INTEGER NOT NULL,
  title TEXT NOT NULL,
  topic_key TEXT NOT NULL,
  hot_value INTEGER,
  url TEXT,
  label TEXT,
  fetched_at TEXT NOT NULL,
  UNIQUE(date, source, item_id)
);
CREATE INDEX IF NOT EXISTS idx_items_date ON items(date);
CREATE INDEX IF NOT EXISTS idx_items_topic ON items(topic_key, date);
"""


class Store:
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(path))
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def begin_run(self, run_id: str, date: str, started_at: str) -> None:
        self.conn.execute(
            "INSERT INTO runs(run_id,date,started_at,status) VALUES(?,?,?,'running')",
            (run_id, date, started_at),
        )
        self.conn.commit()

    def finish_run(
        self, run_id: str, status: str, finished_at: str, note: str = ""
    ) -> None:
        self.conn.execute(
            "UPDATE runs SET status=?, finished_at=?, note=? WHERE run_id=?",
            (status, finished_at, note[:800], run_id),
        )
        self.conn.commit()

    def save_raw(
        self, run_id: str, source: str, fetched_at: str, payload: dict
    ) -> None:
        self.conn.execute(
            "INSERT INTO raw_snapshots(run_id,source,fetched_at,payload) VALUES(?,?,?,?)",
            (run_id, source, fetched_at, json.dumps(payload, ensure_ascii=False)),
        )
        self.conn.commit()

    def save_items(self, run_id: str, items: list[dict]) -> None:
        self.conn.executemany(
            """INSERT OR IGNORE INTO items
            (run_id,date,item_id,source,source_label,rank,title,topic_key,hot_value,url,label,fetched_at)
            VALUES(:run_id,:date,:item_id,:source,:source_label,:rank,:title,:topic_key,
                   :hot_value,:url,:label,:fetched_at)""",
            [{**it, "run_id": run_id} for it in items],
        )
        self.conn.commit()

    def _previous_date(self, date: str) -> str | None:
        row = self.conn.execute(
            "SELECT MAX(date) AS d FROM items WHERE date < ?", (date,)
        ).fetchone()
        return row["d"] if row and row["d"] else None

    def previous_snapshot(self, date: str) -> tuple[str | None, dict[str, dict]]:
        prev = self._previous_date(date)
        if not prev:
            return None, {}
        rows = self.conn.execute(
            "SELECT topic_key, rank, hot_value, source FROM items WHERE date=?",
            (prev,),
        ).fetchall()
        agg: dict[str, dict] = {}
        for r in rows:
            cur = agg.setdefault(
                r["topic_key"],
                {"rank": r["rank"], "hot_value": r["hot_value"], "platforms": set()},
            )
            cur["platforms"].add(r["source"])
            cur["rank"] = min(cur["rank"], r["rank"])
            if r["hot_value"] is not None:
                cur["hot_value"] = max(cur["hot_value"] or 0, r["hot_value"])
        return prev, agg

    def topic_history(
        self, topic_key: str, before_date: str, days: int = 7
    ) -> list[int]:
        rows = self.conn.execute(
            """SELECT date, COUNT(*) AS c FROM items
               WHERE topic_key=? AND date < ?
               GROUP BY date ORDER BY date DESC LIMIT ?""",
            (topic_key, before_date, days),
        ).fetchall()
        return [r["c"] for r in reversed(rows)]

    def day_items(self, date: str) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM items WHERE date=? ORDER BY source, rank", (date,)
        ).fetchall()
        return [dict(r) for r in rows]

    def available_dates(self, limit: int = 60) -> list[str]:
        rows = self.conn.execute(
            "SELECT DISTINCT date FROM items ORDER BY date DESC LIMIT ?", (limit,)
        ).fetchall()
        return [r["date"] for r in rows]

    def cleanup(self, keep_days: int, today: str) -> None:
        self.conn.execute(
            "DELETE FROM items WHERE date < date(?, ?)", (today, f"-{keep_days} days")
        )
        self.conn.execute(
            "DELETE FROM raw_snapshots WHERE run_id IN "
            "(SELECT run_id FROM runs WHERE date < date(?, ?))",
            (today, f"-{keep_days} days"),
        )
        self.conn.commit()
