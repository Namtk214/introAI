"""Công cụ của từng phiên. Danh tính người gọi luôn lấy từ phiên, không lấy từ tham số của model."""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Annotated, Any, Awaitable, Callable, Literal

from openharness.tools.base import BaseTool, ToolExecutionContext, ToolRegistry, ToolResult
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, ValidationInfo

from campus.domain.template import Effect

if TYPE_CHECKING:
    from campus.runtime.run import Run, Session


class Args(BaseModel):
    model_config = ConfigDict(extra="ignore")


def _clip(value: Any, info: ValidationInfo) -> Any:
    """AI viết dài quá thì cắt bớt, đỡ mất cả một lượt gọi chỉ vì độ dài."""
    limit = LIMITS.get(info.field_name or "", 0)
    return value[: limit - 1] + "…" if isinstance(value, str) and limit and len(value) > limit else value


LIMITS = {"objective": 400, "content": 900, "summary": 300, "goal": 400, "reason": 400, "text": 500, "headline": 300, "title": 120, "gist": 120, "story": 900, "why": 300}
Clipped = Annotated[str, BeforeValidator(_clip)]
Evidence = Annotated[list[str], BeforeValidator(lambda v: v[:6] if isinstance(v, list) else v)]


@dataclass
class Reply:
    text: str
    ok: bool = True
    acting: bool = False  # hành động đã xong, có thể kết thúc lượt


Handler = Callable[["Run", "Session", Any, str], Reply | Awaitable[Reply]]


class AppTool(BaseTool):
    def __init__(self, run: "Run", session: "Session", name: str, description: str, model: type[BaseModel], handler: Handler) -> None:
        self.run, self.session, self.handler = run, session, handler
        self.name, self.description, self.input_model = name, description, model

    async def execute(self, arguments: BaseModel, context: ToolExecutionContext) -> ToolResult:
        call_id = self.run.next_id("call")
        meta = self.session.meta(tool_call_id=call_id)
        self.run.log("TOOL_CALLED", {"tool": self.name, "arguments": arguments.model_dump(exclude_none=True)}, **meta)
        reply = self.handler(self.run, self.session, arguments, call_id)
        if not isinstance(reply, Reply):
            reply = await reply
        self.run.log("TOOL_RESULT", {"tool": self.name, "ok": reply.ok, "result": reply.text[:600]}, **meta)
        if reply.acting and reply.ok:
            self.session.turn_done = True
        return ToolResult(output=reply.text, is_error=not reply.ok, metadata={"tool_call_id": call_id})


# ---- tham số ---------------------------------------------------------------------------
class SpawnArgs(Args):
    role: str = Field(description="Mã vai trò trong danh sách")
    objective: Clipped = Field(min_length=3, max_length=400)


class MessageArgs(Args):
    recipient: str = Field(description="Mã ban nhận")
    kind: Literal["REQUEST", "RESPONSE", "PROPOSAL", "OBJECTION", "NOTIFICATION"] = Field(description="REQUEST cần trả lời; NOTIFICATION chỉ để báo")
    content: Clipped = Field(min_length=1, max_length=900)
    gist: Clipped = Field("", max_length=120, description="Tóm tắt tin này trong một câu tiếng Việt tối đa 15 từ cho người ngoài đọc hiểu ngay, không dùng mã. Ví dụ: Xin thêm 1 người trực quầy check-in")
    reply_to: str | None = Field(None, description="Mã tin đang trả lời, bắt buộc với RESPONSE")


class FinishArgs(Args):
    summary: Clipped = Field("", max_length=300, description="Một câu về việc đã làm")
    done_task_ids: list[str] = Field(default_factory=list, description="Mã việc đã hoàn thành")


class TaskArgs(Args):
    department: str = Field(description="Mã ban nhận việc")
    goal: Clipped = Field(min_length=5, max_length=400)
    ask_department: str | None = Field(None, description="Mã ban mà ban nhận việc cần hỏi thông tin")


class ReviewArgs(Args):
    proposal_id: str
    decision: Literal["approve", "reject"]
    reason: Clipped = Field(min_length=3, max_length=400)


class Why(Args):
    reason: Clipped = Field(min_length=3, max_length=400, description="Lý do, kèm số liệu")


class DeskArgs(Why):
    activity_id: str
    staff_id: str
    release_current: bool = Field(False, description="true: rút người này khỏi ca đang giữ")


class RoomArgs(Why):
    activity_id: str
    venue_id: str


class StockArgs(Why):
    activity_id: str
    quantity: int = Field(ge=1, le=10000)


class ScheduleArgs(Why):
    activity_id: str
    new_start: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$", description="HH:MM ngày sự kiện")


class ActivityArgs(Why):
    activity_id: str


class RepairArgs(Why):
    equipment_id: str
    use_spare: bool = False


class CampaignArgs(Why):
    budget_vnd: int = Field(ge=1)


class CutArgs(Why):
    item_id: str
    amount_vnd: int = Field(ge=1)


class StaffQuery(Args):
    activity_id: str = Field(description="Hoạt động cần thêm người")


class NoArgs(Args):
    pass


class EventsArgs(Args):
    last: int = Field(30, ge=1, le=60)


class InsightArgs(Args):
    text: Clipped = Field(min_length=5, max_length=500)
    evidence_ids: Evidence = Field(min_length=1, max_length=6, description="Mã sự cố, hành động hoặc tên chỉ số trong dữ liệu")


class AdviceArgs(InsightArgs):
    why: Clipped = Field("", max_length=300, description="Vì sao cần làm, dẫn chuyện đã xảy ra trong lần chạy")


class ReportArgs(Args):
    headline: Clipped = Field(min_length=5, max_length=300, description="Kết luận ngắn nhất về việc kế hoạch có ổn không")
    story: Clipped = Field("", max_length=900, description="Kể lại sự kiện trong 3 đến 5 câu dễ hiểu")
    insights: list[InsightArgs] = Field(min_length=1, max_length=6)
    recommendations: list[AdviceArgs] = Field(min_length=1, max_length=5, description="Việc nên sửa trong kế hoạch rồi chạy lại")


class ScenarioArgs(Args):
    title: Clipped = Field(min_length=3, max_length=120)
    reason: Clipped = Field(min_length=5, max_length=400)
    evidence_ids: Evidence = Field(min_length=1, max_length=6)
    day: int = Field(0, le=0, ge=-60, description="0 là ngày sự kiện, -1 là hôm trước")
    time: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    only_if_running: str | None = Field(None, description="Chỉ xảy ra nếu hoạt động này đang diễn ra")
    effects: list[Effect] = Field(min_length=1, max_length=4)


class RiskArgs(Args):
    title: Clipped = Field(min_length=3, max_length=120)
    reason: Clipped = Field(min_length=5, max_length=400)


class NoScenarioArgs(Args):
    reason: Clipped = Field(min_length=3, max_length=400)


PROPOSALS: dict[str, tuple[str, str, str, type[Why]]] = {
    # tên công cụ: (quyền, loại hành động, mô tả, tham số)
    "propose_shift": ("staffing", "SHIFT_STAFF", "Đề xuất đưa một người vào hoạt động. Dùng thay người vắng hoặc bù chỗ thiếu.", DeskArgs),
    "propose_open_desk": ("operations", "OPEN_DESK", "Đề xuất mở thêm quầy ở nơi đang xếp hàng, cần một người đủ kỹ năng.", DeskArgs),
    "propose_room": ("operations", "MOVE_ROOM", "Đề xuất chuyển một phiên sang địa điểm khác.", RoomArgs),
    "propose_restock": ("operations", "RESTOCK", "Đề xuất đặt thêm đồ phát, tốn tiền và cần thời gian giao.", StockArgs),
    "propose_reschedule": ("program", "RESCHEDULE", "Đề xuất đổi giờ một hoạt động chưa bắt đầu.", ScheduleArgs),
    "propose_cancel": ("program", "CANCEL_ACTIVITY", "Đề xuất hủy một hoạt động. Chỉ dùng khi không còn cách khác.", ActivityArgs),
    "propose_replacement_speaker": ("program", "REPLACE_SPEAKER", "Đề xuất tìm người dẫn thay khi người dẫn chính vắng.", ActivityArgs),
    "propose_campaign": ("promotion", "CAMPAIGN", "Đề xuất chạy quảng bá để tăng đăng ký, chỉ có tác dụng trước D−3.", CampaignArgs),
    "propose_reminder": ("promotion", "REMINDER", "Đề xuất gửi nhắc lịch cho người đã đăng ký, miễn phí, phải trước D−1.", Why),
    "propose_repair": ("technical", "REPAIR", "Đề xuất sửa thiết bị hoặc dùng thiết bị dự phòng.", RepairArgs),
    "propose_budget_cut": ("finance", "CUT_BUDGET", "Đề xuất cắt giảm một hạng mục chi cắt được.", CutArgs),
}


def _proposal(action: str) -> Handler:
    def handle(run: "Run", s: "Session", a: Why, call: str) -> Reply:
        params = a.model_dump(exclude={"reason"}, exclude_none=True)
        return run.submit_proposal(s, action, params, a.reason, call)
    return handle


def registry_for(run: "Run", session: "Session") -> ToolRegistry:
    registry = ToolRegistry()

    def add(name: str, description: str, model: type[BaseModel], handler: Handler) -> None:
        registry.register(AppTool(run, session, name, description, model, handler))

    if session.role == "bootstrap":
        add("spawn_session", "Tạo phiên làm việc cho một vai trò.", SpawnArgs, lambda r, s, a, c: r.spawn(s, a.role, a.objective, c))
        return registry
    if session.role == "chaos":
        add("read_world_summary", "Đọc lại tình hình và kế hoạch hiện tại.", NoArgs, lambda r, s, a, c: Reply(r.chaos_summary()))
        add("propose_scenario", "Đề xuất một tình huống bất ngờ.", ScenarioArgs, lambda r, s, a, c: r.propose_scenario(s, a, c))
        add("no_scenario", "Không có tình huống nào hợp lý lúc này.", NoScenarioArgs, lambda r, s, a, c: r.no_scenario(s, a.reason))
        add("note_unmodelled_risk", "Ghi một rủi ro hệ thống không mô phỏng được.", RiskArgs, lambda r, s, a, c: r.note_risk(s, a.title, a.reason))
        return registry

    add("send_message", "Nhắn cho một ban khác.", MessageArgs, lambda r, s, a, c: r.send_message(s, a.recipient, a.kind, a.content, a.reply_to, c, a.gist))
    add("finish_turn", "Kết thúc lượt khi không còn gì cần làm ngay.", FinishArgs, lambda r, s, a, c: r.finish_turn(s, a.summary, a.done_task_ids))
    owned = set(run.t.capabilities_of(session.role))
    if "leadership" in owned:
        add("assign_task", "Giao việc cho một ban.", TaskArgs, lambda r, s, a, c: r.assign_task(s, a.department, a.goal, a.ask_department))
    if owned & {"leadership", "finance"}:
        add("review_proposal", "Duyệt hoặc từ chối đề xuất đang chờ bạn.", ReviewArgs, lambda r, s, a, c: r.review(s, a.proposal_id, a.decision, a.reason))
    if "staffing" in owned:
        add("get_available_staff", "Xem ai rảnh và đủ kỹ năng cho một hoạt động.", StaffQuery, lambda r, s, a, c: r.available_staff(a.activity_id))
    if owned & {"operations", "experience"}:
        add("get_queue_stats", "Xem hàng chờ, quầy và đồ phát.", NoArgs, lambda r, s, a, c: Reply(r.view.stations() or "Không có quầy nào"))
    if "technical" in owned:
        add("check_equipment", "Xem tình trạng thiết bị, đồ dự phòng, thời gian sửa.", NoArgs, lambda r, s, a, c: Reply(r.view.equipment() or "Không có thiết bị"))
    if "analytics" in owned:
        add("read_metrics", "Đọc chỉ số tới lúc này.", NoArgs, lambda r, s, a, c: Reply(r.view.metrics()))
        add("read_events", "Đọc các diễn biến gần đây.", EventsArgs, lambda r, s, a, c: Reply(r.view.recent(a.last)))
        add("submit_report", "Nộp nhận định cuối. Chỉ dùng khi được yêu cầu viết báo cáo.", ReportArgs, lambda r, s, a, c: r.submit_report(s, a))
    for name, (capability, action, description, model) in PROPOSALS.items():
        if capability in owned:
            add(name, description, model, _proposal(action))
    return registry
