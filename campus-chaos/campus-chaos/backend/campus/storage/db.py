"""Cơ sở dữ liệu SQLite: một file chứa người dùng, kịch bản, lần chạy, nhật ký, hội thoại của AI và báo cáo."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from threading import RLock
from typing import Any, Iterator

import yaml

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT NOT NULL, name_key TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL, last_seen TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS templates(id TEXT PRIMARY KEY, user_id INTEGER REFERENCES users(id), name TEXT NOT NULL, body TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS runs(
  id TEXT PRIMARY KEY, user_id INTEGER REFERENCES users(id), name TEXT NOT NULL, template_id TEXT, model TEXT, seed INTEGER, chaos_mode TEXT,
  parent_id TEXT, idem_key TEXT UNIQUE, digest TEXT, brief TEXT, plan TEXT, state TEXT, status TEXT NOT NULL, created_at TEXT NOT NULL, finished_at TEXT,
  wall_s REAL, on_plan INTEGER, checks TEXT, headline TEXT, incidents INTEGER, hidden INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS runs_by_user ON runs(user_id, created_at);
CREATE TABLE IF NOT EXISTS events(run_id TEXT NOT NULL REFERENCES runs(id), seq INTEGER NOT NULL, event_type TEXT NOT NULL, sim_s INTEGER NOT NULL, recorded_at TEXT, body TEXT NOT NULL, PRIMARY KEY(run_id, seq)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS events_by_type ON events(run_id, event_type);
CREATE TABLE IF NOT EXISTS turns(id INTEGER PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(id), role TEXT NOT NULL, turn_id TEXT, messages TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS turns_by_run ON turns(run_id, role);
CREATE TABLE IF NOT EXISTS reports(run_id TEXT PRIMARY KEY REFERENCES runs(id), metrics TEXT NOT NULL, insights TEXT);
CREATE VIEW IF NOT EXISTS messages AS
  SELECT run_id, seq, sim_s, json_extract(body, '$.payload.sender') AS sender, json_extract(body, '$.payload.recipient') AS recipient, json_extract(body, '$.payload.kind') AS kind,
         json_extract(body, '$.payload.summary') AS summary, json_extract(body, '$.payload.content') AS content
  FROM events WHERE event_type = 'MESSAGE_SENT';
"""
ENDED = {"RUN_FINISHED": "FINISHED", "RUN_FAILED": "FAILED", "RUN_STOPPED": "STOPPED"}


def dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class Database:
    """Một kết nối dùng chung, có khóa. Mỗi lệnh ghi là một giao dịch riêng trừ khi nằm trong transaction()."""

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path, self.lock = path, RLock()
        self.link = sqlite3.connect(path, check_same_thread=False, isolation_level=None, timeout=15)
        self.link.row_factory = sqlite3.Row
        self.link.execute("PRAGMA journal_mode=WAL")
        self.link.execute("PRAGMA synchronous=NORMAL")
        self.link.execute("PRAGMA foreign_keys=ON")
        self.link.executescript(SCHEMA)

    def run(self, sql: str, *values: Any) -> int:
        with self.lock:
            return self.link.execute(sql, values).rowcount

    def all(self, sql: str, *values: Any) -> list[dict[str, Any]]:
        with self.lock:
            return [dict(r) for r in self.link.execute(sql, values)]

    def one(self, sql: str, *values: Any) -> dict[str, Any] | None:
        rows = self.all(sql, *values)
        return rows[0] if rows else None

    @contextmanager
    def transaction(self) -> Iterator[None]:
        with self.lock:
            self.link.execute("BEGIN IMMEDIATE")
            try:
                yield
            except BaseException:
                self.link.execute("ROLLBACK")
                raise
            self.link.execute("COMMIT")

    def close(self) -> None:
        with self.lock:
            self.link.close()

    # ---- người dùng --------------------------------------------------------------------------
    def user(self, name: str) -> int:
        """Chỉ có tên, không có mật khẩu. Cùng tên (không kể hoa thường) là cùng một người."""
        clean = " ".join(name.split())
        with self.lock:
            self.run("INSERT INTO users(name, name_key, created_at, last_seen) VALUES(?,?,?,?) ON CONFLICT(name_key) DO UPDATE SET last_seen=excluded.last_seen", clean, clean.casefold(), now(), now())
            return self.one("SELECT id FROM users WHERE name_key=?", clean.casefold())["id"]  # type: ignore[index]

    # ---- lần chạy ------------------------------------------------------------------------------
    def add_run(self, run_id: str, name: str, **columns: Any) -> None:
        columns = {"status": "STARTING", "created_at": now()} | columns | {"id": run_id, "name": name}
        self.run(f"INSERT OR IGNORE INTO runs({','.join(columns)}) VALUES({','.join('?' * len(columns))})", *columns.values())

    def set_run(self, run_id: str, **columns: Any) -> None:
        self.run(f"UPDATE runs SET {','.join(f'{k}=?' for k in columns)} WHERE id=?", *columns.values(), run_id)

    def add_event(self, e: dict[str, Any]) -> None:
        self.run("INSERT INTO events VALUES(?,?,?,?,?,?)", e["run_id"], e["seq"], e["event_type"], e["sim_s"], e.get("recorded_at"), dump(e))

    def events(self, run_id: str) -> list[dict[str, Any]]:
        return [json.loads(r["body"]) for r in self.all("SELECT body FROM events WHERE run_id=? ORDER BY seq", run_id)]

    def add_turn(self, run_id: str, role: str, turn_id: str | None, messages: list[Any]) -> None:
        self.run("INSERT INTO turns(run_id, role, turn_id, messages) VALUES(?,?,?,?)", run_id, role, turn_id, dump(messages))

    def save_report(self, run_id: str, d: dict[str, Any], insights: str | None = None) -> None:
        self.run("INSERT OR REPLACE INTO reports(run_id, metrics, insights) VALUES(?,?,?)", run_id, dump(d), insights)
        self.set_run(run_id, on_plan=int(d["result"]["on_plan"]), checks=dump(d["result"]["checks"]), incidents=len(d["incidents"]), headline=(d.get("insight") or {}).get("headline"), wall_s=(d.get("agents") or {}).get("wall_seconds"))

    def metrics(self, run_id: str) -> dict[str, Any] | None:
        row = self.one("SELECT metrics FROM reports WHERE run_id=?", run_id)
        return json.loads(row["metrics"]) if row else None

    # ---- nhập dữ liệu dạng file của bản trước --------------------------------------------------
    def import_folder(self, folder: Path) -> int:
        """Đọc các thư mục run-* kiểu cũ vào cơ sở dữ liệu. Không sửa, không xóa file gốc; lần đã nhập thì bỏ qua."""
        added = 0
        for path in sorted(folder.glob("run-*")) if folder.is_dir() else []:
            meta = path / "config.json"
            if not meta.exists() or self.one("SELECT 1 FROM runs WHERE id=?", path.name):
                continue
            c = json.loads(meta.read_text(encoding="utf-8"))
            text = lambda name: (path / name).read_text(encoding="utf-8") if (path / name).exists() else None  # noqa: E731,B023
            events = []
            for line in (text("events.jsonl") or "").splitlines():
                try:
                    event = json.loads(line)
                except ValueError:
                    break  # dòng cuối ghi dở lúc máy tắt
                if event["seq"] != len(events) + 1:
                    break
                events.append(event)
            brief, metrics = text("brief.yaml"), text("metrics.json")
            with self.transaction():
                self.add_run(path.name, c["name"], template_id=c.get("template"), model=c.get("model"), seed=c.get("seed"), chaos_mode=c.get("chaos_mode"), parent_id=c.get("parent"), idem_key=c.get("key"),
                             digest=c.get("hash"), created_at=c.get("created") or now(), brief=dump(yaml.safe_load(brief)) if brief else None, plan=text("plan.json"), state=text("state.json"),
                             status=ENDED.get(events[-1]["event_type"], "RUNNING") if events else "RUNNING", finished_at=events[-1].get("recorded_at") if events else None)
                for e in events:
                    self.add_event(e)
                for log in sorted((path / "sessions").glob("*.jsonl")):
                    for line in log.read_text(encoding="utf-8").splitlines():
                        turn = json.loads(line)
                        self.add_turn(path.name, log.stem, turn.get("turn_id"), turn["messages"])
                if metrics:
                    self.save_report(path.name, json.loads(metrics), text("insights.json"))
            added += 1
        return added
