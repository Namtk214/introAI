"""Nhật ký của một lần chạy, lưu trong bảng events. Đây là nguồn chuẩn: màn hình, xem lại và báo cáo đều dựng từ đó.

Ý tưởng (một nơi ghi duy nhất, chống trùng bằng khóa, con trỏ đọc tiếp) học từ ski043/marshal-factory-v2 (MIT).
Mọi lời gọi append diễn ra trên một event loop và không có await ở giữa, nên thứ tự ghi luôn tuần tự.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any, AsyncIterator

from campus.storage.db import ENDED, Database

HIDDEN = {"SCENARIO_PROPOSED", "SCENARIO_SCHEDULED", "SCENARIO_REJECTED", "SCENARIO_SKIPPED"}
TERMINAL = set(ENDED)
META = ("source", "target", "session_id", "target_session_id", "turn_id", "invocation_id", "tool_call_id", "discussion_id", "task_id", "causation_id")


class CorruptJournal(RuntimeError):
    pass


class Journal:
    def __init__(self, db: Database, run_id: str) -> None:
        self.db, self.run_id = db, run_id
        self.events: list[dict[str, Any]] = db.events(run_id)
        if any(e["seq"] != i for i, e in enumerate(self.events, 1)):
            raise CorruptJournal(f"Nhật ký của {run_id} thiếu bước")
        self._keys: dict[str, dict[str, Any]] = {e["key"]: e for e in self.events if e.get("key")}
        self._waiters: set[asyncio.Event] = set()

    @property
    def seq(self) -> int:
        return len(self.events)

    @property
    def closed(self) -> bool:
        return bool(self.events) and self.events[-1]["event_type"] in TERMINAL

    def append(self, type_: str, payload: dict[str, Any], sim_s: int = 0, key: str | None = None, related: list[str] | None = None, **meta: Any) -> dict[str, Any]:
        if key and key in self._keys:
            return self._keys[key]
        if self.closed:
            raise RuntimeError("Lần chạy đã đóng, không ghi thêm")
        unknown = set(meta) - set(META)
        if unknown:
            raise TypeError(f"Trường lạ: {unknown}")
        seq = self.seq + 1
        event = {"run_id": self.run_id, "seq": seq, "event_id": f"evt-{seq}", "event_type": type_, "sim_s": sim_s,
                 "recorded_at": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                 **{k: v for k, v in meta.items() if v is not None}, "payload": payload}
        if related:
            event["related_event_ids"] = related
        if key:
            event["key"] = key
        self.db.add_event(event)
        self.events.append(event)
        if key:
            self._keys[key] = event
        for waiter in self._waiters:
            waiter.set()
        return event

    def public(self, event: dict[str, Any]) -> dict[str, Any]:
        """Bản công khai: giữ seq, giấu kế hoạch của Chaos cho tới khi lần chạy kết thúc."""
        shown = {k: v for k, v in event.items() if k != "key"}
        if event["event_type"] in HIDDEN and not self.closed:
            shown["payload"] = {"hidden": True}
            shown.pop("causation_id", None)
            shown.pop("related_event_ids", None)
        elif event["event_type"] in ("TOOL_CALLED", "TOOL_RESULT") and event.get("source") == "chaos" and not self.closed:
            shown["payload"] = {"tool": event["payload"].get("tool"), "hidden": True}
        return shown

    async def stream(self, after: int, keepalive: float = 15) -> AsyncIterator[dict[str, Any] | None]:
        """Phát từ sau con trỏ, rồi chờ event mới. None là tín hiệu giữ kết nối."""
        waiter = asyncio.Event()
        self._waiters.add(waiter)
        try:
            while True:
                waiter.clear()
                while after < self.seq:
                    event = self.events[after]
                    after += 1
                    yield self.public(event)
                if self.closed:
                    return
                try:
                    await asyncio.wait_for(waiter.wait(), keepalive)
                except TimeoutError:
                    yield None
        finally:
            self._waiters.discard(waiter)
