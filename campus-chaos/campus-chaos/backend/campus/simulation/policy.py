"""Phản ứng theo quy tắc cho lớp kiểm tra nhanh. Đây không phải AI; báo cáo phải ghi rõ điều đó."""
from __future__ import annotations

from campus.simulation.engine import Engine
from campus.validation.gateway import Action, schedule


def react(e: Engine, incident: dict, serial: int) -> str | None:
    """Thử lần lượt các cách xử lý hiển nhiên; trả về loại hành động đã đặt lịch."""
    kind, target = incident["type"], incident["target"]
    options: list[tuple[str, dict]] = []

    def cover(act_id: str) -> None:
        act = e.acts[act_id]
        free = e.free_staff(max(e.now, act.start), act.end, act.spec.skill)
        if free:
            options.append(("OPEN_DESK" if act.spec.is_station else "SHIFT_STAFF", {"activity_id": act_id, "staff_id": free[0]}))

    if kind == "staff_absent":
        for x in list(e.assignments):
            if x.staff == target and x.end > e.now:
                cover(x.activity)
    elif kind in ("staff_shortage", "queue_overload"):
        cover(target)
    elif kind == "equipment_down":
        options += [("REPAIR", {"equipment_id": target, "use_spare": True}), ("REPAIR", {"equipment_id": target, "use_spare": False})]
    elif kind == "speaker_absent":
        options.append(("REPLACE_SPEAKER", {"activity_id": target}))
    elif kind == "stock_short":
        options.append(("RESTOCK", {"activity_id": target, "quantity": max(20, len(e.acts[target].queue))}))
    elif kind == "budget_shortfall" and e.available < 0:
        for item in e.t.budget.items:
            if item.cuttable and e.items[item.id]:
                options.append(("CUT_BUDGET", {"item_id": item.id, "amount_vnd": min(e.items[item.id], -e.available)}))
    done = None
    for i, (type_, params) in enumerate(options):
        if schedule(e, Action(f"rule-{serial}-{i}", type_, "system", params, incident=incident["incident"])).ok:
            done = type_
            if kind not in ("staff_absent", "budget_shortfall") or (kind == "budget_shortfall" and e.available >= 0):
                break
    return done
