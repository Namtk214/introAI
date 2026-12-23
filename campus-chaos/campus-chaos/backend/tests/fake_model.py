"""Model giả CHỈ dùng trong test: phản ứng theo quy tắc đơn giản, không phải bằng chứng agent hoạt động."""
from __future__ import annotations

import asyncio
import re

from openharness.api.client import ApiMessageCompleteEvent
from openharness.api.usage import UsageSnapshot
from openharness.engine.messages import ConversationMessage, TextBlock, ToolUseBlock

from campus.runtime.run import SessionMeter


class FakeClient:
    def __init__(self, run, session, log=None, delay=0.0, mute=False):
        self.run, self.s, self.log, self.delay, self.mute = run, session, log, delay, mute
        self.meter = SessionMeter(run, session)

    async def stream_message(self, request):
        invocation = self.meter.begin()
        if self.log is not None:
            self.log.append((self.s.role, request.system_prompt, request.messages[0].text))
        await asyncio.sleep(self.delay)
        calls = self.brain(request) if len(request.messages) == 1 else [("finish_turn", {})] if self.s.role not in ("bootstrap", "chaos") else []
        self.meter.end(invocation, True, UsageSnapshot(input_tokens=10, output_tokens=5), request.model, None)
        content = [ToolUseBlock(name=n, input=a) for n, a in calls] or [TextBlock(text="xong")]
        yield ApiMessageCompleteEvent(ConversationMessage(role="assistant", content=content), UsageSnapshot(), "stop")

    def brain(self, request):
        text, role = request.messages[0].text, self.s.role
        if role == "bootstrap":
            return [("spawn_session", {"role": r, "objective": f"Mục tiêu {r}"}) for r in re.findall(r"^- (\w+):", text, re.M)]
        if self.mute:
            return []
        if role == "chaos":
            staff = next(x.staff for x in self.run.engine.assignments if not any(e["target"] == x.staff for s in self.run.scenarios for e in s["effects"]))
            act = next(x.activity for x in self.run.engine.assignments if x.staff == staff)
            minute = 5 + 45 * len(self.run.scenarios)
            hour, start = divmod(int(self.run.t.open[:2]) * 60 + minute, 60)
            return [("propose_scenario", {"title": "Bí mật: một người vắng", "reason": "Không có người thay sẵn", "evidence_ids": [act], "day": 0, "time": f"{hour:02d}:{start:02d}",
                                          "effects": [{"type": "mark_staff_absent", "target": staff}]}),
                    ("note_unmodelled_risk", {"title": "Mất thẻ đeo", "reason": "Hệ thống không theo dõi thẻ"})]
        fresh = text.split("MỚI, cần bạn xử lý ngay:")[-1]
        out = []
        if "submit_report" in fresh:
            return [("submit_report", {"headline": "Kế hoạch ổn nhưng mỏng người", "insights": [{"text": "Hàng chờ là điểm yếu", "evidence_ids": ["wait_p95_s"]}],
                                       "recommendations": [{"text": "Thêm một người dự phòng", "evidence_ids": ["max_queue"]}]})]
        if "Bắt đầu lập kế hoạch" in fresh:
            return [("assign_task", {"department": "logistics", "goal": "Rà soát năng lực cổng vào", "ask_department": "hr"})]
        out += [("review_proposal", {"proposal_id": p, "decision": "approve", "reason": "Hợp lý"}) for p in re.findall(r"CHỜ BẠN DUYỆT (prop-\d+)", fresh)]
        for mid, sender in re.findall(r"\[(msg-\d+)\] REQUEST từ (\w+)", fresh):
            out.append(("send_message", {"recipient": sender, "kind": "RESPONSE", "reply_to": mid, "content": f"Đã kiểm tra, trả lời cho {mid}."}))
        for tid, ask in re.findall(r"\[(task-\d+)\].*?Hãy hỏi ban (\w+)", fresh):
            out.append(("send_message", {"recipient": ask, "kind": "REQUEST", "content": f"Ai có thể hỗ trợ cho {tid}?"}))
        if " RESPONSE từ " in fresh:
            out.append(("finish_turn", {"summary": "Đã có câu trả lời", "done_task_ids": re.findall(r"^- (task-\d+):", text, re.M)}))
        e = self.run.engine
        for iid, kind, target in re.findall(r"SỰ CỐ (inc-\d+) \[(\w+)\].*?mã đối tượng: (\w+)", fresh):
            if role == "hr" and kind in ("staff_absent", "staff_shortage"):
                act = target if target in e.acts else next((x.activity for x in e.assignments if x.staff == target and x.end > e.now), None)
                free = e.free_staff(e.now, e.acts[act].end, e.acts[act].spec.skill) if act else []
                if free:
                    out.append(("propose_shift", {"activity_id": act, "staff_id": free[0], "reason": "Thay người vắng"}))
            if role == "logistics" and kind == "queue_overload":
                free = e.free_staff(e.now, e.acts[target].end, e.acts[target].spec.skill)
                if free:
                    out.append(("propose_open_desk", {"activity_id": target, "staff_id": free[0], "reason": "Hàng quá dài"}))
        return out or [("finish_turn", {})]


def fake_factory(log=None, delay=0.0, mute=False):
    return lambda run, session: FakeClient(run, session, log, delay, mute)
