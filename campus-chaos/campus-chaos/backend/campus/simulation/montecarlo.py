"""Lớp 1: chạy kế hoạch nhiều lần với rủi ro ngẫu nhiên, không dùng AI."""
from __future__ import annotations

import os
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from statistics import mean, median
from typing import Any, Callable

from campus.domain.template import DAY, Effect, EventTemplate
from campus.simulation.engine import Engine, summarize
from campus.simulation.policy import react

INCIDENT_LABELS = {
    "staff_absent": "Nhân sự vắng mặt", "staff_shortage": "Thiếu người", "equipment_down": "Thiết bị hỏng",
    "queue_overload": "Hàng chờ quá dài", "session_delayed": "Bắt đầu trễ", "speaker_absent": "Người dẫn chính vắng",
    "venue_limited": "Địa điểm bị hạn chế", "room_overflow": "Quá tải chỗ ngồi", "stock_short": "Hết đồ phát",
    "budget_shortfall": "Thiếu tiền", "cost_increase": "Chi phí tăng", "arrival_surge": "Khách đến dồn", "arrival_delay": "Khách đến muộn",
}


def add_risks(e: Engine) -> None:
    t = e.t
    for risk in t.risks:
        def hit(key: str) -> bool:
            return e._rand("risk", risk.type, key) < risk.probability

        def put(key: str, title: str, at: int, effect: Effect, running: str | None = None) -> None:
            e.schedule_incident(f"risk-{risk.type}-{key}", title, "sampled", at, [effect], running)

        if risk.type == "staff_absent":
            assigned = {x.staff for x in e.assignments}
            for s in t.staff:
                if s.id in assigned and hit(s.id):
                    put(s.id, f"{s.name} vắng mặt", t.d0 - 600, Effect(type="mark_staff_absent", target=s.id))
        elif risk.type == "equipment_failure":
            for g in t.equipment:
                users = [a for a in e.acts.values() if g.id in a.spec.equipment]
                if users and hit(g.id):
                    act = users[int(e._rand("risk-when", g.id) * len(users))]
                    at = act.start + int(e._rand("risk-at", g.id) * (act.end - act.start) * 0.6)
                    put(g.id, f"{g.name} hỏng", at, Effect(type="disable_equipment", target=g.id, duration_min=60))
        elif risk.type in ("speaker_late", "speaker_cancel"):
            for a in e.acts.values():
                if a.spec.has_speaker and hit(a.spec.id):
                    late = 5 + int(35 * e._rand("risk-late", a.spec.id))
                    lead = 2 * 3600 if risk.type == "speaker_cancel" else 300
                    at = max(t.d0 - 3600, a.start - lead)
                    put(a.spec.id, f"Người dẫn {a.spec.name} {'hủy' if risk.type == 'speaker_cancel' else 'đến muộn'}", at,
                        Effect(type="speaker_absent", target=a.spec.id,
                               duration_min=None if risk.type == "speaker_cancel" else late + max(0, (a.start - at) // 60)))
        elif risk.type == "rain" and hit("event"):
            put("event", "Mưa lớn, khách đến muộn", t.d0 - 1800, Effect(type="delay_arrivals", target="all", duration_min=40))
        elif risk.type == "supply_short":
            for a in e.acts.values():
                if a.stock and hit(a.spec.id):
                    put(a.spec.id, f"{a.spec.name} giao thiếu", max(t.d0, a.start - 900),
                        Effect(type="reduce_stock", target=a.spec.id, amount=max(1, a.stock // 5)))
        elif risk.type == "funding_cut" and hit("event"):
            put("event", "Nguồn tài trợ bị giảm", max(0, t.prep_days - 7) * DAY + 7200,
                Effect(type="decrease_budget", target="budget", amount=max(1, e.funding * 15 // 100)))


def one_run(args: tuple[str, int, bool]) -> dict[str, Any]:
    raw, seed, reaction = args
    e = Engine(EventTemplate.model_validate_json(raw), seed, ticks=False)
    add_risks(e)
    serial = 0
    while not e.finished:
        for item in e.step():
            if reaction and item.type == "INCIDENT_TRIGGERED":
                serial += 1
                react(e, item.payload, serial)
    result = summarize(e)
    result["seed"] = seed
    result["seen"] = [{"type": i.type, "target": i.target, "name": e.name_of(i.target), "status": i.status, "origin": i.origin}
                      for i in e.incidents.values()]
    return result


def quantile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(q * len(ordered)))]


def aggregate(t: EventTemplate, results: list[dict[str, Any]], reaction: bool) -> dict[str, Any]:
    n = len(results)
    lost = [r["guest_minutes_lost"] for r in results]
    groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for r in results:
        for key in {(i["type"], i["target"]) for i in r["seen"]}:
            groups[key].append(r)
    risks = []
    for (kind, target), hits in groups.items():
        others = [r["guest_minutes_lost"] for r in results if not any((i["type"], i["target"]) == (kind, target) for i in r["seen"])]
        sample = next(i for r in hits for i in r["seen"] if (i["type"], i["target"]) == (kind, target))
        states = [i["status"] for r in hits for i in r["seen"] if (i["type"], i["target"]) == (kind, target)]
        risks.append({
            "type": kind, "label": INCIDENT_LABELS.get(kind, kind), "target": target, "target_name": sample["name"],
            "runs": len(hits), "frequency": round(len(hits) / n, 4),
            "extra_minutes_lost": round(mean(r["guest_minutes_lost"] for r in hits) - mean(others)) if others else None,
            "unresolved_rate": round(states.count("unresolved") / len(states), 4),
            "origin": sample["origin"], "example_seed": hits[0]["seed"],
        })
    risks.sort(key=lambda x: -(x["frequency"] * max(x["extra_minutes_lost"] if x["extra_minutes_lost"] is not None else mean(lost), 0)))
    acts = []
    for i, a in enumerate(t.activities):
        rows = [r["activities"][i] for r in results]
        delays = [x["delay_s"] / 60 for x in rows if x["delay_s"] is not None]
        acts.append({"id": a.id, "name": a.name, "kind": a.kind, "cancelled_rate": round(sum(x["status"] == "cancelled" for x in rows) / n, 4),
                     "late_rate": round(sum(d > t.success.max_delay_min for d in delays) / n, 4),
                     "delay_median_min": round(median(delays), 1) if delays else None, "delay_p90_min": round(quantile(delays, 0.9) or 0, 1) if delays else None,
                     "attended_median": round(median(x["attended"] for x in rows)), "unmet_median": round(median(x["unmet"] for x in rows))})

    def spread(key: str) -> dict[str, float | None]:
        values = [r[key] for r in results if r[key] is not None]
        return {"p10": quantile(values, 0.1), "median": median(values) if values else None, "p90": quantile(values, 0.9)}

    return {
        "runs": n, "reaction": reaction, "on_plan_rate": round(sum(r["on_plan"] for r in results) / n, 4),
        "checks": {k: round(sum(r["checks"][k] for r in results) / n, 4) for k in results[0]["checks"]},
        "risks": risks, "activities": acts,
        "spread": {k: spread(k) for k in ("checked_in", "wait_p95_s", "max_queue", "worst_delay_s", "guest_minutes_lost", "overtime_s")},
        "budget_available": quantile([r["budget"]["available"] for r in results], 0.5),
    }


def check_plan(t: EventTemplate, runs: int = 200, reaction: bool = True, progress: Callable[[int], None] | None = None,
               workers: int | None = None) -> dict[str, Any]:
    raw = t.model_copy(update={"incidents": []}).model_dump_json()
    jobs = [(raw, t.seed * 100_000 + i, reaction) for i in range(runs)]
    workers = workers or max(1, min(4, (os.cpu_count() or 2) - 1))
    results = []
    if workers == 1:
        for i, job in enumerate(jobs):
            results.append(one_run(job))
            if progress:
                progress(i + 1)
    else:
        with ProcessPoolExecutor(workers, mp_context=get_context("spawn")) as pool:
            for i, r in enumerate(pool.map(one_run, jobs, chunksize=5)):
                results.append(r)
                if progress:
                    progress(i + 1)
    return aggregate(t, results, reaction)
