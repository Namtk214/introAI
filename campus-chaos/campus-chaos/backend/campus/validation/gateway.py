"""QC: mọi thay đổi do ban tổ chức đề xuất phải qua đây. Lời từ chối luôn có mã lỗi và lý do."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from campus.domain.template import DAY, tod
from campus.simulation.engine import Assignment, Desk, Engine

ACTION_LABELS = {
    "OPEN_DESK": "Mở thêm quầy", "SHIFT_STAFF": "Điều nhân sự", "MOVE_ROOM": "Đổi địa điểm", "RESTOCK": "Đặt thêm đồ",
    "RESCHEDULE": "Đổi giờ", "CANCEL_ACTIVITY": "Hủy hoạt động", "REPLACE_SPEAKER": "Tìm người thay thế",
    "REPAIR": "Khắc phục thiết bị", "CAMPAIGN": "Chạy quảng bá", "REMINDER": "Gửi nhắc lịch", "CUT_BUDGET": "Cắt giảm hạng mục",
}


@dataclass
class Action:
    id: str
    type: str
    actor: str
    params: dict[str, Any]
    cost: int = 0
    lead_s: int = 0
    committed: bool = False
    incident: str | None = None


@dataclass
class Verdict:
    ok: bool
    code: str = "OK"
    message: str = ""
    cost: int = 0
    lead_s: int = 0
    warnings: list[str] = field(default_factory=list)


def no(code: str, message: str) -> Verdict:
    return Verdict(False, code, message)


def _window(e: Engine, act_id: str, lead: int = 0) -> tuple[int, int]:
    act = e.acts[act_id]
    return max(e.now + lead, act.start), act.end


def _person(e: Engine, staff: str, act_id: str, release: bool) -> Verdict | None:
    if staff not in e.absent:
        return no("UNKNOWN_STAFF", f"Không có nhân sự '{staff}'")
    if e.absent[staff]:
        return no("STAFF_ABSENT", f"{e.staff_names[staff]} đang vắng mặt")
    skill = e.acts[act_id].spec.skill
    if skill and skill not in e.skills[staff]:
        return no("SKILL_MISMATCH", f"{e.staff_names[staff]} không có kỹ năng '{skill}'")
    start, end = _window(e, act_id)
    if any(x.staff == staff and x.activity == act_id and x.end > e.now for x in e.assignments):
        return no("ALREADY_ASSIGNED", f"{e.staff_names[staff]} đã ở {e.acts[act_id].spec.name}")
    busy = e.busy(staff, start, end)
    if busy and not release:
        return no("STAFF_BUSY", f"{e.staff_names[staff]} đang có ca ở {e.acts[busy].spec.name}. Chọn người rảnh, hoặc đặt release_current=true nếu chấp nhận để ca đó thiếu người")
    return None


def _desk_limit(e: Engine, act: Any) -> Verdict | None:
    """Mỗi người ở quầy cần một quầy; người đang trên đường tới cũng tính."""
    if not act.spec.is_station:
        return None
    coming = {x.staff for x in e.assignments if x.activity == act.spec.id and x.end > e.now and not e.absent[x.staff]}
    return no("NO_DESK", f"{act.spec.name} đã kín {len(coming)}/{act.spec.max_desks} quầy ({', '.join(sorted(coming))}), không cần thêm người") if len(coming) >= act.spec.max_desks else None


def check(e: Engine, a: Action) -> Verdict:
    p = a.params
    act = e.acts.get(p.get("activity_id", ""))
    if "activity_id" in p:
        if act is None:
            return no("UNKNOWN_ACTIVITY", f"Không có hoạt động '{p['activity_id']}'")
        if act.status in ("done", "cancelled"):
            return no("ACTIVITY_OVER", f"{act.spec.name} đã kết thúc")
    cost, lead, warnings = 0, 0, []

    if a.type == "OPEN_DESK":
        if not act.spec.is_station:
            return no("NOT_A_STATION", f"{act.spec.name} không có quầy phục vụ")
        problem = _person(e, p["staff_id"], act.spec.id, p.get("release_current", False))
        if problem:
            return problem
        full = _desk_limit(e, act)
        if full:
            return full
        lead = act.spec.setup_seconds
        if e.now + lead >= act.end:
            return no("TOO_LATE", "Mở quầy xong thì hoạt động đã kết thúc")
    elif a.type == "SHIFT_STAFF":
        problem = _person(e, p["staff_id"], act.spec.id, p.get("release_current", False)) or _desk_limit(e, act)
        if problem:
            return problem
        lead = 300 if e.now >= e.t.d0 - 3600 else 0
    elif a.type == "MOVE_ROOM":
        venue = p["venue_id"]
        if venue not in e.venues:
            return no("UNKNOWN_VENUE", f"Không có địa điểm '{venue}'")
        if venue == act.venue:
            return no("SAME_VENUE", "Hoạt động đang ở địa điểm này")
        if act.spec.kind != "session":
            return no("NOT_MOVABLE", "Chỉ đổi địa điểm được cho phiên trong phòng")
        if act.status == "running":
            return no("ALREADY_RUNNING", "Phiên đang chạy, không đổi địa điểm giữa chừng")
        if e.venue_capacity(venue) == 0:
            return no("VENUE_CLOSED", f"{e.venues[venue].name} đang không dùng được")
        start, end = _window(e, act.spec.id)
        for other in e.acts.values():
            if other is not act and other.spec.kind == "session" and other.venue == venue and other.status not in ("done", "cancelled") \
                    and other.start < end and start < other.end:
                return no("VENUE_CONFLICT", f"{e.venues[venue].name} đã có {other.spec.name} trong khung giờ này")
        if e.venue_capacity(venue) < e.venue_capacity(act.venue):
            warnings.append(f"Sức chứa giảm từ {e.venue_capacity(act.venue)} xuống {e.venue_capacity(venue)}")
        fixed = [g for g in act.spec.equipment if e.gear[g].venue == act.venue]
        if fixed:
            warnings.append("Thiết bị của phòng cũ sẽ không dùng nữa")
        lead = 600 if e.now >= e.t.d0 else 0
    elif a.type == "RESTOCK":
        if act.stock is None:
            return no("NO_STOCK", f"{act.spec.name} không phát đồ")
        quantity = p["quantity"]
        if quantity < 1:
            return no("BAD_QUANTITY", "Số lượng phải lớn hơn 0")
        cost = quantity * act.spec.unit_cost_vnd
        lead = 40 * 60 if e.now >= e.t.d0 - 3600 else 0
        if e.now + lead >= act.end:
            return no("TOO_LATE", "Hàng giao cần 40 phút, không kịp trước khi hoạt động kết thúc")
    elif a.type == "RESCHEDULE":
        if act.status in ("running", "paused"):
            return no("ALREADY_RUNNING", f"{act.spec.name} đang diễn ra")
        start = e.t.d0 + tod(p["new_start"]) - tod(e.t.open)
        length = act.end - act.start
        if start < max(e.now, e.t.d0):
            return no("IN_THE_PAST", "Giờ mới đã qua hoặc trước giờ mở cửa")
        if start + length > e.close_s:
            return no("AFTER_CLOSE", f"Sẽ kết thúc sau giờ đóng cửa {e.t.close}")
        for other in e.acts.values():
            if other is act or other.status in ("done", "cancelled") or not (other.start < start + length and start < other.end):
                continue
            if act.spec.kind == other.spec.kind == "session" and other.venue == act.venue:
                return no("VENUE_CONFLICT", f"Trùng giờ với {other.spec.name} ở {e.venues[act.venue].name}")
            shared = {x.staff for x in e.assignments if x.activity == act.spec.id} & {x.staff for x in e.assignments if x.activity == other.spec.id}
            if shared:
                return no("STAFF_BUSY", f"{e.staff_names[sorted(shared)[0]]} có ca ở {other.spec.name} trong giờ mới")
        for parent in act.spec.depends_on:
            if e.acts[parent].status not in ("done", "cancelled") and e.acts[parent].end > start:
                return no("DEPENDENCY", f"{e.acts[parent].spec.name} chưa xong vào giờ đó")
    elif a.type == "CANCEL_ACTIVITY":
        if act.spec.is_gate:
            return no("GATE_REQUIRED", "Không thể hủy cổng vào của sự kiện")
    elif a.type == "REPLACE_SPEAKER":
        if not act.spec.has_speaker:
            return no("NO_SPEAKER", f"{act.spec.name} không có người dẫn chính")
        if not e.speaker_out[act.spec.id]:
            return no("NOT_NEEDED", "Người dẫn chính vẫn tham gia bình thường")
        lead = 3 * 3600 if e.now < e.t.d0 - 6 * 3600 else 25 * 60
        warnings.append("Người thay thế có thể thu hút ít khách hơn")
    elif a.type == "REPAIR":
        gear = e.gear.get(p["equipment_id"])
        if gear is None:
            return no("UNKNOWN_EQUIPMENT", f"Không có thiết bị '{p['equipment_id']}'")
        if not e.down[gear.id]:
            return no("NOT_BROKEN", f"{gear.name} đang hoạt động bình thường")
        if p.get("use_spare"):
            if e.spares[gear.id] < 1:
                return no("NO_SPARE", f"Không còn {gear.name} dự phòng")
            lead = 180
        else:
            lead, cost = gear.repair_min * 60, gear.repair_cost_vnd
    elif a.type == "CAMPAIGN":
        cost = p["budget_vnd"]
        if e.now >= (e.t.prep_days - 3) * DAY:
            return no("TOO_LATE", "Quảng bá chỉ có tác dụng trước D−3")
        if cost < 100_000:
            return no("BAD_AMOUNT", "Ngân sách quảng bá tối thiểu 100.000 đ")
    elif a.type == "REMINDER":
        if e.now >= (e.t.prep_days - 1) * DAY + 2 * 3600:
            return no("TOO_LATE", "Nhắc lịch phải gửi trước D−1 " + e.t.label((e.t.prep_days - 1) * DAY + 7200)[-5:])
        if e.show_boost > 0:
            return no("ALREADY_DONE", "Đã gửi nhắc lịch rồi")
    elif a.type == "CUT_BUDGET":
        item = next((i for i in e.t.budget.items if i.id == p["item_id"]), None)
        if item is None:
            return no("UNKNOWN_ITEM", f"Không có hạng mục '{p['item_id']}'")
        if not item.cuttable:
            return no("NOT_CUTTABLE", f"{item.name} là hạng mục cố định")
        if e.paid:
            return no("ALREADY_PAID", "Các hạng mục đã thanh toán")
        if not 0 < p["amount_vnd"] <= e.items[item.id]:
            return no("BAD_AMOUNT", f"Chỉ cắt được tối đa {e.items[item.id]:,} đ".replace(",", "."))
    else:
        return no("UNKNOWN_ACTION", f"Không hỗ trợ '{a.type}'")

    already = cost if a.committed else 0
    if cost > 0 and cost > e.available + already:
        return no("BUDGET_EXCEEDED", f"Cần {cost:,} đ nhưng chỉ còn {max(0, e.available + already):,} đ".replace(",", "."))
    return Verdict(True, cost=cost, lead_s=lead, warnings=warnings)


def schedule(e: Engine, a: Action) -> Verdict:
    """Kiểm tra lại, giữ chỗ tài nguyên và hẹn giờ có hiệu lực."""
    verdict = check(e, a)
    if not verdict.ok:
        return verdict
    a.cost, a.lead_s = verdict.cost, verdict.lead_s
    if a.cost:
        e.committed += a.cost
        a.committed = True
    if a.type in ("OPEN_DESK", "SHIFT_STAFF"):
        staff, act_id = a.params["staff_id"], a.params["activity_id"]
        start, end = _window(e, act_id, a.lead_s)
        _release(e, staff, start, end, a.id)
        e.assignments.append(Assignment(staff, act_id, start, end, a.id))
    e.respond(a.incident)
    e._emit("ACTION_SCHEDULED", {"action": a.id, "type": a.type, "label": ACTION_LABELS[a.type], "actor": a.actor, "params": a.params,
                                 "cost": a.cost, "effective_s": e.now + a.lead_s}, ref=a.id, causes=(a.incident or "",))
    if a.lead_s:
        e.at(e.now + a.lead_s, "apply", a)
    else:
        apply_action(e, a)
    return verdict


def _release(e: Engine, staff: str, start: int, end: int, cause: str) -> None:
    for x in list(e.assignments):
        if x.staff == staff and x.start < end and start < x.end:
            e.causes_of[f"staff:{x.activity}"] = cause
            if x.start >= start:
                e.assignments.remove(x)
            else:
                x.end = start


def _hand_over(e: Engine, act_id: str) -> None:
    """Người mới nhận ca thay một người đang vắng: gỡ ca của người vắng."""
    for x in list(e.assignments):
        if x.activity == act_id and e.absent[x.staff] and x.end > e.now:
            e.mitigate(("staff_absent",), x.staff)
            x.end = min(x.end, e.now)
            if x.end <= x.start:
                e.assignments.remove(x)
            return


def apply_action(e: Engine, a: Action) -> None:
    p, act = a.params, e.acts.get(a.params.get("activity_id", ""))

    def fail(code: str, message: str) -> None:
        if a.committed:
            e.committed -= a.cost
        if a.type in ("OPEN_DESK", "SHIFT_STAFF"):
            e.assignments = [x for x in e.assignments if x.cause != a.id]
        e._emit("ACTION_FAILED", {"action": a.id, "type": a.type, "label": ACTION_LABELS[a.type], "code": code, "message": message}, causes=(a.id,))

    if act is not None and act.status in ("done", "cancelled"):
        return fail("ACTIVITY_OVER", f"{act.spec.name} đã kết thúc trước khi kịp thực hiện")
    if a.type in ("OPEN_DESK", "SHIFT_STAFF") and e.absent[p["staff_id"]]:
        return fail("STAFF_ABSENT", f"{e.staff_names[p['staff_id']]} vắng mặt")

    if a.type in ("OPEN_DESK", "SHIFT_STAFF"):
        _hand_over(e, act.spec.id)
        if act.spec.is_station:
            idle = next((d for d in act.desks if d.staff is None or e.absent[d.staff] or d.staff not in
                         {x.staff for x in e.assignments if x.activity == act.spec.id and x.end > e.now}), None)
            if idle and idle.serving is None:
                idle.staff, idle.open = p["staff_id"], True
            elif len(act.desks) < act.spec.max_desks:
                act.desks.append(Desk(f"{act.spec.id}-desk-{len(act.desks) + 1}", p["staff_id"], True))
        e.mitigate(("queue_overload", "staff_shortage", "session_delayed"), act.spec.id)
    elif a.type == "MOVE_ROOM":
        act.venue = p["venue_id"]
        act.spec = act.spec.model_copy(update={"equipment": [g for g in act.spec.equipment if e.gear[g].venue == p["venue_id"]]})
        e.causes_of[f"venue:{p['venue_id']}"] = a.id
        e.mitigate(("session_delayed", "room_overflow", "venue_limited"), act.spec.id)
    elif a.type == "RESTOCK":
        act.stock = (act.stock or 0) + p["quantity"]
        e.mitigate(("stock_short",), act.spec.id)
    elif a.type == "RESCHEDULE":
        start = e.t.d0 + tod(p["new_start"]) - tod(e.t.open)
        if act.status in ("running", "paused"):
            return fail("ALREADY_RUNNING", f"{act.spec.name} đã bắt đầu")
        e.causes_of[f"act:{act.spec.id}"] = a.id
        e.move_start(act.spec.id, start)
    elif a.type == "CANCEL_ACTIVITY":
        e.cancel(act.spec.id, p.get("reason") or "Ban tổ chức quyết định hủy", a.id)
    elif a.type == "REPLACE_SPEAKER":
        act.replaced_speaker = True
        e.speaker_out[act.spec.id].clear()
        e.mitigate(("speaker_absent",), act.spec.id)
    elif a.type == "REPAIR":
        if p.get("use_spare"):
            e.spares[p["equipment_id"]] -= 1
        e.down[p["equipment_id"]].clear()
        e.mitigate(("equipment_down",), p["equipment_id"])
    elif a.type == "CAMPAIGN":
        # Giả định: hiệu quả giảm dần, tối đa +40% lượt đăng ký, đo theo chi phí trên mỗi người trong tệp tiềm năng.
        e.campaign_boost = min(1.4, e.campaign_boost + 0.4 * (1 - math.exp(-a.cost / (e.t.audience.potential * 1000))))
    elif a.type == "REMINDER":
        e.show_boost = 0.05  # Giả định: nhắc lịch tăng 5 điểm phần trăm tỷ lệ đến.
    elif a.type == "CUT_BUDGET":
        e.items[p["item_id"]] -= p["amount_vnd"]
        e.committed -= p["amount_vnd"]
        e.mitigate(("budget_shortfall", "cost_increase"), None)
    if a.committed:
        e.committed -= a.cost
        e.spent += a.cost
    e._emit("ACTION_APPLIED", {"action": a.id, "type": a.type, "label": ACTION_LABELS[a.type], "actor": a.actor, "params": p, "cost": a.cost}, causes=(a.id,))
