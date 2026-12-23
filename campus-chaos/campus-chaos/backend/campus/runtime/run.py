"""Vòng đời một lần chạy: tạo đội, để các ban bàn bạc, chạy thế giới, xử lý sự cố, làm báo cáo."""
from __future__ import annotations

import asyncio
import json
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Callable

from openharness.api.usage import UsageSnapshot
from openharness.config.settings import PermissionSettings
from openharness.engine.messages import ConversationMessage
from openharness.engine.query import MaxTurnsExceeded, QueryContext, run_query
from openharness.engine.stream_events import ErrorEvent, ToolExecutionCompleted, ToolExecutionStarted
from openharness.permissions.checker import PermissionChecker

from campus.domain.template import DAY, EventTemplate, lint_plan, tod
from campus.runtime import prompts
from campus.reporting.document import gist, trim_address
from campus.runtime.tools import Reply, ReportArgs, ScenarioArgs, registry_for
from campus.runtime.view import View
from campus.simulation.engine import Engine, summarize
from campus.storage.db import Database, now
from campus.storage.journal import Journal
from campus.validation.gateway import ACTION_LABELS, Action, check, schedule

REPORT_RESERVE = 6
CALLS_PER_TURN = 4
MAX_OUTPUT_TOKENS = 6000  # gồm cả phần suy luận nội bộ của model
MAX_PLANNING_TASKS = 4
# Việc không tốn tiền, không lấy người của ca khác thì ban có quyền tự quyết.
ROUTINE = {"OPEN_DESK", "SHIFT_STAFF", "REPAIR", "REPLACE_SPEAKER", "REMINDER"}
WAKING = {"REQUEST", "RESPONSE", "PROPOSAL", "OBJECTION"}
CLOSED = {"FINISHED", "STOPPED", "FAILED"}


class RunFailure(RuntimeError):
    def __init__(self, reason: str, event: str = "RUN_FAILED") -> None:
        super().__init__(reason)
        self.event = event


class Stopped(Exception):
    pass


class BudgetSpent(RuntimeError):
    pass


@dataclass
class Session:
    id: str
    role: str
    name: str
    instructions: str
    parent: str | None = None
    objective: str = ""
    registry: Any = None
    inbox: list[dict[str, Any]] = field(default_factory=list)  # {text, wake, discussion, message?}
    running: bool = False
    turn_id: str | None = None
    invocation: str | None = None
    discussion: str | None = None
    turn_done: bool = False
    turns: int = 0

    def meta(self, **extra: Any) -> dict[str, Any]:
        return {"source": self.role, "session_id": self.id, "turn_id": self.turn_id, "invocation_id": self.invocation, "discussion_id": self.discussion, **extra}


@dataclass
class Proposal:
    id: str
    action: Action
    reason: str
    discussion: str | None
    waiting: list[str]
    status: str = "pending"  # pending, waiting_human, approved, rejected
    approvals: list[dict[str, str]] = field(default_factory=list)
    nudged: bool = False


class SessionMeter:
    """Đếm mọi lần gọi model, kể cả lần thử lại."""

    def __init__(self, run: "Run", session: Session) -> None:
        self.run, self.session, self.started = run, session, 0.0

    def begin(self) -> str:
        limit = self.run.t.agents.max_calls - (0 if self.run.reporting else REPORT_RESERVE)
        if self.run.calls >= limit:
            self.run.out_of_calls = True
            raise BudgetSpent("Đã dùng hết số lần gọi AI cho phép")
        self.run.calls += 1
        self.session.invocation = self.run.next_id("inv")
        self.started = time.monotonic()
        return self.session.invocation

    def end(self, invocation: str, ok: bool, usage: UsageSnapshot | None, model: str | None, error: str | None) -> None:
        if usage:
            self.run.tokens_in += usage.input_tokens
            self.run.tokens_out += usage.output_tokens
        self.run.model_failures = 0 if ok else self.run.model_failures + 1
        if self.run.journal.closed:
            return
        self.run.log("MODEL_CALLED", {
            "ok": ok, "model": model or self.run.model, "seconds": round(time.monotonic() - self.started, 2), "error": (error or "")[:300] or None,
            "input_tokens": usage.input_tokens if usage else None, "output_tokens": usage.output_tokens if usage else None, "calls": self.run.calls,
        }, **self.session.meta())


class Run:
    def __init__(self, run_id: str, db: Database, template: EventTemplate, model: str, client_for: Callable[["Run", Session], Any], pace_s: float = 0.12,
                 parent_run: str | None = None) -> None:
        self.id, self.db, self.t, self.model = run_id, db, template, model
        db.add_run(run_id, template.name, template_id=template.id, model=model, seed=template.seed, chaos_mode=template.chaos.mode, parent_id=parent_run, brief=template.model_dump_json())
        self.client_for, self.pace_s, self.parent_run = client_for, pace_s, parent_run
        self.journal = Journal(db, run_id)
        self.engine = Engine(template)
        self.view = View(self)
        self.status, self.phase = "STARTING", "PLANNING"
        self.sessions: dict[str, Session] = {}
        self.ready: deque[str] = deque()
        self.messages: dict[str, dict[str, Any]] = {}
        self.message_keys: dict[tuple[Any, ...], str] = {}
        self.answered: set[str] = set()
        self.tasks: dict[str, dict[str, Any]] = {}
        self.discussions: dict[str, dict[str, Any]] = {}
        self.proposals: dict[str, Proposal] = {}
        self.refused: dict[str, str] = {}  # người duyệt đã từ chối, kèm lý do
        self.blocked: set[str] = set()  # QC từng chặn; được xét lại vì thế giới có thể đã đổi
        self.scenarios: list[dict[str, Any]] = []
        self.scenarios_manual: list[dict[str, Any]] = []
        self.unmodelled: list[dict[str, str]] = []
        self.insight: dict[str, Any] | None = None
        self.refs: dict[str, str] = {}
        self.handled: dict[tuple[str, str], int] = {}
        self.calls = self.tokens_in = self.tokens_out = self.model_failures = 0
        self.out_of_calls = self.reporting = self.peer_confirmed = False
        self.chaos_wakes = 0
        self.counters: dict[str, int] = {}
        self.stop_requested = self.pause_requested = False
        self.steps_allowed = 0
        self.resume_signal = asyncio.Event()
        self.human_signal = asyncio.Event()
        self.started_at = time.time()

    # ---- ghi nhật ký --------------------------------------------------------------------
    def next_id(self, kind: str) -> str:
        self.counters[kind] = self.counters.get(kind, 0) + 1
        return f"{kind}-{self.counters[kind]:03d}"

    def log(self, type_: str, payload: dict[str, Any], key: str | None = None, related: list[str] | None = None, **meta: Any) -> dict[str, Any]:
        return self.journal.append(type_, payload, self.engine.now, key, related, **meta)

    def set_status(self, status: str) -> None:
        if status != self.status:
            self.status = status
            self.db.set_run(self.id, status=status)
            self.log("STATUS_CHANGED", {"status": status, "phase": self.phase})

    def set_phase(self, phase: str) -> None:
        if phase != self.phase:
            self.phase = phase
            self.log("PHASE_CHANGED", {"phase": phase})

    def flush_engine(self, emitted: list[Any]) -> list[dict[str, Any]]:
        rows = []
        for item in emitted:
            causes = [self.refs[c] for c in item.causes if c in self.refs]
            event = self.log(item.type, item.payload, causation_id=causes[0] if causes else None, related=causes[1:] or None, source="engine")
            if item.ref:
                self.refs[item.ref] = event["event_id"]
            rows.append(event)
        return rows

    def commit(self, action: Action) -> Any:
        """Chạy một hành động qua QC và ghi mọi thay đổi do nó gây ra."""
        self.engine.out = []
        verdict = schedule(self.engine, action)
        self.flush_engine(self.engine.out)
        self.engine.out = []
        return verdict

    # ---- điều khiển ------------------------------------------------------------------------
    @property
    def held(self) -> bool:
        return self.pause_requested and self.steps_allowed == 0

    async def checkpoint(self) -> None:
        if self.stop_requested:
            raise Stopped
        while self.held:
            self.set_status("PAUSED")
            self.resume_signal.clear()
            await self.resume_signal.wait()
            if self.stop_requested:
                raise Stopped
        if self.status in ("PAUSED", "PAUSING") and not self.pause_requested:
            self.set_status("RUNNING")

    def pause(self) -> None:
        self.pause_requested = True
        self.set_status("PAUSING")

    def resume(self) -> None:
        self.pause_requested = False
        self.resume_signal.set()

    def step_once(self) -> None:
        self.steps_allowed += 1
        self.resume_signal.set()

    def stop(self) -> None:
        self.stop_requested = True
        self.resume_signal.set()
        self.human_signal.set()

    # ---- phiên ---------------------------------------------------------------------------------
    def roles(self) -> dict[str, str]:
        return {**{d.id: d.name for d in self.t.departments}, "chaos": "Chaos"}

    def _new_session(self, role: str, name: str, instructions: str, parent: str | None, objective: str = "") -> Session:
        s = Session(f"sess-{role}", role, name, instructions, parent, objective)
        s.registry = registry_for(self, s)
        self.sessions[role] = s
        return s

    def spawn(self, root: Session, role: str, objective: str, call: str) -> Reply:
        roles = self.roles()
        if role not in roles:
            return Reply(f"Không có vai trò '{role}'. Danh sách: {', '.join(roles)}", ok=False)
        if role in self.sessions:
            same = self.sessions[role].objective == objective
            return Reply(f"Phiên {self.sessions[role].id} đã có" if same else f"Vai trò '{role}' đã được tạo", ok=same)
        department = next((d for d in self.t.departments if d.id == role), None)
        s = self._new_session(role, roles[role], prompts.organizer(self.t, department) if department else prompts.chaos(self.t), root.id, objective)
        self.log("SESSION_SPAWNED", {"session_id": s.id, "role": role, "name": s.name, "parent_session_id": root.id, "objective": objective, "model": self.model,
                                     "kind": "chaos" if role == "chaos" else "organizer", "capabilities": self.t.capabilities_of(role)},
                 key=f"spawn:{role}", **root.meta(tool_call_id=call, target_session_id=s.id))
        if len(self.sessions) == len(roles) + 1:
            root.turn_done = True
        return Reply(f"Đã tạo {s.id}")

    def notify(self, role: str, text: str, wake: bool = True, discussion: str | None = None, message: str | None = None) -> None:
        s = self.sessions.get(role)
        if s is None:
            return
        s.inbox.append({"text": text, "wake": wake, "discussion": discussion, "message": message})
        if wake and role not in self.ready:
            self.ready.append(role)

    async def run_turn(self, s: Session) -> None:
        s.running, s.turn_done = True, False
        s.turns += 1
        s.turn_id = self.next_id("turn")
        items, s.inbox = s.inbox, []
        s.discussion = next((i["discussion"] for i in items if i["wake"] and i["discussion"]), None) or next((i["discussion"] for i in items if i["discussion"]), None)
        self.log("AGENT_STARTED", {"role": s.role, "turn": s.turns}, **s.meta())
        for i in items:
            if i["message"]:
                self.log("MESSAGE_RECEIVED", {"message_id": i["message"], "recipient": s.role}, key=f"recv:{i['message']}", **s.meta())
        observation = self.observation(s, items)
        context = QueryContext(
            api_client=self.client_for(self, s), tool_registry=s.registry, cwd=self.db.path.parent, model=self.model, system_prompt=s.instructions, max_tokens=MAX_OUTPUT_TOKENS,
            permission_checker=PermissionChecker(PermissionSettings(allowed_tools=[t.name for t in s.registry.list_tools()])),
            max_turns=CALLS_PER_TURN, tool_metadata={},
        )
        history = [ConversationMessage.from_user_text(observation)]
        error, pending = None, 0
        stream = run_query(context, history)
        try:
            async for event, _ in stream:
                if isinstance(event, ToolExecutionStarted):
                    pending += 1
                elif isinstance(event, ToolExecutionCompleted):
                    pending -= 1
                    if event.is_error and not (event.metadata or {}).get("tool_call_id"):
                        self.log("TOOL_RESULT", {"tool": event.tool_name, "ok": False, "result": event.output[:400]}, **s.meta())
                    if s.turn_done and pending == 0:
                        break
                elif isinstance(event, ErrorEvent):
                    error = event.message
        except MaxTurnsExceeded:
            pass
        except Exception as problem:  # noqa: BLE001 - lỗi của một phiên không được làm sập lần chạy
            error = f"{type(problem).__name__}: {problem}"
        finally:
            await stream.aclose()
            s.running = False
        self.db.add_turn(self.id, s.role, s.turn_id, [m.model_dump(mode="json") for m in history])
        if error and not self.out_of_calls:
            self.log("AGENT_FAILED", {"role": s.role, "reason": error[:300]}, **s.meta())
            if self.model_failures >= 4 or "HTTP 401" in error or "HTTP 403" in error:
                raise RunFailure(f"Không gọi được AI: {error[:240]}")
        else:
            self.log("AGENT_FINISHED", {"role": s.role}, **s.meta())
        s.turn_id = None
        if any(i["wake"] for i in s.inbox) and s.role not in self.ready:
            self.ready.append(s.role)

    async def drain(self, max_turns: int) -> bool:
        """Cho các ban làm việc tới khi hết việc hoặc hết lượt. True nếu tự kết thúc."""
        active: set[asyncio.Task[None]] = set()
        turns = 0
        try:
            while True:
                if not active:
                    await self.checkpoint()
                while self.ready and len(active) < self.t.agents.concurrency and turns < max_turns and not self.out_of_calls and not self.stop_requested and not self.held:
                    role = next((r for r in self.ready if not self.sessions[r].running), None)
                    if role is None:
                        break
                    self.ready.remove(role)
                    turns += 1
                    active.add(asyncio.create_task(self.run_turn(self.sessions[role])))
                if active:
                    done, active = await asyncio.wait(active, return_when=asyncio.FIRST_COMPLETED)
                    for task in done:
                        task.result()
                    if self.stop_requested:
                        raise Stopped
                    continue
                if self.held:
                    continue  # checkpoint ở đầu vòng sẽ chờ
                if any(p.status == "waiting_human" for p in self.proposals.values()):
                    self.set_status("WAITING_HUMAN")
                    self.human_signal.clear()
                    await self.human_signal.wait()
                    if self.stop_requested:
                        raise Stopped
                    self.set_status("RUNNING")
                    continue
                forgotten = [p for p in self.proposals.values() if p.status == "pending" and not p.nudged]
                if forgotten and turns < max_turns and not self.out_of_calls:
                    for p in forgotten:
                        p.nudged = True
                        self.notify(p.waiting[0], f"Đề xuất {p.id} vẫn chờ bạn duyệt. Gọi review_proposal ngay.", discussion=p.discussion)
                    continue
                break
        finally:
            for task in active:
                task.cancel()
            if active:
                await asyncio.gather(*active, return_exceptions=True)
        finished = not self.ready
        self.ready.clear()
        for p in self.proposals.values():
            if p.status == "pending":
                self._reject(p, "system", "Hết thời gian bàn mà chưa có người duyệt", wake=False)
        return finished

    # ---- công cụ của ban tổ chức ------------------------------------------------------------
    def open_discussion(self, topic: str, incident: str | None = None) -> str:
        did = self.next_id("disc")
        self.discussions[did] = {"id": did, "topic": topic, "incident": incident, "messages": []}
        self.log("DISCUSSION_OPENED", {"topic": topic, "incident": incident}, discussion_id=did, causation_id=self.refs.get(incident or ""))
        return did

    def close_discussion(self, did: str, outcome: str) -> None:
        self.log("DISCUSSION_CLOSED", {"outcome": outcome, "topic": self.discussions[did]["topic"]}, key=f"close:{did}", discussion_id=did)

    def send_message(self, s: Session, recipient: str, kind: str, content: str, reply_to: str | None, call: str, summary: str = "") -> Reply:
        organizers = [d.id for d in self.t.departments]
        if s.role not in organizers:
            return Reply("Phiên này không được nhắn tin", ok=False)
        if recipient not in organizers or recipient == s.role:
            return Reply(f"Người nhận phải là một ban khác: {', '.join(r for r in organizers if r != s.role)}", ok=False)
        parent = self.messages.get(reply_to or "")
        if reply_to and parent is None:
            return Reply(f"Không có tin '{reply_to}'", ok=False)
        if kind == "RESPONSE" and (parent is None or parent["recipient"] != s.role or parent["sender"] != recipient):
            return Reply("RESPONSE cần reply_to là mã tin mà ban đó đã gửi cho bạn. Nếu không trả lời ai, dùng NOTIFICATION hoặc REQUEST", ok=False)
        key = (s.role, recipient, " ".join(content.lower().split()))
        if key in self.message_keys:
            return Reply("Bạn đã gửi đúng tin này rồi", ok=False)
        if kind == "REQUEST" and any(m["sender"] == s.role and m["recipient"] == recipient and m["kind"] == "REQUEST" and m["id"] not in self.answered and m["phase"] == self.phase
                                     and m["discussion"] == (s.discussion or m["discussion"]) for m in self.messages.values()):
            return Reply(f"Bạn đã hỏi {recipient} và đang chờ trả lời. Đừng hỏi lại; làm tiếp với số liệu đang có hoặc finish_turn", ok=False)
        did = (parent or {}).get("discussion") or s.discussion or self.open_discussion("Trao đổi chung")
        mid = self.next_id("msg")
        self.message_keys[key] = mid
        self.messages[mid] = {"id": mid, "sender": s.role, "recipient": recipient, "kind": kind, "content": content, "reply_to": reply_to, "discussion": did, "phase": self.phase}
        self.discussions[did]["messages"].append(mid)
        self.log("MESSAGE_SENT", {"message_id": mid, "sender": s.role, "recipient": recipient, "kind": kind, "content": content, "summary": trim_address(summary.strip() or gist(content), [x for d in self.t.departments for x in (d.id, d.name)]), "reply_to": reply_to},
                 **{**s.meta(tool_call_id=call, target=recipient, target_session_id=self.sessions[recipient].id), "discussion_id": did})
        if parent and kind == "RESPONSE":
            self.answered.add(reply_to or "")
            if parent["kind"] == "REQUEST" and "director" not in (s.role, recipient) and not self.peer_confirmed:
                self.peer_confirmed = True
                self.log("PEER_EXCHANGE_CONFIRMED", {"request": reply_to, "response": mid, "between": [recipient, s.role]}, discussion_id=did)
        self.notify(recipient, f"[{mid}] {kind} từ {s.role}" + (f" (trả lời {reply_to})" if reply_to else "") + f": {content}", kind in WAKING, did, mid)
        return Reply(f"Đã gửi {mid}", acting=True)

    def assign_task(self, s: Session, department: str, goal: str, ask: str | None) -> Reply:
        organizers = [d.id for d in self.t.departments]
        if department not in organizers or department == s.role:
            return Reply(f"Chỉ giao được cho: {', '.join(r for r in organizers if r != s.role)}", ok=False)
        if ask and (ask not in organizers or ask == department):
            return Reply("ask_department phải là một ban khác ban nhận việc", ok=False)
        if self.phase == "PLANNING" and len(self.tasks) >= MAX_PLANNING_TASKS:
            return Reply("Đã giao đủ việc cho giai đoạn này. Chỉ trả lời câu hỏi hoặc duyệt đề xuất", ok=False)
        if any(t["department"] == department and t["goal"] == goal for t in self.tasks.values()):
            return Reply("Việc này đã giao rồi", ok=False)
        tid = self.next_id("task")
        did = self.open_discussion(goal[:120]) if self.phase == "PLANNING" or not s.discussion else s.discussion
        self.tasks[tid] = {"id": tid, "department": department, "goal": goal, "status": "TODO", "discussion": did, "ask": ask}
        self.log("TASK_CREATED", {"task_id": tid, "department": department, "goal": goal, "ask_department": ask, "status": "TODO"}, **{**s.meta(task_id=tid, target=department), "discussion_id": did})
        hint = f" Hãy hỏi ban {ask} thông tin còn thiếu bằng send_message kind=REQUEST trước khi kết luận." if ask else ""
        self.notify(department, f"[{tid}] Director giao việc: {goal}{hint}", True, did)
        return Reply(f"Đã giao {tid}", acting=True)

    def finish_turn(self, s: Session, summary: str, done: list[str]) -> Reply:
        notes = []
        for tid in done:
            task = self.tasks.get(tid)
            if not task or task["department"] != s.role:
                notes.append(f"{tid} không phải việc của bạn")
            elif task["status"] == "DONE":
                continue
            elif not (any(self.messages[m]["sender"] == s.role for m in self.discussions[task["discussion"]]["messages"])
                      or any(p.action.actor == s.role and p.discussion == task["discussion"] for p in self.proposals.values())):
                notes.append(f"{tid} chưa có tin nhắn hay đề xuất nào làm bằng chứng nên chưa thể đóng")
            else:
                task["status"] = "DONE"
                self.log("TASK_UPDATED", {"task_id": tid, "status": "DONE", "note": summary}, **s.meta(task_id=tid))
        s.turn_done = True
        return Reply("; ".join(notes) or "Đã kết thúc lượt")

    def available_staff(self, activity: str) -> Reply:
        act = self.engine.acts.get(activity)
        if act is None:
            return Reply(f"Không có hoạt động '{activity}'", ok=False)
        start = max(self.engine.now, act.start)
        free = self.engine.free_staff(start, act.end, act.spec.skill)
        busy = [f"{s} (bận {b})" for s in self.engine.skills if not self.engine.absent[s] and (not act.spec.skill or act.spec.skill in self.engine.skills[s])
                and (b := self.engine.busy(s, start, act.end)) and b != activity]
        spec, on = act.spec, sorted({x.staff for x in self.engine.assignments if x.activity == activity and x.end > start and not self.engine.absent[x.staff]})
        need = f"{len(on)}/{spec.max_desks} quầy có người" if spec.is_station else f"{len(on)}/{spec.staff_needed} người cần có"
        full = " Đã đủ, không cần và không thể thêm người." if len(on) >= (spec.max_desks if spec.is_station else max(spec.staff_needed, 1)) else ""
        return Reply(f"Hiện đã phân cho {activity}: {', '.join(on) or 'chưa có ai'} ({need}).{full if spec.is_station else full.replace(' và không thể', '')}\n"
                     f"Rảnh trong giờ {activity}{f' và có kỹ năng {act.spec.skill}' if act.spec.skill else ''}: {', '.join(free[:15]) or 'không có ai'}.\nĐủ kỹ năng nhưng bận: {', '.join(busy[:15]) or 'không có'}")

    # ---- đề xuất, duyệt, QC --------------------------------------------------------------------
    def submit_proposal(self, s: Session, type_: str, params: dict[str, Any], reason: str, call: str) -> Reply:
        fingerprint = f"{type_}:{json.dumps(params, sort_keys=True)}"
        if fingerprint in self.refused:
            return Reply(f"Lặp lại đề xuất đã bị từ chối: {self.refused[fingerprint]}. Hãy đổi phương án hoặc kết thúc lượt", ok=False)
        if fingerprint in self.blocked:
            again = check(self.engine, Action("", type_, s.role, params))
            if not again.ok:
                return Reply(f"Lặp lại đề xuất đã bị QC chặn [{again.code}]: {again.message}. Hãy đổi phương án hoặc kết thúc lượt", ok=False)
            self.blocked.discard(fingerprint)
        if any(p.status in ("pending", "waiting_human", "approved") and p.action.type == type_ and p.action.params == params for p in self.proposals.values()):
            return Reply("Đề xuất này đã có rồi", ok=False)
        incident = self.discussions.get(s.discussion or "", {}).get("incident")
        action = Action(self.next_id("act"), type_, s.role, params, incident=incident)
        verdict = check(self.engine, action)
        action.cost = verdict.cost
        pid = self.next_id("prop")
        event = self.log("PROPOSAL_SUBMITTED", {"proposal_id": pid, "action_id": action.id, "type": type_, "label": ACTION_LABELS[type_], "params": params, "reason": reason,
                                                "cost": verdict.cost, "warnings": verdict.warnings}, causation_id=self.refs.get(incident or ""), **s.meta(tool_call_id=call))
        self.refs[pid] = event["event_id"]
        if not verdict.ok:
            self._qc_rejected(pid, action, verdict)
            return Reply(f"QC từ chối [{verdict.code}]: {verdict.message}", ok=False)
        waiting = []
        finance, leader = self.t.owner("finance"), self.t.owner("leadership")
        if verdict.cost and s.role != finance:
            waiting.append(finance)
        if (type_ not in ROUTINE or verdict.cost or params.get("release_current")) and s.role != leader:
            waiting.append(leader)
        p = Proposal(pid, action, reason, s.discussion, waiting)
        self.proposals[pid] = p
        if not waiting:
            text = self._approved(p, "Trong thẩm quyền của ban")
            return Reply(text, ok=not text.startswith("QC"), acting=True)
        self._ask_review(p)
        return Reply(f"Đã gửi {pid}, chờ {' rồi '.join(waiting)} duyệt", acting=True)

    def describe(self, p: Proposal) -> str:
        a = p.action
        detail = ", ".join(f"{k}={v}" for k, v in a.params.items())
        return f"{p.id}: {ACTION_LABELS[a.type]} ({detail}) do {a.actor} đề xuất, chi phí {a.cost:,} đ. Lý do: {p.reason}".replace(",", ".") if a.cost else \
            f"{p.id}: {ACTION_LABELS[a.type]} ({detail}) do {a.actor} đề xuất, không tốn tiền. Lý do: {p.reason}"

    def _ask_review(self, p: Proposal) -> None:
        self.notify(p.waiting[0], f"CHỜ BẠN DUYỆT {self.describe(p)}", True, p.discussion)

    def review(self, s: Session, pid: str, decision: str, reason: str) -> Reply:
        p = self.proposals.get(pid)
        if p is None or p.status != "pending":
            return Reply("Đề xuất không tồn tại hoặc đã xử lý xong", ok=False)
        if p.waiting[0] != s.role:
            return Reply(f"Đề xuất này đang chờ {p.waiting[0]}", ok=False)
        if decision == "reject":
            self._reject(p, s.role, reason)
            return Reply("Đã từ chối", acting=True)
        p.approvals.append({"by": s.role, "reason": reason})
        p.waiting.pop(0)
        if p.waiting:
            self.log("REVIEW_RECORDED", {"proposal_id": pid, "by": s.role, "reason": reason, "next": p.waiting[0]}, **s.meta())
            self._ask_review(p)
            return Reply(f"Đã duyệt, chuyển tiếp cho {p.waiting[0]}", acting=True)
        return Reply(self._approved(p, reason, s.role), acting=True)

    def _approved(self, p: Proposal, reason: str, by: str | None = None, human: bool = False) -> str:
        if self.t.agents.human_approval and not human:
            p.status = "waiting_human"
            self.log("HUMAN_APPROVAL_REQUESTED", {"proposal_id": p.id, "text": self.describe(p)}, discussion_id=p.discussion, source=by or p.action.actor)
            return "Các ban đã đồng ý, chờ người dùng duyệt"
        p.status = "approved"
        event = self.log("DECISION_APPROVED", {"proposal_id": p.id, "action_id": p.action.id, "by": by or p.action.actor, "reason": reason, "label": ACTION_LABELS[p.action.type],
                                               "approvals": p.approvals}, discussion_id=p.discussion, source=by or p.action.actor, causation_id=self.refs.get(p.id))
        self.refs[p.id] = event["event_id"]
        verdict = self.commit(p.action)
        if not verdict.ok:
            p.status = "rejected"
            self._qc_rejected(p.id, p.action, verdict)
            self.notify(p.action.actor, f"{p.id} đã được duyệt nhưng QC chặn [{verdict.code}]: {verdict.message}", True, p.discussion)
            return f"QC từ chối [{verdict.code}]: {verdict.message}"
        when = self.t.label(self.engine.now + verdict.lead_s)
        if p.approvals or human:
            self.notify(p.action.actor, f"{p.id} đã được duyệt, có hiệu lực lúc {when}", False, p.discussion)
        return f"Đã được duyệt, có hiệu lực lúc {when}" + (f". Lưu ý: {'; '.join(verdict.warnings)}" if verdict.warnings else "")

    def _reject(self, p: Proposal, by: str, reason: str, wake: bool = True) -> None:
        p.status = "rejected"
        self.refused[f"{p.action.type}:{json.dumps(p.action.params, sort_keys=True)}"] = reason
        self.log("DECISION_REJECTED", {"proposal_id": p.id, "action_id": p.action.id, "by": by, "reason": reason, "label": ACTION_LABELS[p.action.type]},
                 discussion_id=p.discussion, source=by, causation_id=self.refs.get(p.id))
        self.notify(p.action.actor, f"{p.id} bị {by} từ chối: {reason}. Đề xuất cách khác nếu vẫn cần", wake, p.discussion)

    def _qc_rejected(self, pid: str, action: Action, verdict: Any) -> None:
        self.blocked.add(f"{action.type}:{json.dumps(action.params, sort_keys=True)}")
        self.log("QC_REJECTED", {"proposal_id": pid, "action_id": action.id, "type": action.type, "label": ACTION_LABELS[action.type], "actor": action.actor, "params": action.params,
                                 "code": verdict.code, "message": verdict.message}, source="qc", causation_id=self.refs.get(pid))

    def human_decision(self, pid: str, approve: bool, reason: str) -> None:
        p = self.proposals.get(pid)
        if p is None:
            raise KeyError(pid)
        if p.status != "waiting_human":
            raise ValueError("Đề xuất không còn chờ duyệt")
        if approve:
            self._approved(p, reason or "Người dùng đồng ý", "human", human=True)
        else:
            self._reject(p, "human", reason or "Người dùng không đồng ý")
        self.human_signal.set()

    # ---- Chaos --------------------------------------------------------------------------------------
    def chaos_summary(self) -> str:
        t, e = self.t, self.engine
        used = "; ".join(f"{t.label(s['at'])} {s['title']}" for s in self.scenarios) or "chưa có"
        crew = "; ".join(f"{k}: {', '.join(x.staff for x in e.assignments if x.activity == k and x.end > e.now) or 'không có'}" for k in e.acts)
        speakers = ", ".join(k for k, a in e.acts.items() if a.spec.has_speaker)
        return "\n\n".join(p for p in [
            f"Bây giờ là {t.label(e.now)}. Ngày sự kiện mở {t.open}–{t.close}.", self.view.schedule(), f"Người trực: {crew}", f"Phiên có người dẫn chính: {speakers or 'không có'}",
            self.view.stations(), self.view.venues(), self.view.equipment(), self.view.budget(), self.view.promotion(),
            f"Kịch bản bạn đã đặt ({len(self.scenarios)}/{t.chaos.max_scenarios}): {used}",
            "Hiệu ứng (target): mark_staff_absent (mã người), disable_equipment (mã thiết bị), reduce_capacity cần amount là sức chứa mới (mã địa điểm), close_venue (mã địa điểm), "
            "speaker_absent (mã phiên), delay_activity cần duration_min (mã hoạt động), increase_cost cần amount (mã hạng mục chi), decrease_budget cần amount (target=budget), "
            "arrival_surge hoặc delay_arrivals cần duration_min (target=all), reduce_stock cần amount (mã hoạt động phát đồ). Đặt duration_min cho sự cố tạm thời.",
        ] if p)

    def propose_scenario(self, s: Session, a: ScenarioArgs, call: str) -> Reply:
        t, sid = self.t, self.next_id("scn")
        body = a.model_dump(exclude_none=True)
        self.log("SCENARIO_PROPOSED", {"scenario": sid, **body}, **s.meta(tool_call_id=call))
        at = t.sim(a.day, a.time)
        known = {*self.engine.acts, *self.engine.venues, *self.engine.gear, *self.engine.staff_names, *self.engine.items, *self.engine.incidents, *EventTemplate.model_fields, *(x.power_source for x in self.t.equipment if x.power_source)}
        problem = None
        if len(self.scenarios) >= t.chaos.max_scenarios:
            problem = f"Đã đủ {t.chaos.max_scenarios} kịch bản"
        elif len(a.effects) > t.chaos.max_effects:
            problem = f"Tối đa {t.chaos.max_effects} hiệu ứng"
        elif at <= self.engine.now:
            problem = f"Thời điểm đã qua, bây giờ là {t.label(self.engine.now)}"
        elif at >= self.engine.close_s:
            problem = "Thời điểm sau giờ đóng cửa"
        elif any(abs(at - x["at"]) < t.chaos.min_gap_min * 60 for x in self.scenarios):
            problem = f"Phải cách kịch bản khác ít nhất {t.chaos.min_gap_min} phút"
        elif a.only_if_running and a.only_if_running not in self.engine.acts:
            problem = f"Không có hoạt động '{a.only_if_running}'"
        elif missing := [x for x in a.evidence_ids if x not in known]:
            problem = f"Bằng chứng không có thật: {', '.join(missing)}"
        else:
            broken = [self.engine.gear[x.target] for x in a.effects if x.type == "disable_equipment" and x.target in self.engine.gear]
            if len(broken) > 1 and (broken[0].power_source is None or len({g.power_source for g in broken}) > 1):
                problem = "Hai thiết bị không dùng chung nguồn điện nên không thể cùng hỏng vì một nguyên nhân"
            for effect in a.effects:
                problem = problem or self.engine.effect_problem(effect, at)
        if problem:
            self.log("SCENARIO_REJECTED", {"scenario": sid, "reason": problem}, **s.meta())
            return Reply(f"Từ chối: {problem}", ok=False)
        self.scenarios.append({"id": sid, "title": a.title, "reason": a.reason, "at": at, "day": a.day, "time": a.time, "effects": [x.model_dump(exclude_none=True) for x in a.effects],
                               "only_if_running": a.only_if_running, "evidence_ids": a.evidence_ids})
        self.log("SCENARIO_SCHEDULED", {"scenario": sid, "at": at}, **s.meta())
        self.engine.schedule_incident(sid, a.title, "chaos", at, a.effects, a.only_if_running, sid)
        return Reply(f"Đã đặt lịch {sid} lúc {t.label(at)}", acting=True)

    def no_scenario(self, s: Session, reason: str) -> Reply:
        self.log("SCENARIO_REJECTED", {"scenario": None, "no_scenario": True, "reason": reason}, **s.meta())
        return Reply("Đã ghi nhận", acting=True)

    def note_risk(self, s: Session, title: str, reason: str) -> Reply:
        if any(r["title"] == title for r in self.unmodelled) or len(self.unmodelled) >= 8:
            return Reply("Đã ghi rồi hoặc đã đủ số lượng", ok=False)
        self.unmodelled.append({"title": title, "reason": reason})
        return Reply("Đã ghi vào báo cáo")

    async def wake_chaos(self, why: str) -> None:
        if self.t.chaos.mode != "adaptive" or self.chaos_wakes >= self.t.chaos.max_scenarios + 1 or len(self.scenarios) >= self.t.chaos.max_scenarios or self.out_of_calls:
            return
        self.chaos_wakes += 1
        self.notify("chaos", f"{why}\n\n{self.chaos_summary()}")
        await self.drain(1)

    # ---- dựng ngữ cảnh ---------------------------------------------------------------------------------
    def observation(self, s: Session, items: list[dict[str, Any]]) -> str:
        news = "\n".join(f"- {i['text']}" for i in items) or "- Không có tin mới"
        if s.role in ("bootstrap", "chaos"):
            return news[2:] if len(items) == 1 else news
        t = self.t
        others = ", ".join(f"{d.id} ({d.name}: {', '.join(t.capabilities_of(d.id)) or 'tư vấn'})" for d in t.departments if d.id != s.role)
        parts = [f"Bây giờ là {t.label(self.engine.now)} (D0 là ngày sự kiện, mở {t.open}–{t.close}).", f"Các ban khác (mã, quyền): {others}", self.view.for_role(s.role)]
        open_incidents = [f"- {i.id}: {i.title} (từ {t.label(i.opened)})" + (f", {i.detail}" if i.detail else "") for i in self.engine.incidents.values() if i.status == "open"]
        if open_incidents:
            parts.append("Sự cố đang mở:\n" + "\n".join(open_incidents[-8:]))
        fresh = {i["message"] for i in items if i["message"]}
        thread = [self.messages[m] for m in self.discussions.get(s.discussion or "", {}).get("messages", []) if m not in fresh][-8:]
        if thread:
            parts.append("Đã nói trong cuộc trao đổi này:\n" + "\n".join(f"- [{m['id']}] {m['sender']} → {m['recipient']} {m['kind']}: {m['content']}" for m in thread))
        mine = [f"- {x['id']}: {x['goal']}" for x in self.tasks.values() if x["department"] == s.role and x["status"] != "DONE"]
        if mine and self.phase == "PLANNING":  # việc chuẩn bị ghi theo tình hình lúc đó, tới ngày sự kiện là số liệu cũ
            parts.append("Việc của bạn chưa xong:\n" + "\n".join(mine[-4:]))
        parts.append("MỚI, cần bạn xử lý ngay:\n" + news)
        return "\n\n".join(parts)

    # ---- các giai đoạn ------------------------------------------------------------------------------------
    async def execute(self) -> None:
        try:
            await self._bootstrap()
            await self._plan()
            await self._simulate()
            await self._report()
        except Stopped:
            self._close("STOPPED", "RUN_STOPPED", {"reason": "Người dùng dừng"})
        except RunFailure as error:
            if error.event != "RUN_FAILED":
                self.log(error.event, {"reason": str(error)})
            self._close("FAILED", "RUN_FAILED", {"reason": str(error)})
        except asyncio.CancelledError:
            self._close("FAILED", "RUN_FAILED", {"reason": "Máy chủ tắt giữa chừng"})
            raise
        except Exception as error:  # noqa: BLE001
            self._close("FAILED", "RUN_FAILED", {"reason": f"Lỗi hệ thống: {type(error).__name__}: {error}"[:300]})
            raise

    def _close(self, status: str, event: str, payload: dict[str, Any]) -> None:
        self.status = status
        if not self.journal.closed:
            with self.db.transaction():  # trạng thái và dòng nhật ký cuối phải cùng có hoặc cùng không
                self.db.set_run(self.id, status=status, finished_at=now(), state=json.dumps({**self.snapshot(), "as_of_seq": self.journal.seq + 1}, ensure_ascii=False))
                self.log(event, {"status": status, **payload})

    async def _bootstrap(self) -> None:
        self.log("RUN_CREATED", {"name": self.t.name, "template": self.t.id, "seed": self.t.seed, "model": self.model, "chaos_mode": self.t.chaos.mode,
                                 "roles": self.roles(), "parent_run": self.parent_run, "max_calls": self.t.agents.max_calls})
        root = self._new_session("bootstrap", "Khởi tạo", prompts.ROOT, None)
        self.log("ROOT_STARTED", {"session_id": root.id, "expected": len(self.roles())}, session_id=root.id)
        for attempt in range(3):
            missing = {r: n for r, n in self.roles().items() if r not in self.sessions}
            if not missing:
                break
            listing = "\n".join(f"- {r}: {n}. {next((d.mission for d in self.t.departments if d.id == r), 'Tìm điểm yếu của kế hoạch và đặt tình huống bất ngờ.')}" for r, n in missing.items())
            self.notify("bootstrap", f"Sự kiện: {self.t.name}. {self.t.description}\nVai trò cần tạo:\n{listing}")
            await self.drain(1)
        missing = [r for r in self.roles() if r not in self.sessions]
        if missing:
            raise RunFailure(f"Không tạo đủ đội, còn thiếu: {', '.join(missing)}", "BOOTSTRAP_FAILED")
        self.log("TEAM_READY", {"sessions": len(self.sessions) - 1})
        self.set_status("RUNNING")

    async def _plan(self) -> None:
        a, warnings = self.t.audience, lint_plan(self.t)
        notes = "\n".join(f"- {w['text']}" for w in warnings if w["level"] != "info") or "- Không có"
        self.notify("director", f"Bắt đầu lập kế hoạch cho {self.t.name}. {self.t.description} Mục tiêu {a.target} khách.\n"
                                f"Cảnh báo tự động trên bản kế hoạch:\n{notes}\nHãy giao 2–4 việc quan trọng nhất cho các ban bằng assign_task. "
                                "Mỗi việc phải dẫn tới một thay đổi cụ thể trong kế hoạch (thêm quầy, thêm người, đổi giờ, quảng bá, đặt thêm đồ...) và làm được bằng công cụ của ban nhận. "
                                "Việc nào cần số liệu của ban khác thì điền ask_department.")
        limit = self.t.agents.max_turns_per_discussion + 6
        await self.drain(limit)
        if not self.peer_confirmed and not self.out_of_calls:
            asked = [m for m in self.messages.values() if m["kind"] == "REQUEST" and m["id"] not in self.answered and "director" not in (m["sender"], m["recipient"])]
            if asked:
                m = asked[-1]
                self.notify(m["recipient"], f"Tin [{m['id']}] REQUEST từ {m['sender']} chưa được trả lời: {m['content']} Dùng send_message kind=RESPONSE reply_to={m['id']}.", True, m["discussion"])
            else:
                hr, ops = self.t.owner("staffing"), self.t.owner("operations")
                did = self.open_discussion("Rà soát nhân lực cho điểm đông khách nhất")
                self.notify(ops, f"Bạn cần biết ai có thể tăng cường cho điểm đông khách nhất. Gửi câu hỏi cụ thể cho {hr} bằng send_message kind=REQUEST.", True, did)
            await self.drain(limit)
        if not self.peer_confirmed:
            raise RunFailure("Các ban chưa trao đổi trực tiếp được với nhau trong giới hạn cho phép", "BOOTSTRAP_FAILED")
        for did in list(self.discussions):
            self.close_discussion(did, "Đã chốt phần chuẩn bị")
        self.db.set_run(self.id, plan=json.dumps({"schedule": {k: {"start": x.start, "end": x.end, "venue": x.venue} for k, x in self.engine.acts.items()},
                                                            "assignments": [[x.staff, x.activity, x.start, x.end] for x in self.engine.assignments], "budget": self.engine.budget_view()}, ensure_ascii=False))
        self.log("PLAN_APPROVED", {"tasks": len(self.tasks), "done": sum(x["status"] == "DONE" for x in self.tasks.values())})
        self.set_phase("PREPARATION")
        await self.wake_chaos("Kế hoạch vừa được chốt. Hãy đặt một tình huống đánh vào điểm yếu nhất.")

    async def _simulate(self) -> None:
        readiness, day = (self.t.prep_days - 1) * DAY, self.t.d0 - 3600
        e = self.engine
        while not e.finished:
            await self.checkpoint()
            upcoming = e.next_time()
            if upcoming is None:
                break
            if self.phase == "PREPARATION" and upcoming >= readiness:
                self.set_phase("READINESS")
                await self.wake_chaos("Ban tổ chức vừa kiểm tra xong ngày cuối trước sự kiện. Tìm tình huống khác loại đã dùng, ưu tiên ngày D0.")
                continue
            if self.phase == "READINESS" and upcoming >= day:
                self.set_phase("EVENT_DAY")
            rows = self.flush_engine(e.step())
            incidents = [r for r in rows if r["event_type"] == "INCIDENT_TRIGGERED"]
            if incidents:
                await self._respond(incidents)
            if self.steps_allowed:
                self.steps_allowed -= 1
            if self.phase == "EVENT_DAY":
                finished = [r for r in rows if r["event_type"] in ("INCIDENT_RESOLVED", "INCIDENT_UNRESOLVED")
                            and e.incidents[r["payload"]["incident"]].origin == "chaos"]
                if finished and e.now < e.close_s - 3600:
                    await self.wake_chaos("Một sự cố bạn gây ra vừa khép lại. Xem nguồn lực đã thay đổi thế nào rồi quyết định có đặt tình huống khác loại không.")
                if self.pace_s and any(r["event_type"] == "WORLD_STATE_UPDATED" for r in rows):
                    await asyncio.sleep(self.pace_s)
            else:
                await asyncio.sleep(0)

    async def _respond(self, incidents: list[dict[str, Any]]) -> None:
        opened = []
        for row in incidents:
            p = row["payload"]
            inc = self.engine.incidents[p["incident"]]
            if inc.status != "open":
                continue
            key = (p["type"], p["target"])
            self.handled[key] = self.handled.get(key, 0) + 1
            wake = self.handled[key] <= 2 and not self.out_of_calls
            did = self.open_discussion(p["title"], inc.id)
            opened.append((did, inc.id))
            lead, *rest = p["notify"]
            affected = f" Hoạt động liên quan: {', '.join(a for a in self._touched(p['type'], p['target'])) or 'không có'}."
            text = f"SỰ CỐ {inc.id} [{p['type']}] {p['title']} (mã đối tượng: {p['target']}).{' ' + p['detail'] + '.' if p.get('detail') else ''}{affected}"
            self.notify(lead, text + f" Bạn chủ trì xử lý. Thiếu thông tin thì hỏi ban giữ nó, đủ rồi thì gọi propose_* phù hợp. Nếu công cụ cần thiết thuộc ban khác, gửi REQUEST cho ban đó làm."
                              + (" Người này còn các ca ở những hoạt động trên: gọi propose_shift cho từng hoạt động, có thể nhiều lệnh trong một lượt." if p["type"] == "staff_absent" else ""), wake, did)
            for role in rest:
                self.notify(role, text + f" Ban {lead} chủ trì.", False, did)
        if not opened:
            return
        settled = await self.drain(self.t.agents.max_turns_per_discussion)
        for did, iid in opened:
            acted = any(p.discussion == did and p.status == "approved" for p in self.proposals.values())
            if self.out_of_calls and not self.discussions[did]["messages"]:
                outcome = "Không có AI xử lý vì đã hết số lần gọi"
            else:
                outcome = "Đã chốt phương án" if acted else "Không có phương án nào được chốt" + ("" if settled else ", hết lượt bàn")
            self.close_discussion(did, outcome)

    def _touched(self, kind: str, target: str) -> list[str]:
        e = self.engine
        live = {k: a for k, a in e.acts.items() if a.status not in ("done", "cancelled")}
        if target in live:
            return [target]
        return [k for k, a in live.items() if target in a.spec.equipment or a.venue == target or any(x.staff == target and x.activity == k and x.end > e.now for x in e.assignments)]

    def submit_report(self, s: Session, a: ReportArgs) -> Reply:
        if not self.reporting:
            return Reply("Chưa đến lúc viết báo cáo", ok=False)
        known = {*self.engine.incidents, *self.proposals, *(p.action.id for p in self.proposals.values()), *self.engine.acts, *summarize(self.engine), "risks", "findings"}
        body = a.model_dump()
        unknown = sorted({x for part in (body["insights"], body["recommendations"]) for i in part for x in i["evidence_ids"]} - known)
        if unknown:
            return Reply(f"Bằng chứng không có thật: {', '.join(unknown)}. Chỉ dùng mã có trong dữ liệu", ok=False)
        self.insight = body
        self.log("INSIGHT_SUBMITTED", {"headline": body["headline"], "insights": len(body["insights"])}, **s.meta())
        return Reply("Đã nhận báo cáo", acting=True)

    async def _report(self) -> None:
        from campus.reporting.report import build, brief_for_agent

        self.set_phase("POST_EVENT")
        self.reporting = True
        self.out_of_calls = False
        data = await asyncio.to_thread(build, self)
        role = self.t.owner("analytics")
        self.sessions[role].discussion = None
        self.sessions[role].inbox.clear()
        for _ in range(2):
            self.notify(role, "Sự kiện đã kết thúc. Gọi submit_report với kết luận, nhận định và khuyến nghị sửa kế hoạch, mỗi ý gắn evidence_ids lấy từ dữ liệu dưới đây. "
                              "Người đọc là ban tổ chức, không rành kỹ thuật: câu ngắn, dễ hiểu, giọng chuyên nghiệp, không dùng từ lóng, không dùng mã như inc-001 hay p95 trong câu chữ. story kể 3 đến 5 câu theo thứ tự thời gian. Đừng nhắc lại số liệu đã có ở bảng: insights phải là điều ban tổ chức chưa biết, ưu tiên nối phát hiện từ các phép thử với chuyện đã xảy ra trong lần chạy; khi dùng phép thử thì ghi evidence_ids là findings. Mỗi khuyến nghị: text là một việc làm được ngay (ai, làm gì, bao nhiêu), why là chuyện đã xảy ra khiến phải làm việc đó. Trước khi viết việc A làm phiên B trễ hoặc hủy, đối chiếu mục lịch thật: phiên nào trễ 0 phút thì không được nói là bị trễ. Nếu có mục ảnh hưởng dây chuyền thì phải nhắc tới. Không khẳng định nguyên nhân nếu dữ liệu chỉ cho thấy hai việc cùng xảy ra.\n" + brief_for_agent(data))
            await self.drain(1)
            if self.insight:
                break
        data["insight"] = self.insight
        data["agents"] = self.agent_stats()
        self.db.save_report(self.id, data)
        self._close("FINISHED", "RUN_FINISHED", {"on_plan": data["result"]["on_plan"], "report": f"/api/runs/{self.id}/report"})

    # ---- ảnh chụp trạng thái -----------------------------------------------------------------------------------
    def agent_stats(self) -> dict[str, Any]:
        kinds: dict[str, int] = {}
        for m in self.messages.values():
            kinds[m["kind"]] = kinds.get(m["kind"], 0) + 1
        events = self.journal.events
        return {"calls": self.calls, "max_calls": self.t.agents.max_calls, "input_tokens": self.tokens_in, "output_tokens": self.tokens_out, "messages": len(self.messages), "message_kinds": kinds,
                "proposals": len({e["payload"]["proposal_id"] for e in events if e["event_type"] == "PROPOSAL_SUBMITTED"}), "qc_rejected": sum(e["event_type"] == "QC_REJECTED" for e in events),
                "actions_applied": sum(e["event_type"] == "ACTION_APPLIED" for e in events), "agent_failures": sum(e["event_type"] == "AGENT_FAILED" for e in events),
                "ran_out_of_calls": any("hết số lần gọi" in str(e["payload"].get("outcome", "")) for e in events), "wall_seconds": round(time.time() - self.started_at)}

    def share_done(self, clock_share: float) -> float:
        """Đã đi được bao nhiêu phần. Các mốc lấy từ thời gian đo ở những lần chạy thật: nửa đầu ngày sự kiện tốn lượt AI nhất."""
        if self.phase == "POST_EVENT":
            return 0.95
        done = (self.engine.now - self.t.d0) / max(1, tod(self.t.close) - tod(self.t.open))
        if done < 0:
            return min(0.16, clock_share)
        marks = [(0.0, 0.2), (0.25, 0.6), (0.5, 0.67), (0.75, 0.88), (1.0, 0.94)]
        for (x0, y0), (x1, y1) in zip(marks, marks[1:]):
            if done <= x1:
                return y0 + (y1 - y0) * (done - x0) / (x1 - x0)
        return 0.94

    def snapshot(self) -> dict[str, Any]:
        return {"run_id": self.id, "name": self.t.name, "status": self.status, "phase": self.phase, "sim_s": self.engine.now, "sim_label": self.t.label(self.engine.now), "as_of_seq": self.journal.seq,
                "world_version": self.engine.world_version, "calls": self.calls, "world": self.engine.world_view(), "peer_exchange": self.peer_confirmed,
                "agents": [{"role": s.role, "name": s.name, "session_id": s.id, "running": s.running, "turns": s.turns} for r, s in self.sessions.items() if r != "bootstrap"]}
