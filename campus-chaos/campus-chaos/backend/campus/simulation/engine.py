"""Mô phỏng sự kiện rời rạc. Thuần Python: không I/O, không đồng hồ thật, không gọi model.

Engine chỉ biết khái niệm chung (quầy, phiên, đồ phát, khu tự do). Tên hoạt động và tên ban của một
sự kiện cụ thể không được xuất hiện ở đây.
"""
from __future__ import annotations

import hashlib
import heapq
import math
from collections import deque
from dataclasses import dataclass, field
from statistics import NormalDist, mean
from typing import Any

from campus.domain.template import DAY, Activity, Effect, EventTemplate, tod

COMPLETE, AVAILABILITY, ARRIVAL, START, CHECK, TICK = range(6)
MAX_DELAY_S = 45 * 60
OVERTIME_S = 60 * 60
RECHECK_S = 180
SHORT_SETUP_S = 10 * 60  # Giả định: phiên thiếu người chuẩn bị chậm thêm tối đa 10 phút, theo tỷ lệ người thiếu.
_NORMAL = NormalDist()

# Loại sự cố -> các quyền cần được báo.
NOTIFY: dict[str, tuple[str, ...]] = {
    "staff_absent": ("staffing", "operations"),
    "staff_shortage": ("staffing", "operations"),
    "equipment_down": ("technical", "program"),
    "queue_overload": ("operations", "staffing", "experience"),
    "session_delayed": ("program", "leadership"),
    "speaker_absent": ("program", "promotion", "leadership"),
    "venue_limited": ("operations", "program"),
    "room_overflow": ("experience", "operations"),
    "stock_short": ("operations", "finance"),
    "budget_shortfall": ("finance", "leadership", "promotion"),
    "cost_increase": ("finance", "leadership"),
    "arrival_surge": ("operations", "staffing"),
    "arrival_delay": ("program", "operations"),
}
# Phiên chưa bắt đầu được thì ban giữ quyền gỡ trở ngại đó chủ trì.
BLOCKER_LEAD = {"staff": "staffing", "equipment": "technical", "venue": "operations", "speaker": "program", "act": "program"}
EFFECT_INCIDENT = {
    "mark_staff_absent": "staff_absent", "disable_equipment": "equipment_down", "reduce_capacity": "venue_limited",
    "close_venue": "venue_limited", "speaker_absent": "speaker_absent", "delay_activity": "session_delayed",
    "increase_cost": "cost_increase", "decrease_budget": "budget_shortfall", "arrival_surge": "arrival_surge",
    "delay_arrivals": "arrival_delay", "reduce_stock": "stock_short",
}


@dataclass
class Emitted:
    type: str
    payload: dict[str, Any]
    ref: str | None = None
    causes: tuple[str, ...] = ()


@dataclass
class Assignment:
    staff: str
    activity: str
    start: int
    end: int
    cause: str | None = None


@dataclass
class Desk:
    id: str
    staff: str | None
    open: bool = False
    serving: int | None = None


@dataclass
class Act:
    spec: Activity
    start: int
    end: int
    venue: str
    status: str = "scheduled"
    planned_start: int = 0
    actual_start: int | None = None
    actual_end: int | None = None
    paused_at: int | None = None
    paused_s: int = 0
    token: int = 0
    demand: int = 0
    attended: int = 0
    unmet: int = 0
    present: set[int] = field(default_factory=set)
    visited: set[int] = field(default_factory=set)
    desks: list[Desk] = field(default_factory=list)
    queue: deque[int] = field(default_factory=deque)
    waits: list[int] = field(default_factory=list)
    served: int = 0
    abandoned: int = 0
    wasted_s: int = 0
    max_queue: int = 0
    stock: int | None = None
    calm_since: int | None = None
    short_s: int = 0
    short_since: int | None = None
    short_people: int = 0
    replaced_speaker: bool = False
    staff_flagged: bool = False  # đã báo thiếu người qua sự cố bắt đầu trễ


@dataclass
class Bot:
    interest: float
    registered: bool = False
    arrive: int | None = None
    joined: int | None = None
    place: str | None = None
    status: str = "out"  # out, queue, inside, left


@dataclass
class IncidentState:
    id: str
    type: str
    target: str
    title: str
    origin: str
    causes: tuple[str, ...]
    opened: int
    severity: str = "medium"
    first_response: int | None = None
    mitigated: int | None = None
    resolved: int | None = None
    status: str = "open"
    scenario: str | None = None
    detail: str = ""


class Engine:
    def __init__(self, template: EventTemplate, seed: int | None = None, ticks: bool = True) -> None:
        self.t = template
        self.seed = template.seed if seed is None else seed
        self.now = 0
        self.world_version = 0
        self.heap: list[tuple[int, int, int, str, Any]] = []
        self._order = 0
        self.out: list[Emitted] = []
        self.staff_names = {s.id: s.name for s in template.staff}
        self.skills = {s.id: set(s.skills) for s in template.staff}
        self.absent: dict[str, set[str]] = {s.id: set() for s in template.staff}
        self.gear = {e.id: e for e in template.equipment}
        self.spares = {e.id: e.spares for e in template.equipment}
        self.down: dict[str, set[str]] = {e.id: set() for e in template.equipment}
        self.venues = {v.id: v for v in template.venues}
        self.venue_caps: dict[str, dict[str, int]] = {v.id: {} for v in template.venues}
        self.speaker_out: dict[str, set[str]] = {a.id: set() for a in template.activities}
        self.causes_of: dict[str, str] = {}
        self.assignments: list[Assignment] = []
        self.acts: dict[str, Act] = {}
        self.incidents: dict[str, IncidentState] = {}
        self.open_keys: dict[tuple[str, str], str] = {}
        self.cap = template.budget.cap_vnd
        self.funding = template.budget.cap_vnd
        self.items = {i.id: i.planned_vnd for i in template.budget.items}
        self.names = {i.id: i.name for i in template.budget.items}
        self.committed = sum(self.items.values())
        self.spent, self.paid = 0, False
        self.campaign_boost = 1.0
        self.show_boost = 0.0
        self.arrival_shift: list[tuple[int, int, str]] = []
        self.gate = next((a.id for a in template.activities if a.is_gate), None)
        self.finished = False
        d0 = template.d0
        self.close_s = template.sim(0, template.close)
        for a in template.activities:
            start, end = template.sim(0, a.start), template.sim(0, a.end)
            act = Act(a, start, end, a.venue, planned_start=start, stock=a.stock)
            if a.is_station:
                act.desks = [Desk(f"{a.id}-desk-{i + 1}", s) for i, s in enumerate(a.staff)]
            self.acts[a.id] = act
            self.assignments += [Assignment(s, a.id, start, end) for s in a.staff]
            self._push(start, START, "activity_start", (a.id, 0))
        self.bots = [Bot(self._rand(i, "interest")) for i in range(template.audience.potential)]
        self._push(max(0, (template.prep_days - 7)) * DAY + 3600, CHECK, "register", 0)
        self._push(max(0, (template.prep_days - 3)) * DAY + 3600, CHECK, "register", 1)
        self._push((template.prep_days - 1) * DAY + 2 * 3600, CHECK, "confirm", None)
        self._push(d0 - 2 * 3600, CHECK, "pay", None)
        if ticks:
            for s in range(d0 - 1800, self.close_s + OVERTIME_S, 300):
                self._push(s, TICK, "tick", None)
        self._push(self.close_s, CHECK, "close", None)
        for incident in template.incidents:
            self.schedule_incident(incident.id, incident.title, "scripted", template.sim(incident.day, incident.time),
                                   incident.effects, incident.only_if_running)

    # ---- tiện ích -------------------------------------------------------------
    def _rand(self, *key: object) -> float:
        digest = hashlib.sha256(f"{self.seed}|{'|'.join(map(str, key))}".encode()).digest()
        return int.from_bytes(digest[:7], "big") / (1 << 56)

    def _push(self, at: int, priority: int, kind: str, data: Any) -> None:
        self._order += 1
        heapq.heappush(self.heap, (max(at, self.now), priority, self._order, kind, data))

    def _emit(self, type_: str, payload: dict[str, Any], ref: str | None = None, causes: tuple[str, ...] = ()) -> None:
        self.world_version += 1
        self.out.append(Emitted(type_, payload, ref, tuple(c for c in causes if c)))

    @property
    def available(self) -> int:
        return min(self.cap, self.funding) - self.spent - self.committed

    def venue_capacity(self, venue: str) -> int:
        return min([self.venues[venue].capacity, *self.venue_caps[venue].values()])

    def staff_at(self, activity: str, at: int | None = None) -> list[str]:
        at = self.now if at is None else at
        return sorted({x.staff for x in self.assignments
                       if x.activity == activity and x.start <= at < x.end and not self.absent[x.staff]
                       and not self._held_elsewhere(x, at)})

    def _held_elsewhere(self, mine: Assignment, at: int) -> bool:
        """Ca trước kéo dài thì người đó chưa thể sang ca sau."""
        return any(x.staff == mine.staff and x.activity != mine.activity and x.start < mine.start and at < x.end
                   and self.acts[x.activity].status in ("running", "paused") for x in self.assignments)

    def _extend_shifts(self, act: Act, seconds: int) -> None:
        for x in self.assignments:
            if x.activity == act.spec.id and x.end >= act.end:
                x.end += seconds

    def busy(self, staff: str, start: int, end: int, ignore: str | None = None) -> str | None:
        """Hoạt động đang giữ người này trong khoảng [start, end), nếu có."""
        for x in self.assignments:
            if x.staff == staff and x.activity != ignore and x.start < end and start < x.end \
                    and self.acts[x.activity].status not in ("done", "cancelled"):
                return x.activity
        return None

    def free_staff(self, start: int, end: int, skill: str | None = None) -> list[str]:
        return [s for s in self.skills if not self.absent[s] and (not skill or skill in self.skills[s])
                and not self.busy(s, start, end)]

    def inside(self) -> int:
        return sum(b.status == "inside" for b in self.bots)

    # ---- vòng lặp ---------------------------------------------------------------
    def next_time(self) -> int | None:
        return self.heap[0][0] if self.heap else None

    def step(self) -> list[Emitted]:
        """Xử lý mọi việc cùng một mốc thời gian rồi trả về các thay đổi."""
        self.out = []
        if not self.heap or self.finished:
            self.finished = True
            return self.out
        self.now = self.heap[0][0]
        while self.heap and self.heap[0][0] == self.now:
            starting: list[str] = []
            priority = self.heap[0][1]
            while self.heap and self.heap[0][:2] == (self.now, priority):
                _, _, _, kind, data = heapq.heappop(self.heap)
                if kind == "activity_start":
                    act_id, token = data
                    if self.acts[act_id].token == token:
                        starting.append(act_id)
                else:
                    getattr(self, f"_on_{kind}")(data)
            for act_id in starting:
                self._try_start(act_id)
            self._recheck()
            self._dispatch_all()
            if starting:
                self._fill_rooms(starting)
        self._detect()
        return self.out

    def run_to_end(self) -> list[Emitted]:
        events: list[Emitted] = []
        while not self.finished:
            events += self.step()
        return events

    # ---- chuẩn bị ---------------------------------------------------------------
    def _on_register(self, wave: int) -> None:
        a = self.t.audience
        base = a.expected_registrations / a.potential * self.campaign_boost
        share = 0.6 if wave == 0 else 1.0
        for i, b in enumerate(self.bots):
            p = min(1.0, base * (0.5 + b.interest)) * share
            if not b.registered and self._rand(i, "register", 0) < p:
                b.registered = True
        self._emit("REGISTRATION_UPDATED", {"registered": sum(b.registered for b in self.bots), "wave": wave + 1})

    def _on_confirm(self, _: None) -> None:
        a = self.t.audience
        peak, spread = self.t.sim(0, a.arrival_peak), a.arrival_spread_min * 60
        opening = self.t.d0
        rate = max(a.show_rate, min(0.98, a.show_rate + self.show_boost))
        coming = 0
        for i, b in enumerate(self.bots):
            if not b.registered or self._rand(i, "show", 0) >= rate:
                continue
            u = min(max(self._rand(i, "arrive", 0), 1e-6), 1 - 1e-6)
            b.arrive = int(min(max(peak + _NORMAL.inv_cdf(u) * spread, opening - 900), self.close_s - 1800))
            coming += 1
            self._push(b.arrive, ARRIVAL, "arrive", i)
        # Không công bố số người sẽ đến: ban tổ chức chỉ biết số đăng ký.
        self._expected_arrivals = coming
        self._emit("REGISTRATION_UPDATED", {"registered": sum(b.registered for b in self.bots), "confirmed_sent": True})

    def _on_pay(self, _: None) -> None:
        self.spent += self.committed
        self.committed, self.paid = 0, True
        self._emit("BUDGET_UPDATED", self.budget_view())

    # ---- khách ------------------------------------------------------------------
    def _on_arrive(self, i: int) -> None:
        b = self.bots[i]
        if b.arrive is None or b.status != "out" or b.arrive > self.now:
            return
        b.arrive = self.now
        if self.gate and self.acts[self.gate].status not in ("done", "cancelled"):
            self._join_queue(i, self.gate)
        else:
            b.status = "inside"
            self._wander(i)

    def _join_queue(self, i: int, act_id: str) -> None:
        b, act = self.bots[i], self.acts[act_id]
        act.demand += 1
        b.joined, b.place, b.status = self.now, act_id, "queue"
        act.queue.append(i)
        act.max_queue = max(act.max_queue, len(act.queue))
        patience = self.t.audience.patience_min * 60 * (0.6 + 0.8 * self._rand(i, "patience", act_id))
        self._push(self.now + int(patience), CHECK, "patience", (i, act_id, self.now))

    def _on_patience(self, data: tuple[int, str, int]) -> None:
        i, act_id, joined = data
        b, act = self.bots[i], self.acts[act_id]
        if b.status != "queue" or b.place != act_id or b.joined != joined or i not in act.queue:
            return
        act.queue.remove(i)
        act.abandoned += 1
        act.wasted_s += self.now - joined
        b.place = None
        b.status = "left" if act.spec.is_gate else "inside"

    def _on_join_station(self, data: tuple[int, str]) -> None:
        i, act_id = data
        b, act = self.bots[i], self.acts[act_id]
        if b.status == "inside" and b.place is None and act.status == "running" and i not in act.visited:
            self._visit(i, act)

    def _wander(self, i: int) -> None:
        """Khách rảnh thử vào một phiên đang diễn ra."""
        for act in sorted(self.acts.values(), key=lambda a: -a.spec.appeal):
            if act.spec.kind == "session" and act.status in ("running", "paused") and self._enter(i, act):
                return
        for act in self.acts.values():
            if act.status == "running" and not act.spec.is_gate and act.spec.kind in ("supply", "open_area") \
                    and i not in act.visited and self._wants(i, act):
                self._visit(i, act)
                return

    def _visit(self, i: int, act: Act) -> None:
        act.visited.add(i)
        if act.spec.is_station:
            self._join_queue(i, act.spec.id)
            return
        act.demand += 1
        room = self.venue_capacity(act.venue) * max(1, (act.end - (act.actual_start or act.start)) // 900)
        if len(self.staff_at(act.spec.id)) < act.spec.staff_needed:
            room //= 2
        if act.attended < room:
            act.attended += 1
        else:
            act.unmet += 1

    def _on_drift(self, guests: list[int]) -> None:
        for i in guests:
            if self.bots[i].status == "inside" and self.bots[i].place is None:
                self._wander(i)

    def _wants(self, i: int, act: Act) -> bool:
        p = min(1.0, act.spec.appeal * (0.8 + 0.4 * self.bots[i].interest) * (0.85 if act.replaced_speaker else 1))
        return self._rand(i, "want", act.spec.id) < p

    def _enter(self, i: int, act: Act) -> bool:
        if not self._wants(i, act):
            return False
        act.demand += 1
        if len(act.present) + len(self.staff_at(act.spec.id)) >= self.venue_capacity(act.venue):
            act.unmet += 1
            return False
        act.present.add(i)
        act.attended += 1
        self.bots[i].place = act.spec.id
        return True

    def _fill_rooms(self, started: list[str]) -> None:
        opened = [self.acts[a] for a in started if self.acts[a].status == "running"]
        sessions = [a for a in opened if a.spec.kind == "session"]
        free = [i for i, b in enumerate(self.bots) if b.status == "inside" and b.place is None]
        if sessions:
            self._seat(sessions, free)
        for act in opened:
            if act.spec.kind == "session" or act.spec.is_gate:
                continue
            wanting = [i for i in free if self.bots[i].place is None and self._wants(i, act)]
            window = min(600, max(60, (act.end - self.now) // 3)) if act.spec.is_station else 60
            for i in wanting:
                self._push(self.now + int(window * self._rand(i, "join", act.spec.id)), ARRIVAL, "join_station", (i, act.spec.id))

    def _seat(self, sessions: list[Act], free: list[int]) -> None:
        for i in free:
            for act in sorted(sessions, key=lambda a: -a.spec.appeal * self._rand(i, "prefer", a.spec.id)):
                if self._enter(i, act):
                    break

    # ---- quầy phục vụ ---------------------------------------------------------------
    def _dispatch_all(self) -> None:
        for act in self.acts.values():
            if act.spec.is_station and act.status == "running":
                self._dispatch(act)

    def _desk_works(self, desk: Desk, act: Act) -> bool:
        return desk.open and desk.staff is not None and desk.staff in self.staff_at(act.spec.id)

    def _dispatch(self, act: Act) -> None:
        if any(self.down[e] for e in act.spec.equipment) or 0 in (self.venue_capacity(act.venue),):
            return
        for desk in act.desks:
            if desk.serving is not None or not act.queue or not self._desk_works(desk, act):
                continue
            if act.stock is not None and act.stock <= 0:
                return
            i = act.queue.popleft()
            wait = self.now - (self.bots[i].joined or self.now)
            act.waits.append(wait)
            desk.serving = i
            if act.stock is not None:
                act.stock -= 1
            jitter = act.spec.service_jitter * (2 * self._rand(i, "service", act.spec.id) - 1)
            self._push(self.now + max(1, round(act.spec.service_seconds * (1 + jitter))), COMPLETE, "served", (act.spec.id, desk.id, i))

    def _on_served(self, data: tuple[str, str, int]) -> None:
        act_id, desk_id, i = data
        act = self.acts[act_id]
        desk = next(d for d in act.desks if d.id == desk_id)
        desk.serving = None
        act.served += 1
        act.attended += 1
        b = self.bots[i]
        b.status, b.place = "inside", None
        self._wander(i)

    # ---- hoạt động --------------------------------------------------------------------
    def blockers(self, act: Act) -> list[tuple[str, str | None]]:
        spec, found = act.spec, []
        for parent in spec.depends_on:
            if self.acts[parent].status not in ("done", "cancelled"):
                found.append((f"Chờ {self.acts[parent].spec.name} kết thúc", f"act:{parent}"))
        if self.venue_capacity(act.venue) == 0:
            found.append((f"{self.venues[act.venue].name} không dùng được", f"venue:{act.venue}"))
        if spec.kind == "session":
            for other in self.acts.values():
                if other is not act and other.spec.kind == "session" and other.venue == act.venue and other.status in ("running", "paused"):
                    found.append((f"{self.venues[act.venue].name} còn {other.spec.name}", f"act:{other.spec.id}"))
        if self.speaker_out[spec.id]:
            found.append(("Người dẫn chính chưa có mặt", f"speaker:{spec.id}"))
        for e in spec.equipment:
            if self.down[e]:
                found.append((f"{self.gear[e].name} đang hỏng", f"equipment:{e}"))
        if not spec.is_station and spec.staff_needed and len(self.staff_at(spec.id, max(self.now, act.start))) < math.ceil(spec.staff_needed / 2):
            found.append(("Không đủ người vận hành", f"staff:{spec.id}"))
        elif spec.kind == "session" and act.actual_start is None:
            missing = spec.staff_needed - len(self.staff_at(spec.id, max(self.now, act.start)))
            ready = act.start + SHORT_SETUP_S * max(0, missing) // max(1, spec.staff_needed)
            if self.now < ready:
                self._push(ready, CHECK, "noop", None)
                found.append((f"Thiếu {missing} người nên chuẩn bị chậm", f"staff:{spec.id}"))
        return found

    def _cause(self, key: str | None) -> str | None:
        """Lần ngược một trở ngại về sự cố hoặc hành động gây ra nó."""
        if key is None:
            return None
        if key.startswith("act:"):
            target = key[4:]
            return self.open_keys.get(("session_delayed", target)) or self.causes_of.get(key)
        return self.causes_of.get(key)

    def _try_start(self, act_id: str) -> None:
        act = self.acts[act_id]
        if act.status not in ("scheduled", "blocked"):
            return
        if act.spec.is_station:
            for desk in act.desks:
                desk.open = desk.open or desk.staff is not None
        why = self.blockers(act)
        if why:
            if act.status == "scheduled":
                act.status = "blocked"
                self._push(act.start + MAX_DELAY_S, CHECK, "give_up", (act_id, act.token))
                self._emit("ACTIVITY_BLOCKED", {"activity": act_id, "reasons": [w for w, _ in why]})
                causes = tuple(c for c in (self._cause(k) for _, k in why) if c)
                self.open_incident("session_delayed", act_id, f"{act.spec.name} chưa thể bắt đầu", "state", causes,
                                   detail="; ".join(w for w, _ in why), lead=BLOCKER_LEAD.get((why[0][1] or "").split(":")[0]))
                act.staff_flagged = any((k or "").startswith("staff:") for _, k in why)
            return
        act.status, act.actual_start = "running", self.now
        delay = self.now - act.start
        length = act.end - act.start
        if act.spec.kind == "session" and delay > 0:
            self._extend_shifts(act, delay)
            act.end = self.now + length
        self._push(act.end, COMPLETE, "activity_end", (act_id, act.token))
        self._emit("ACTIVITY_STARTED", {"activity": act_id, "delay_s": max(0, self.now - act.planned_start)})
        if delay > 0:
            self.causes_of.setdefault(f"act:{act_id}", self.open_keys.get(("session_delayed", act_id), ""))

    def _on_give_up(self, data: tuple[str, int]) -> None:
        act_id, token = data
        act = self.acts[act_id]
        if act.token == token and act.status == "blocked":
            self.cancel(act_id, "Chờ quá 45 phút mà không thể bắt đầu")

    def cancel(self, act_id: str, reason: str, cause: str | None = None) -> None:
        act = self.acts[act_id]
        if act.status in ("done", "cancelled"):
            return
        act.token += 1
        act.status, act.actual_end = "cancelled", self.now
        if not act.demand:
            act.demand = round(self.inside() * act.spec.appeal)
        act.unmet = max(act.unmet, act.demand - act.attended)
        self._release(act)
        self._emit("ACTIVITY_CANCELLED", {"activity": act_id, "reason": reason}, causes=(cause or self.open_keys.get(("session_delayed", act_id), ""),))

    def _release(self, act: Act) -> None:
        for i in act.present:
            self.bots[i].place = None
        act.present.clear()
        for i in act.queue:
            act.wasted_s += self.now - (self.bots[i].joined or self.now)
            self.bots[i].place = None
            self.bots[i].status = "left" if act.spec.is_gate else "inside"
        act.unmet += len(act.queue)
        act.queue.clear()

    def _on_activity_end(self, data: tuple[str, int]) -> None:
        act_id, token = data
        act = self.acts[act_id]
        if act.token != token or act.status not in ("running", "paused"):
            return
        if act.status == "paused":
            return  # khi chạy tiếp sẽ hẹn lại giờ kết thúc
        act.status, act.actual_end = "done", self.now
        guests = list(act.present)
        self._release(act)
        self._emit("ACTIVITY_ENDED", {"activity": act_id, "attended": act.attended, "unmet": act.unmet})
        for i in guests:
            if self._rand(i, "leave", act_id) < 0.03:
                self.bots[i].status = "left"
        if guests:
            self._push(self.now + 180, CHECK, "drift", guests)

    def _recheck(self) -> None:
        for act_id, act in self.acts.items():
            if act.status == "blocked":
                self._try_start(act_id)
                if act.status == "running":
                    self._fill_rooms([act_id])
            elif act.status in ("running", "paused") and act.spec.kind == "session":
                broken = [e for e in act.spec.equipment if self.down[e]]
                closed = self.venue_capacity(act.venue) == 0
                if act.status == "running" and (broken or closed):
                    act.status, act.paused_at = "paused", self.now
                    act.token += 1
                    key = f"equipment:{broken[0]}" if broken else f"venue:{act.venue}"
                    self._emit("ACTIVITY_PAUSED", {"activity": act_id}, causes=(self._cause(key) or "",))
                elif act.status == "paused" and not broken and not closed:
                    pause = self.now - (act.paused_at or self.now)
                    act.paused_s += pause
                    self._extend_shifts(act, pause)
                    act.end += pause
                    act.status, act.paused_at = "running", None
                    self._push(act.end, COMPLETE, "activity_end", (act_id, act.token))
                    self._emit("ACTIVITY_RESUMED", {"activity": act_id, "paused_s": pause})

    def _on_close(self, _: None) -> None:
        for act_id, act in self.acts.items():
            if act.status in ("scheduled", "blocked"):
                self.cancel(act_id, "Đã đến giờ đóng cửa")
        if any(a.status in ("running", "paused") for a in self.acts.values()):
            self._push(self.now + OVERTIME_S, CHECK, "force_close", None)
        self._push(self.now, TICK, "wrap", None)

    def _on_force_close(self, _: None) -> None:
        for act_id, act in self.acts.items():
            if act.status in ("running", "paused"):
                self.cancel(act_id, "Địa điểm phải đóng cửa")

    def _on_wrap(self, _: None) -> None:
        if any(a.status in ("running", "paused") for a in self.acts.values()):
            self._push(self.now + 60, TICK, "wrap", None)
            return
        for inc in list(self.incidents.values()):
            if inc.status == "open":
                self._close_incident(inc, "UNRESOLVED")
        self.finished = True

    def _on_tick(self, _: None) -> None:
        self._emit("WORLD_STATE_UPDATED", self.world_view())

    def _on_noop(self, _: None) -> None:
        return

    # ---- sự cố ----------------------------------------------------------------------------
    def schedule_incident(self, ref: str, title: str, origin: str, at: int, effects: list[Effect],
                          only_if_running: str | None = None, scenario: str | None = None, causes: tuple[str, ...] = ()) -> None:
        self._push(at, AVAILABILITY, "trigger", (ref, title, origin, list(effects), only_if_running, scenario, causes))

    def _on_trigger(self, data: tuple[Any, ...]) -> None:
        ref, title, origin, effects, only_if_running, scenario, causes = data
        reason = None
        if only_if_running and self.acts[only_if_running].status != "running":
            reason = f"{self.acts[only_if_running].spec.name} không diễn ra lúc này"
        for effect in effects:
            reason = reason or self.effect_problem(effect, self.now)
        if reason:
            self._emit("SCENARIO_SKIPPED", {"scenario": scenario or ref, "title": title, "reason": reason, "origin": origin})
            return
        for effect in effects:
            self.apply_effect(effect, f"{title} ({self.name_of(effect.target)})" if len(effects) > 1 else title, origin, scenario, causes)

    def effect_problem(self, e: Effect, at: int) -> str | None:
        """Vì sao hiệu ứng này không áp dụng được tại thời điểm at; None nếu được."""
        def over(act_id: str) -> str | None:
            if act_id not in self.acts:
                return f"Không có hoạt động '{act_id}'"
            return "Hoạt động đã kết thúc" if self.acts[act_id].status in ("done", "cancelled") or self.acts[act_id].end <= at else None

        if e.type == "mark_staff_absent":
            if e.target not in self.absent:
                return f"Không có nhân sự '{e.target}'"
            return "Người này đã vắng" if self.absent[e.target] else None
        if e.type == "disable_equipment":
            if e.target not in self.down:
                return f"Không có thiết bị '{e.target}'"
            return "Thiết bị đang hỏng sẵn" if self.down[e.target] else None
        if e.type in ("reduce_capacity", "close_venue"):
            if e.target not in self.venues:
                return f"Không có địa điểm '{e.target}'"
            if e.type == "reduce_capacity" and not (e.amount and e.amount < self.venue_capacity(e.target)):
                return "Sức chứa mới phải nhỏ hơn hiện tại"
            return None
        if e.type == "speaker_absent":
            problem = over(e.target)
            if problem:
                return problem
            act = self.acts[e.target]
            if not act.spec.has_speaker:
                return "Hoạt động này không có người dẫn chính"
            return "Hoạt động đã bắt đầu" if act.status in ("running", "paused") else None
        if e.type == "delay_activity":
            problem = over(e.target)
            if problem:
                return problem
            return "Hoạt động đã bắt đầu" if self.acts[e.target].status != "scheduled" else (None if e.duration_min else "Thiếu số phút trễ")
        if e.type == "reduce_stock":
            problem = over(e.target)
            if problem:
                return problem
            stock = self.acts[e.target].stock
            return None if stock and e.amount and e.amount <= stock else "Số lượng giảm không hợp lệ"
        if e.type == "increase_cost":
            if e.target not in self.items:
                return f"Không có hạng mục chi '{e.target}'"
            return None if e.amount and e.amount <= max(self.items[e.target], 1) else "Mức tăng vượt quá giá trị hạng mục"
        if e.type == "decrease_budget":
            return None if e.amount and e.amount <= self.funding * 0.5 else "Mức giảm phải từ 1 đ đến 50% ngân sách"
        if e.type in ("arrival_surge", "delay_arrivals"):
            if at >= self.close_s - 1800:
                return "Đã quá muộn để đổi giờ khách đến"
            return None if e.duration_min else "Thiếu số phút"
        return "Hiệu ứng không được hỗ trợ"

    def apply_effect(self, e: Effect, title: str, origin: str, scenario: str | None, causes: tuple[str, ...]) -> None:
        kind = EFFECT_INCIDENT[e.type]
        inc = self.open_incident(kind, e.target, title, origin, causes, scenario=scenario, severity="high")
        ref = inc.id
        until = self.now + e.duration_min * 60 if e.duration_min else None
        if e.type == "mark_staff_absent":
            self.absent[e.target].add(ref)
            if not any(x.staff == e.target and x.end > self.now for x in self.assignments):
                inc.mitigated = self.now  # không có ca nào nên không ảnh hưởng
            self.causes_of[f"person:{e.target}"] = ref
            for x in self.assignments:
                if x.staff == e.target:
                    self.causes_of[f"staff:{x.activity}"] = ref
        elif e.type == "disable_equipment":
            self.down[e.target].add(ref)
            self.causes_of[f"equipment:{e.target}"] = ref
        elif e.type in ("reduce_capacity", "close_venue"):
            self.venue_caps[e.target][ref] = 0 if e.type == "close_venue" else int(e.amount or 0)
            self.causes_of[f"venue:{e.target}"] = ref
        elif e.type == "speaker_absent":
            self.speaker_out[e.target].add(ref)
            self.causes_of[f"speaker:{e.target}"] = ref
        elif e.type == "delay_activity":
            act = self.acts[e.target]
            self.causes_of[f"act:{e.target}"] = ref
            self.move_start(e.target, act.start + (e.duration_min or 0) * 60)
            until = None
        elif e.type == "reduce_stock":
            act = self.acts[e.target]
            act.stock = max(0, (act.stock or 0) - int(e.amount or 0))
            self.causes_of[f"stock:{e.target}"] = ref
        elif e.type == "increase_cost":
            if self.now < self.t.d0 - 2 * 3600:
                self.committed += int(e.amount or 0)
            else:
                self.spent += int(e.amount or 0)
            self.items[e.target] += int(e.amount or 0)
            self.causes_of["budget"] = ref
        elif e.type == "decrease_budget":
            self.funding -= int(e.amount or 0)
            self.causes_of["budget"] = ref
        else:
            self._shift_arrivals(e, ref)
        if until is not None and kind in ("staff_absent", "equipment_down", "venue_limited", "speaker_absent"):
            self._push(until, AVAILABILITY, "restore", (kind, e.target, ref))
        elif until is not None:
            self._push(until, AVAILABILITY, "noop", None)

    def _shift_arrivals(self, e: Effect, ref: str) -> None:
        span = (e.duration_min or 30) * 60
        for i, b in enumerate(self.bots):
            if b.status != "out" or b.arrive is None or b.arrive <= self.now:
                continue
            if e.type == "arrival_surge" and b.arrive <= self.now + 3 * span:
                b.arrive = self.now + 60 + int(self._rand(i, "surge", ref) * span)
            elif e.type == "delay_arrivals":
                b.arrive = min(self.close_s - 1800, b.arrive + int(self._rand(i, "rain", ref) * span))
            else:
                continue
            self._push(b.arrive, ARRIVAL, "arrive", i)
        self.causes_of["arrivals"] = ref

    def _on_restore(self, data: tuple[str, str, str]) -> None:
        kind, target, ref = data
        if kind == "staff_absent":
            self.absent[target].discard(ref)
        elif kind == "equipment_down":
            self.down[target].discard(ref)
        elif kind == "venue_limited":
            self.venue_caps[target].pop(ref, None)
        elif kind == "speaker_absent":
            self.speaker_out[target].discard(ref)
        self._emit("RESOURCE_RESTORED", {"kind": kind, "target": target}, causes=(ref,))

    def open_incident(self, type_: str, target: str, title: str, origin: str, causes: tuple[str, ...] = (),
                      scenario: str | None = None, severity: str = "medium", detail: str = "", lead: str | None = None) -> IncidentState:
        key = (type_, target)
        if key in self.open_keys:
            return self.incidents[self.open_keys[key]]
        inc = IncidentState(f"inc-{len(self.incidents) + 1:03d}", type_, target, title, origin,
                            tuple(dict.fromkeys(c for c in causes if c)), self.now, severity, scenario=scenario, detail=detail)
        self.incidents[inc.id] = inc
        self.open_keys[key] = inc.id
        roles = list(dict.fromkeys(self.t.owner(c) for c in ((lead,) if lead else ()) + NOTIFY[type_]))
        self._emit("INCIDENT_TRIGGERED", {
            "incident": inc.id, "type": type_, "target": target, "target_name": self.name_of(target), "title": title,
            "origin": origin, "severity": severity, "detail": detail, "notify": roles, "scenario": scenario,
            "parents": list(inc.causes),
        }, ref=inc.id, causes=inc.causes)
        return inc

    def _close_incident(self, inc: IncidentState, status: str) -> None:
        inc.status, inc.resolved = status.lower(), self.now if status == "RESOLVED" else None
        self.open_keys.pop((inc.type, inc.target), None)
        self._emit("INCIDENT_RESOLVED" if status == "RESOLVED" else "INCIDENT_UNRESOLVED",
                   {"incident": inc.id, "title": inc.title, "open_s": self.now - inc.opened}, causes=(inc.id,))

    def _detect(self) -> None:
        for act_id, act in self.acts.items():
            spec = act.spec
            if spec.is_station and act.status == "running":
                waiting = len(act.queue)
                if waiting > spec.alert_threshold and ("queue_overload", act_id) not in self.open_keys:
                    causes = tuple(c for c in (self.causes_of.get(f"staff:{act_id}"), self.causes_of.get("arrivals"),
                                               self.causes_of.get(f"stock:{act_id}"),
                                               *(self._cause(f"equipment:{e}") for e in spec.equipment if self.down[e])) if c)
                    self.open_incident("queue_overload", act_id, f"{waiting} người đang chờ ở {spec.name}", "state", causes)
                if act.stock == 0 and waiting and ("stock_short", act_id) not in self.open_keys:
                    self.open_incident("stock_short", act_id, f"{spec.name} đã hết đồ, còn {waiting} người chờ", "state",
                                       (self.causes_of.get(f"stock:{act_id}") or "",))
                act.calm_since = (act.calm_since if act.calm_since is not None else self.now) if waiting <= spec.alert_threshold // 2 else None
            if act.status in ("running", "paused") and spec.staff_needed:
                present = len(self.staff_at(act_id))
                if present < spec.staff_needed:
                    if act.short_since is None:
                        act.short_since = self.now
                    act.short_people = spec.staff_needed - present
                    if ("staff_shortage", act_id) not in self.open_keys and not act.staff_flagged:
                        self.open_incident("staff_shortage", act_id, f"{spec.name} thiếu {spec.staff_needed - present} người", "state",
                                           (self.causes_of.get(f"staff:{act_id}") or "",))
                elif act.short_since is not None:
                    act.short_s += (self.now - act.short_since) * act.short_people
                    act.short_since = None
            elif act.short_since is not None:
                act.short_s += (self.now - act.short_since) * act.short_people
                act.short_since = None
            if spec.kind == "session" and act.status == "running" and act.unmet >= 10 and ("room_overflow", act_id) not in self.open_keys:
                self.open_incident("room_overflow", act_id, f"{act.unmet} người không vào được {spec.name}", "state",
                                   (self.causes_of.get(f"venue:{act.venue}") or "",))
        if self.available < 0:
            if not any(k[0] == "budget_shortfall" for k in self.open_keys):
                self.open_incident("budget_shortfall", "budget", f"Thiếu {-self.available:,} đ so với nguồn tiền".replace(",", "."), "state",
                                   (self.causes_of.get("budget") or "",))
        for inc in list(self.incidents.values()):
            if inc.status == "open" and self._is_over(inc):
                self._close_incident(inc, "RESOLVED" if self._is_over(inc) == "resolved" else "UNRESOLVED")

    def _is_over(self, inc: IncidentState) -> str | None:
        target, act = inc.target, self.acts.get(inc.target)
        ended = act is not None and act.status in ("done", "cancelled")
        if inc.type == "staff_absent":
            if not self.absent[target]:
                return "resolved"
            # Khi người thay thế nhận ca, ca cũ của người vắng đã được bàn giao.
            held = [x for x in self.assignments if x.staff == target and x.end > self.now
                    and self.acts[x.activity].status not in ("done", "cancelled")]
            return None if held else "resolved" if inc.mitigated else "unresolved" if self.now >= self.t.d0 else None
        if inc.type == "staff_shortage":
            if ended:
                return "unresolved"
            return "resolved" if len(self.staff_at(target)) >= act.spec.staff_needed else None  # type: ignore[union-attr]
        if inc.type == "equipment_down":
            return "resolved" if not self.down[target] else None
        if inc.type == "speaker_absent":
            if ended:
                return "unresolved"
            return "resolved" if not self.speaker_out[target] else None
        if inc.type == "session_delayed":
            if act.status == "cancelled":  # type: ignore[union-attr]
                return "unresolved"
            return "resolved" if act.status in ("running", "paused", "done") else None  # type: ignore[union-attr]
        if inc.type == "queue_overload":
            if ended:
                return "unresolved"
            if act.calm_since is None:  # type: ignore[union-attr]
                return None
            if self.now - act.calm_since >= RECHECK_S:  # type: ignore[union-attr]
                return "resolved"
            self._push(act.calm_since + RECHECK_S, CHECK, "noop", None)  # type: ignore[union-attr]
            return None
        if inc.type == "stock_short":
            if ended:
                return "resolved" if act.unmet == 0 else "unresolved"  # type: ignore[union-attr]
            return "resolved" if inc.mitigated and act.stock else None  # type: ignore[union-attr]
        if inc.type == "room_overflow":
            return "unresolved" if ended else None
        if inc.type in ("budget_shortfall", "cost_increase"):
            return "resolved" if self.available >= 0 else None
        if inc.type == "venue_limited":
            return "resolved" if inc.id not in self.venue_caps[target] else None
        return "resolved" if self.now > inc.opened else None

    # ---- hành động đã được QC cho phép -------------------------------------------------
    def respond(self, incident_id: str | None) -> None:
        inc = self.incidents.get(incident_id or "")
        if inc and inc.first_response is None:
            inc.first_response = self.now

    def mitigate(self, types: tuple[str, ...], target: str | None) -> None:
        for inc in self.incidents.values():
            if inc.status == "open" and inc.type in types and target in (None, inc.target) and inc.mitigated is None:
                inc.mitigated = self.now

    def move_start(self, act_id: str, start: int) -> None:
        act = self.acts[act_id]
        shift = start - act.start
        act.token += 1
        act.status = "scheduled"
        act.start, act.end = start, act.end + shift
        for x in self.assignments:
            if x.activity == act_id:
                x.start, x.end = x.start + shift, x.end + shift
        self._push(start, START, "activity_start", (act_id, act.token))

    def at(self, when: int, kind: str, data: Any) -> None:
        self._push(when, AVAILABILITY, kind, data)

    def _on_apply(self, action: Any) -> None:
        from campus.validation.gateway import apply_action

        apply_action(self, action)

    # ---- góc nhìn ------------------------------------------------------------------------
    def name_of(self, target: str) -> str:
        for group in (self.acts, self.venues, self.gear):
            if target in group:
                item = group[target]
                return item.spec.name if isinstance(item, Act) else item.name
        return self.staff_names.get(target) or self.names.get(target) or {"budget": "Ngân sách", "all": "Khách tham dự"}.get(target, target)

    def budget_view(self) -> dict[str, int]:
        return {"cap": self.cap, "funding": self.funding, "committed": self.committed, "spent": self.spent, "available": self.available}

    def world_view(self) -> dict[str, Any]:
        rooms: dict[str, int] = {v: 0 for v in self.venues}
        lobby = 0
        for b in self.bots:
            if b.status == "queue" and b.place:
                rooms[self.acts[b.place].venue] += 1
            elif b.status == "inside":
                if b.place:
                    rooms[self.acts[b.place].venue] += 1
                else:
                    lobby += 1
        return {
            "arrived": sum(b.arrive is not None and b.status != "out" for b in self.bots),
            "inside": self.inside(), "left": sum(b.status == "left" for b in self.bots), "free": lobby,
            "registered": sum(b.registered for b in self.bots),
            "venues": {v: {"people": n, "capacity": self.venue_capacity(v)} for v, n in rooms.items()},
            "activities": {k: {
                "status": a.status, "venue": a.venue, "start": a.start, "end": a.end, "delay_s": max(0, (a.actual_start or max(self.now, a.start) if a.status != "scheduled" else a.start) - a.planned_start),
                "present": len(a.present), "attended": a.attended, "unmet": a.unmet,
                **({"waiting": len(a.queue), "serving": sum(d.serving is not None for d in a.desks), "served": a.served,
                    "abandoned": a.abandoned, "desks_open": sum(self._desk_works(d, a) for d in a.desks), "stock": a.stock} if a.spec.is_station else {}),
            } for k, a in self.acts.items()},
            "equipment_down": [e for e, why in self.down.items() if why],
            "staff_absent": [s for s, why in self.absent.items() if why],
            "budget": self.budget_view(),
        }


def p95(values: list[int]) -> int | None:
    return sorted(values)[math.ceil(0.95 * len(values)) - 1] if values else None


def summarize(e: Engine) -> dict[str, Any]:
    """KPI tính bằng code từ trạng thái cuối. Thiếu dữ liệu thì để None, không thay bằng 0."""
    t = e.t
    sessions = [a for a in e.acts.values() if a.spec.kind == "session"]
    gate = e.acts.get(e.gate) if e.gate else None
    arrived = sum(b.arrive is not None and b.status != "out" for b in e.bots)
    entered = gate.served if gate else arrived
    waits = gate.waits if gate else []
    demand, unmet = sum(a.demand for a in sessions), sum(a.unmet for a in sessions)
    delays = {a.spec.id: ((a.actual_start - a.planned_start) if a.actual_start is not None else None) for a in e.acts.values()}
    lost = sum(sum(a.waits) + a.wasted_s for a in e.acts.values()) / 60
    # Khách không qua được cổng mất cả buổi: tính bằng số phút nội dung một khách trung bình muốn xem.
    turned_away = (gate.abandoned + gate.unmet) if gate else 0
    lost += turned_away * sum(a.spec.appeal * (tod(a.spec.end) - tod(a.spec.start)) for a in sessions) / 60
    for a in sessions:
        length = tod(a.spec.end) - tod(a.spec.start)
        if a.status == "cancelled":
            lost += max(a.demand, a.attended) * length / 60
        else:
            lost += a.attended * (max(0, (a.actual_start or 0) - a.planned_start) + a.paused_s) / 60 + a.unmet * length / 60
    s = t.success
    worst = max((d for a in sessions if (d := delays[a.spec.id]) is not None), default=0)
    ratio = entered / t.audience.target
    unmet_ratio = unmet / demand if demand else 0.0
    wait95 = p95(waits)
    checks = {
        "on_time": all(a.status == "done" for a in sessions) and worst <= s.max_delay_min * 60,
        "queue": wait95 is None or wait95 <= s.max_wait_p95_min * 60,
        "attendance": ratio >= s.min_attendance_ratio,
        "demand": unmet_ratio <= s.max_unmet_ratio,
        "budget": e.available >= 0,
    }
    return {
        "registered": sum(b.registered for b in e.bots), "arrived": arrived, "checked_in": entered, "attendance_ratio": round(ratio, 4),
        "wait_mean_s": round(mean(waits), 1) if waits else None, "wait_p95_s": wait95,
        "max_queue": gate.max_queue if gate else None, "abandoned": gate.abandoned if gate else None,
        "not_served": gate.unmet if gate else None,
        "sessions_done": sum(a.status == "done" for a in sessions), "sessions_total": len(sessions),
        "sessions_cancelled": sum(a.status == "cancelled" for a in sessions),
        "sessions_late": sum((delays[a.spec.id] or 0) > s.max_delay_min * 60 for a in sessions), "worst_delay_s": worst,
        "unmet": unmet, "unmet_ratio": round(unmet_ratio, 4),
        "finished_at": max((a.actual_end or 0 for a in e.acts.values()), default=0),
        "overtime_s": max(0, max((a.actual_end or 0 for a in e.acts.values()), default=0) - e.close_s),
        "budget": e.budget_view(), "guest_minutes_lost": round(lost),
        "incidents": len(e.incidents), "incidents_resolved": sum(i.status == "resolved" for i in e.incidents.values()),
        "incidents_unresolved": sum(i.status == "unresolved" for i in e.incidents.values()),
        "activities": [{
            "id": a.spec.id, "name": a.spec.name, "kind": a.spec.kind, "status": a.status, "venue": a.venue,
            "planned_start": a.planned_start, "actual_start": a.actual_start, "actual_end": a.actual_end, "delay_s": delays[a.spec.id],
            "paused_s": a.paused_s, "attended": a.attended, "demand": a.demand, "unmet": a.unmet, "staff_short_min": round(a.short_s / 60),
            "wait_p95_s": p95(a.waits) if a.spec.is_station else None, "max_queue": a.max_queue if a.spec.is_station else None,
            "stock_left": a.stock,
        } for a in e.acts.values()],
        "checks": checks, "on_plan": all(checks.values()),
    }
