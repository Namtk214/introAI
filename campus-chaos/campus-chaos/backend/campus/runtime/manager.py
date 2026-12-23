"""Quản lý các lần chạy: tạo, giữ tác vụ nền, đọc lại từ cơ sở dữ liệu."""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import secrets
import time
from datetime import datetime
from statistics import median
from typing import Any, Callable

import httpx

from campus.domain.template import EventTemplate
from campus.reporting.report import ripples
from campus.runtime.client import ChatClient, ModelConfig
from campus.runtime.run import CLOSED, Run, SessionMeter
from campus.simulation.insights import analyze, refresh
from campus.storage.db import Database
from campus.storage.journal import CorruptJournal, Journal

RUN_ID = re.compile(r"^run-[0-9]{8}-[0-9]{6}-[0-9a-f]{4}$")
MAX_ACTIVE = int(os.environ.get("CAMPUS_MAX_ACTIVE", 2))
DAILY_RUNS = int(os.environ.get("CAMPUS_DAILY_RUNS", 0))  # 0 là không giới hạn
USUAL_MINUTES = (10, 25)  # dùng khi chưa đủ ba lần chạy thật để ước tính


class Conflict(RuntimeError):
    pass


class RunManager:
    def __init__(self, db: Database, config: ModelConfig, client_factory: Callable[[Run, Any], Any] | None = None, pace_s: float = 0.12) -> None:
        self.db, self.config, self.pace_s = db, config, pace_s
        self.http = httpx.AsyncClient(timeout=None)
        self.client_factory = client_factory or self._client
        self.live: dict[str, Run] = {}
        self.tasks: dict[str, asyncio.Task[None]] = {}
        self.past: dict[str, Journal] = {}
        self._recover()

    def _client(self, run: Run, session: Any) -> ChatClient:
        limits = run.t.agents
        return ChatClient(self.http, self.config, SessionMeter(run, session), limits.timeout_s, limits.max_retries)

    def _recover(self) -> None:
        """Lần chạy còn dang dở lúc máy chủ tắt thì đóng lại, dữ liệu tới lúc đó vẫn xem được."""
        for row in self.db.all("SELECT id FROM runs WHERE status NOT IN ('FINISHED','FAILED','STOPPED')"):
            try:
                journal = Journal(self.db, row["id"])
                if not journal.closed:
                    journal.append("RUN_FAILED", {"status": "FAILED", "reason": "Máy chủ đã khởi động lại nên lần chạy này bị ngắt. Dữ liệu tới lúc đó vẫn xem lại được."}, journal.events[-1]["sim_s"] if journal.events else 0)
            except CorruptJournal:
                pass
            self.db.set_run(row["id"], status="FAILED")

    @property
    def active(self) -> list[str]:
        return [k for k, r in self.live.items() if r.status not in CLOSED]

    def create(self, template: EventTemplate, key: str | None = None, parent: str | None = None, user_id: int | None = None) -> tuple[str, bool]:
        body = template.model_dump_json()
        digest = hashlib.sha256(body.encode()).hexdigest()
        if key and (known := self.db.one("SELECT id, digest FROM runs WHERE idem_key=?", key)):
            if known["digest"] != digest:
                raise Conflict("Khóa này đã dùng cho một kế hoạch khác")
            return known["id"], False
        if len(self.active) >= MAX_ACTIVE:
            free = min((p["minutes_left"] for x in self.active if (p := self.progress(x))), default=None)
            raise Conflict(f"Đang có {MAX_ACTIVE} lần chạy cùng lúc, đã đủ số chỗ." + (f" Khoảng {free} phút nữa sẽ có chỗ trống." if free else " Chờ một lần chạy xong rồi thử lại."))
        if DAILY_RUNS and self.db.one("SELECT count(*) AS n FROM runs WHERE created_at >= ?", f"{datetime.now():%Y-%m-%d}")["n"] >= DAILY_RUNS:  # type: ignore[index]
            raise Conflict(f"Hôm nay đã chạy đủ {DAILY_RUNS} lần, giới hạn của bản demo. Bạn vẫn xem được các báo cáo cũ và dùng Phân tích rủi ro")
        run_id = f"run-{datetime.now():%Y%m%d-%H%M%S}-{secrets.token_hex(2)}"
        self.db.add_run(run_id, template.name, template_id=template.id, model=self.config.model, seed=template.seed, chaos_mode=template.chaos.mode, parent_id=parent, idem_key=key, digest=digest, brief=body, user_id=user_id)
        run = Run(run_id, self.db, template, self.config.model, self.client_factory, self.pace_s, parent)
        self.live[run_id] = run
        task = asyncio.create_task(run.execute(), name=run_id)
        task.add_done_callback(lambda t: t.cancelled() or t.exception())
        self.tasks[run_id] = task
        return run_id, True

    def row(self, run_id: str) -> dict[str, Any]:
        found = self.db.one("SELECT r.*, u.name AS user FROM runs r LEFT JOIN users u ON u.id = r.user_id WHERE r.id=?", run_id) if RUN_ID.fullmatch(run_id) else None
        if found is None:
            raise KeyError(run_id)
        return found

    def journal(self, run_id: str) -> Journal:
        if run_id in self.live:
            return self.live[run_id].journal
        if run_id not in self.past:
            self.row(run_id)
            journal = Journal(self.db, run_id)
            if len(self.past) >= 8:
                self.past.pop(next(iter(self.past)))
            self.past[run_id] = journal
        return self.past[run_id]

    def template(self, run_id: str) -> EventTemplate:
        return EventTemplate.model_validate_json(self.row(run_id)["brief"])

    def metrics(self, run_id: str) -> dict[str, Any] | None:
        self.row(run_id)
        return self.db.metrics(run_id)

    def insights(self, run_id: str) -> dict[str, Any]:
        """Số liệu kèm phân tích sâu; lần chạy cũ chưa có thì tính một lần rồi lưu lại."""
        data = self.metrics(run_id)
        if data is None:
            raise KeyError(run_id)
        if "deep" not in data:
            saved = self.db.one("SELECT insights FROM reports WHERE run_id=?", run_id)["insights"]  # type: ignore[index]
            if saved is None:
                saved = json.dumps(analyze(self.template(run_id)), ensure_ascii=False)
                self.db.run("UPDATE reports SET insights=? WHERE run_id=?", saved, run_id)
            data["deep"] = json.loads(saved)
        data["deep"] = refresh(self.template(run_id), data["deep"])
        data["ripples"] = ripples(data)
        return data

    # ---- thời gian -----------------------------------------------------------------------------
    def walls(self) -> list[float]:
        return sorted(r["wall_s"] for r in self.db.all("SELECT wall_s FROM runs WHERE status='FINISHED' AND wall_s IS NOT NULL ORDER BY created_at DESC LIMIT 20"))

    def estimate(self) -> dict[str, Any]:
        """Báo trước khi bấm chạy: mất bao lâu, còn chỗ không."""
        w = [x / 60 for x in self.walls()]
        low, high = (max(1, int(w[len(w) // 10])), max(2, int(w[-1 - len(w) // 10]) + 1)) if len(w) >= 3 else USUAL_MINUTES
        waits = [p["minutes_left"] for x in self.active if (p := self.progress(x))]
        return {"low": low, "high": high, "samples": len(w), "active": len(self.active), "slots": MAX_ACTIVE, "free_in": min(waits) if len(self.active) >= MAX_ACTIVE and waits else 0}

    def progress(self, run_id: str) -> dict[str, int] | None:
        """Phần trăm và số phút còn lại ước tính, dựa trên thời gian các lần chạy đã xong."""
        run = self.live.get(run_id)
        if run is None or run.status in CLOSED:
            return None
        typical = median(self.walls() or [17 * 60])
        spent = time.time() - run.started_at
        share = run.share_done(spent / typical)
        return {"percent": round(share * 100), "minutes_left": max(1, round((1 - share) * (spent + (1 - share) * typical) / 60))}

    def listing(self) -> list[dict[str, Any]]:
        rows = self.db.all("""SELECT r.id AS run_id, r.name, r.template_id AS template, r.model, r.seed, r.chaos_mode, r.parent_id AS parent, r.created_at AS created, r.status, r.on_plan, r.checks, r.incidents, r.headline, u.name AS user
                              FROM runs r LEFT JOIN users u ON u.id = r.user_id WHERE r.hidden = 0 ORDER BY r.id DESC LIMIT 200""")
        for r in rows:
            if r["checks"] is None:
                for k in ("on_plan", "checks", "incidents", "headline"):
                    del r[k]
            else:
                r |= {"checks": json.loads(r["checks"]), "on_plan": bool(r["on_plan"])}
            if r["run_id"] in self.live:
                r |= {"status": self.live[r["run_id"]].status, "progress": self.progress(r["run_id"])}
        return rows

    async def close(self) -> None:
        for task in self.tasks.values():
            task.cancel()
        await asyncio.gather(*self.tasks.values(), return_exceptions=True)
        await self.http.aclose()
