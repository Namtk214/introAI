import re

import pytest
from conftest import ROOT

from campus.domain.template import Effect, EventTemplate
from campus.simulation.engine import Engine, summarize
from campus.simulation.montecarlo import check_plan
from campus.validation.gateway import Action, check, schedule


def until(e: Engine, at: int) -> list:
    events = []
    while e.next_time() is not None and e.next_time() <= at:
        events += e.step()
    return events


def desks(e):
    return e.world_view()["activities"]["checkin"]["desks_open"]


def test_queue_12_one_desk(q12):
    e = Engine(q12())
    events = e.run_to_end()
    r = summarize(e)
    assert (r["wait_mean_s"], r["wait_p95_s"], r["checked_in"]) == (330, 660, 12)
    alerts = [x for x in events if x.type == "INCIDENT_TRIGGERED"]
    assert [a.payload["type"] for a in alerts] == ["queue_overload"]
    assert "11 người" in alerts[0].payload["title"]


def test_queue_12_second_desk_opens_after_setup(q12):
    t = q12()
    e = Engine(t)
    until(e, t.d0)
    assert schedule(e, Action("a", "OPEN_DESK", "logistics", {"activity_id": "checkin", "staff_id": "s2"})).ok
    until(e, t.d0 + 240)
    assert desks(e) == 1
    until(e, t.d0 + 300)
    act = e.acts["checkin"]
    assert desks(e) == 2
    assert (act.served, sum(d.serving is not None for d in act.desks), len(act.queue)) == (5, 2, 5)
    e.run_to_end()
    r = summarize(e)
    assert [w // 60 for w in e.acts["checkin"].waits] == [0, 1, 2, 3, 4, 5, 5, 6, 6, 7, 7, 8]
    assert (r["wait_mean_s"], r["wait_p95_s"], r["checked_in"]) == (270, 480, 12)


def test_busy_staff_is_refused_and_world_is_unchanged(q12):
    t = q12(spare_busy=True)
    e, control = Engine(t), Engine(t)
    until(e, t.d0)
    before = (e.world_version, e.budget_view(), desks(e), len(e.assignments))
    verdict = schedule(e, Action("a", "OPEN_DESK", "logistics", {"activity_id": "checkin", "staff_id": "s2"}))
    assert (verdict.ok, verdict.code) == (False, "STAFF_BUSY")
    assert (e.world_version, e.budget_view(), desks(e), len(e.assignments)) == before
    events = e.run_to_end()
    control.run_to_end()
    assert not [x for x in events if x.type == "ACTION_APPLIED"]
    assert summarize(e) == summarize(control)


def test_releasing_a_busy_person_causes_a_linked_shortage(q12):
    t = q12(spare_busy=True)
    e = Engine(t)
    until(e, t.d0)
    assert schedule(e, Action("act-1", "OPEN_DESK", "logistics", {"activity_id": "checkin", "staff_id": "s2", "release_current": True})).ok
    e.run_to_end()
    shortage = next(i for i in e.incidents.values() if i.type == "staff_shortage")
    assert shortage.target == "workshop" and "act-1" in shortage.causes


def test_same_seed_same_result_and_invariants(any_template):
    first, second = Engine(any_template), Engine(any_template)
    first.run_to_end(), second.run_to_end()
    assert summarize(first) == summarize(second)
    for act in first.acts.values():
        if act.spec.is_station:
            assert act.demand == act.served + act.abandoned + act.unmet + sum(d.serving is not None for d in act.desks)
        assert act.status in ("done", "cancelled")
    b = first.budget_view()
    assert b["committed"] == 0 and b["spent"] >= 0


def test_equipment_failure_pauses_then_delays_what_follows(lab):
    e = Engine(lab)
    e.schedule_incident("x", "Mất điện phòng A", "scripted", lab.sim(0, "10:30"),
                        [Effect(type="disable_equipment", target="projector_a", duration_min=15), Effect(type="disable_equipment", target="router_a", duration_min=15)],
                        "workshop_a")
    e.run_to_end()
    act = e.acts["workshop_a"]
    assert act.paused_s == 900 and act.actual_end == lab.sim(0, "12:00")


def test_conditional_incident_is_skipped_as_a_whole(lab):
    e = Engine(lab)
    e.schedule_incident("x", "Mất điện phòng A", "chaos", lab.sim(0, "09:15"), [Effect(type="disable_equipment", target="projector_a", duration_min=15)], "workshop_a")
    events = e.run_to_end()
    assert [x.payload["scenario"] for x in events if x.type == "SCENARIO_SKIPPED"] == ["x"]
    e = Engine(lab)
    e.schedule_incident("y", "Sai mã", "chaos", lab.sim(0, "10:30"), [Effect(type="disable_equipment", target="projector_a", duration_min=15), Effect(type="disable_equipment", target="ghost", duration_min=15)])
    assert "SCENARIO_SKIPPED" in [x.type for x in e.run_to_end()] and not e.down["projector_a"]


def test_missing_speaker_without_reaction_cancels_session(lab):
    e = Engine(lab)
    e.schedule_incident("x", "Diễn giả hủy", "scripted", lab.sim(-1, "09:00"), [Effect(type="speaker_absent", target="keynote")])
    e.run_to_end()
    assert e.acts["keynote"].status == "cancelled"
    e = Engine(lab)
    e.schedule_incident("x", "Diễn giả hủy", "scripted", lab.sim(-1, "09:00"), [Effect(type="speaker_absent", target="keynote")])
    until(e, lab.sim(-1, "09:00"))
    assert schedule(e, Action("a", "REPLACE_SPEAKER", "program", {"activity_id": "keynote"})).ok
    e.run_to_end()
    assert e.acts["keynote"].status == "done" and summarize(e)["worst_delay_s"] == 0


def test_budget_cannot_be_overspent(lab):
    e = Engine(lab)
    free = e.available
    assert check(e, Action("a", "CAMPAIGN", "marketing", {"budget_vnd": free + 1})).code == "BUDGET_EXCEEDED"
    assert schedule(e, Action("b", "CAMPAIGN", "marketing", {"budget_vnd": free})).ok
    assert e.available == 0


def test_plan_check_finds_a_planted_weakness(lab):
    healthy = check_plan(lab, 40, workers=1)
    raw = lab.model_dump()
    raw["activities"][0]["staff"], raw["activities"][0]["staff_needed"] = ["vol_01"], 1
    weak = check_plan(EventTemplate.model_validate(raw), 40, workers=1)
    assert weak["checks"]["queue"] < healthy["checks"]["queue"]
    assert any(r["type"] == "queue_overload" and r["target"] == "checkin" and r["frequency"] > 0.9 for r in weak["risks"])


def test_template_rules(lab):
    raw = lab.model_dump()
    raw["departments"] = [d for d in raw["departments"] if d["id"] != "finance"]
    with pytest.raises(ValueError, match="finance"):
        EventTemplate.model_validate(raw)
    raw = lab.model_dump()
    raw["departments"] = [d for d in raw["departments"] if d["id"] != "technical"]
    assert EventTemplate.model_validate(raw).owner("technical") == "director"


def test_engine_knows_no_event_specific_names():
    words = {"devfest", "keynote", "workshop", "marketing", "volunteer", "music"}
    for name in ("engine", "montecarlo", "policy"):
        code = (ROOT / f"backend/campus/simulation/{name}.py").read_text().lower()
        assert not [w for w in words if re.search(rf"\b{w}", code)], name


def test_pure_layers_do_no_io():
    for path in [*(ROOT / "backend/campus/domain").glob("*.py"), *(ROOT / "backend/campus/simulation").glob("*.py"), *(ROOT / "backend/campus/validation").glob("*.py")]:
        code = path.read_text()
        assert not re.search(r"^\s*(import|from) (httpx|asyncio|time|datetime|random|pathlib|openharness)\b", code, re.M), path
        assert "open(" not in code.replace("_open(", ""), path


def test_losing_more_people_never_looks_better(lab):
    lost = []
    for missing in ([], ["vol_01"], ["vol_01", "vol_02"]):
        e = Engine(lab)
        if missing:
            e.schedule_incident("x", "Vắng", "scripted", lab.sim(0, "07:55"), [Effect(type="mark_staff_absent", target=s) for s in missing])
        e.run_to_end()
        lost.append(summarize(e)["guest_minutes_lost"])
    assert lost[0] < lost[1] < lost[2]


def test_short_staffed_session_starts_late_until_covered(lab):
    def start(cover):
        e = Engine(lab)
        e.schedule_incident("x", "Vắng", "scripted", lab.sim(0, "09:30"), [Effect(type="mark_staff_absent", target="vol_05")])
        until(e, lab.sim(0, "09:30"))
        if cover:
            assert schedule(e, Action("a", "SHIFT_STAFF", "hr", {"activity_id": "workshop_a", "staff_id": "vol_06"})).ok
        e.run_to_end()
        return e.acts["workshop_a"].actual_start - lab.sim(0, "10:15")
    assert (start(False), start(True)) == (300, 0)


def test_blocked_session_goes_to_who_can_unblock_it(lab):
    e = Engine(lab)
    e.schedule_incident("x", "Vắng", "scripted", lab.sim(0, "09:30"), [Effect(type="mark_staff_absent", target="vol_05")])
    e.schedule_incident("y", "Hỏng", "scripted", lab.sim(0, "10:00"), [Effect(type="disable_equipment", target="projector_b", duration_min=30)])
    rows = {(x.payload["type"], x.payload["target"]): x.payload["notify"] for x in e.run_to_end() if x.type == "INCIDENT_TRIGGERED"}
    assert rows["session_delayed", "workshop_a"][0] == "hr" and rows["session_delayed", "workshop_b"][0] == "technical"
    assert ("staff_shortage", "workshop_a") not in rows


def test_station_never_gets_more_people_than_desks(lab):
    e = Engine(lab)
    until(e, lab.sim(0, "08:00"))
    ask = lambda who, kind: schedule(e, Action(who, kind, "hr", {"activity_id": "checkin", "staff_id": who}))  # noqa: E731
    assert ask("vol_06", "SHIFT_STAFF").ok and ask("vol_12", "SHIFT_STAFF").code == "NO_DESK" and ask("vol_12", "OPEN_DESK").code == "NO_DESK"


def test_each_effect_of_one_scenario_is_named(lab):
    e = Engine(lab)
    e.schedule_incident("x", "Hai chuyện", "scripted", lab.sim(0, "08:10"), [Effect(type="mark_staff_absent", target="vol_12"), Effect(type="disable_equipment", target="projector_b", duration_min=15)])
    titles = {x.payload["title"] for x in e.run_to_end() if x.type == "INCIDENT_TRIGGERED"}
    assert {"Hai chuyện (Volunteer 12)", "Hai chuyện (Máy chiếu Room B)"} <= titles


def test_new_shift_keeps_other_shifts_that_do_not_overlap(lab):
    e = Engine(lab)
    until(e, lab.sim(0, "08:00"))
    shifts = lambda who: {x.activity for x in e.assignments if x.staff == who}  # noqa: E731
    for n, act in enumerate(("keynote", "workshop_a", "closing")):
        verdict = schedule(e, Action(f"a{n}", "SHIFT_STAFF", "hr", {"activity_id": act, "staff_id": "vol_06"}))
        assert verdict.ok, verdict
    assert shifts("vol_06") == {"keynote", "workshop_a", "closing"}
    until(e, lab.sim(0, "09:30"))
    assert "vol_06" in e.staff_at("keynote")


def test_paid_items_cannot_be_cut_even_with_new_orders(lab):
    from campus.validation.gateway import Action, check

    e = Engine(lab, ticks=False)
    cut = Action("a", "CUT_BUDGET", "finance", {"item_id": "media", "amount_vnd": 1})
    assert check(e, cut).ok
    until(e, e.t.d0 + 1)
    e.committed += 480_000  # có đơn mới đặt trong ngày
    assert e.paid and check(e, cut).code == "ALREADY_PAID"


def test_late_session_that_eats_the_tea_break_is_reported():
    """Lần chạy GDG thật: workshop trễ 20 phút đè lên tea-break, chỉ 30 trong 275 khách kịp ăn."""
    from campus.reporting.report import ripples

    def day(late: int, fed: int) -> dict:
        start = lambda at, delay=0: {"planned_start": at, "actual_start": at + delay, "delay_s": delay, "status": "done"}  # noqa: E731
        return {"activities": [{"id": "ws", "name": "Workshop", "kind": "session", "attended": 260, "stock_left": None, **start(6300, late), "actual_end": 9300 + late},
                               {"id": "tea", "name": "Tea-break", "kind": "supply", "attended": fed, "stock_left": 300 - fed, **start(9300), "actual_end": 10200}]}

    found = ripples({"prep_days": 0, "open": "13:00", "quiet": day(0, 275), "result": day(1200, 30)})
    assert len(found) == 1 and "Workshop trễ 20 phút" in found[0]["detail"] and "15:35–15:50" in found[0]["detail"] and "270 phần" in found[0]["detail"]
    assert "Chưa xác định" in ripples({"prep_days": 0, "open": "13:00", "quiet": day(0, 275), "result": day(0, 30)})[0]["detail"]
    assert ripples({"prep_days": 0, "open": "13:00", "quiet": day(0, 275), "result": day(0, 270)}) == []


def test_summary_drops_the_repeated_name():
    from campus.reporting.document import trim_address

    names = ["hr", "HR", "Logistics"]
    assert trim_address("Hỏi HR người rảnh để mở thêm quầy", names) == "Người rảnh để mở thêm quầy"
    assert trim_address("Trả lời Logistics: đủ 6 quầy rồi", names) == "Đủ 6 quầy rồi"
    assert trim_address("Hỏi thông số màn LED", names) == "Hỏi thông số màn LED"
