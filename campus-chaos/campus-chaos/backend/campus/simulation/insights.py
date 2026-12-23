"""Phân tích sâu không dùng AI: bỏ từng người, từng thiết bị; tăng khách; thử từng cách sửa. Mọi kết luận đều đi kèm con số đo được."""
from __future__ import annotations

import os
from concurrent.futures import ProcessPoolExecutor
from math import sqrt
from multiprocessing import get_context
from statistics import median
from typing import Any

from campus.domain.template import Effect, EventTemplate, StaffMember, tod
from campus.simulation.engine import Engine, summarize
from campus.simulation.montecarlo import add_risks
from campus.simulation.policy import react

STRESS = (1.0, 1.25, 1.5, 2.0)
WHY = {"on_time": "trễ hoặc hủy phiên", "queue": "chờ cổng quá lâu", "attendance": "không đủ khách", "demand": "khách không vào được phiên", "budget": "vượt ngân sách"}

VERB = {"staff": "vắng", "equipment": "hỏng", "speaker": "không đến"}
DRIVERS = {  # loại rủi ro: (tên gọi, việc nên làm để chặn)
    "staff_absent": ("nhân sự vắng", "Xác nhận ca với từng người hôm trước và có người dự phòng"),
    "equipment_failure": ("thiết bị hỏng", "Chạy thử toàn bộ thiết bị trước giờ mở cửa"),
    "speaker_late": ("người dẫn đến muộn", "Hẹn người dẫn có mặt sớm 40 phút và có tiết mục lấp chỗ"),
    "speaker_cancel": ("người dẫn hủy", "Chốt sẵn người thay cho từng phiên"),
    "rain": ("mưa làm khách đến muộn", "Nhắn khách đến sớm khi dự báo mưa"),
    "supply_short": ("giao thiếu đồ", "Nhận và đếm đồ từ hôm trước"),
    "funding_cut": ("bị cắt tài trợ", "Giữ một khoản dự phòng bằng 15% ngân sách"),
}


def trial(job: tuple[str, int, bool, list[dict[str, Any]]]) -> dict[str, Any]:
    """Một lần chạy có phản ứng cơ bản. shocks là sự cố gài thêm; risks bật rủi ro ngẫu nhiên."""
    raw, seed, risks, shocks = job
    e = Engine(EventTemplate.model_validate_json(raw), seed, ticks=False)
    if risks:
        add_risks(e)
    for s in shocks:
        e.schedule_incident("probe", s["title"], "sampled", s["at"], [Effect(**s["effect"])], None)
    serial = 0
    while not e.finished:
        for item in e.step():
            if item.type == "INCIDENT_TRIGGERED":
                serial += 1
                react(e, item.payload, serial)
    r = summarize(e)
    late = [a["name"] for a in r["activities"] if a["kind"] == "session" and (a["status"] != "done" or (a["delay_s"] or 0) > e.t.success.max_delay_min * 60)]
    return {"ok": r["on_plan"], "checks": r["checks"], "lost": r["guest_minutes_lost"], "wait": r["wait_p95_s"], "unmet": r["unmet"], "checked_in": r["checked_in"], "hurt": late, "came": {a["name"]: a["attended"] for a in r["activities"] if not a["status"] == "cancelled"}}


# ---- các cách sửa ----------------------------------------------------------------------------------
def _free(t: EventTemplate, windows: list[tuple[int, int]]) -> list[StaffMember]:
    busy = {s for a in t.activities for s in a.staff if any(tod(a.start) < end and start < tod(a.end) for start, end in windows)}
    return [s for s in t.staff if s.id not in busy]


def _skills_of(t: EventTemplate, staff_id: str) -> list[str]:
    return sorted({a.skill for a in t.activities if staff_id in a.staff and a.skill})


def _fresh(t: EventTemplate, base: str) -> str:
    used, i = {s.id for s in t.staff}, 1
    while f"{base}_{i:02d}" in used:
        i += 1
    return f"{base}_{i:02d}"


def apply_fix(t: EventTemplate, fix_id: str) -> EventTemplate:
    """Áp một cách sửa vào kế hoạch. Mã có dạng loại:đối_tượng nên áp được nhiều cách nối tiếp nhau."""
    kind, _, target = fix_id.partition(":")
    d = t.model_dump()
    acts, staff = {a["id"]: a for a in d["activities"]}, {s["id"]: s for s in d["staff"]}
    if kind == "desk" and target in acts:
        a = acts[target]
        helper = next((s for s in _free(t, [(tod(a["start"]), tod(a["end"]))]) if not a["skill"] or a["skill"] in s.skills), None)
        if helper is None:
            new = _fresh(t, "helper")
            d["staff"].append({"id": new, "name": f"Người thêm {new[-2:]}", "team": "Bổ sung", "skills": [a["skill"]] if a["skill"] else []})
        a["staff"].append(helper.id if helper else new)
        a["staff_needed"], a["max_desks"] = max(a["staff_needed"], 1), max(a["max_desks"], len(a["staff"]))
    elif kind == "backup":
        new, skills = _fresh(t, "backup"), [x for x in target.split("+") if x]
        d["staff"].append({"id": new, "name": f"Dự phòng {new[-2:]}", "team": "Dự phòng", "skills": skills})
    elif kind == "train":
        person, _, skills = target.partition("@")
        if person in staff:
            staff[person]["skills"] = sorted({*staff[person]["skills"], *skills.split("+")})
    elif kind == "spare":
        for g in d["equipment"]:
            if g["id"] == target:
                g["spares"] += 1
    elif kind == "stock" and target in acts and acts[target]["stock"] is not None:
        acts[target]["stock"] = round(acts[target]["stock"] * 1.2)
    elif kind == "room":
        act, _, venue = target.partition("@")
        if act in acts:
            acts[act]["venue"], acts[act]["equipment"] = venue, [g for g in acts[act]["equipment"] if not any(x["id"] == g and x["venue"] == acts[act]["venue"] for x in d["equipment"])]
    elif kind == "buffer":
        for a in d["activities"]:
            if a["kind"] == "session" and tod(a["end"]) - tod(a["start"]) >= 20 * 60:
                end = tod(a["end"]) - 300
                a["end"] = f"{end // 3600:02d}:{end % 3600 // 60:02d}"
    else:
        raise ValueError(f"Không có cách sửa '{fix_id}'")
    return EventTemplate.model_validate(d)


def candidates(t: EventTemplate, fragile: list[dict[str, Any]]) -> list[dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    names = {x.id: x.name for x in [*t.staff, *t.equipment, *t.activities, *t.venues]}

    def add(fix_id: str, title: str, cost: str) -> None:
        out.setdefault(fix_id, {"id": fix_id, "title": title, "cost": cost})

    skill_sets: list[tuple[list[str], str]] = []
    for f in fragile:
        if f["kind"] == "staff" and (key := (_skills_of(t, f["id"]), f["id"])) and key[0] not in [k for k, _ in skill_sets]:
            skill_sets.append(key)
    for skills, person in skill_sets[:3]:
        label = f" biết {', '.join(skills)}" if skills else ""
        add("backup:" + "+".join(skills), f"Thêm 1 người dự phòng{label}, không xếp ca", "thêm 1 người")
        windows = [(tod(a.start), tod(a.end)) for a in t.activities if person in a.staff]
        idle = next((s for s in _free(t, windows) if skills and not set(skills) <= set(s.skills)), None)
        if idle:
            add(f"train:{idle.id}@{'+'.join(skills)}", f"Tập trước cho {idle.name} (đang rảnh lúc đó) để thay được việc {', '.join(skills)}", "không thêm người")
    for f in [x for x in fragile if x["kind"] == "equipment"][:3]:
        add(f"spare:{f['id']}", f"Chuẩn bị sẵn 1 {f['name']} dự phòng", "mượn hoặc thuê 1 món")
    guests = min(t.audience.expected_registrations, t.audience.potential) * t.audience.show_rate
    for a in t.activities:
        if a.is_gate or (a.is_station and guests * a.appeal * a.service_seconds / max(1, len(a.staff)) > 0.8 * (tod(a.end) - tod(a.start))):
            add(f"desk:{a.id}", f"Mở thêm 1 quầy ở {a.name}", "thêm 1 người trực")
        if a.stock is not None and guests * a.appeal > 0.85 * a.stock:
            add(f"stock:{a.id}", f"Đặt dư 20% cho {a.name}", f"khoảng {round(a.stock * 0.2) * a.unit_cost_vnd:,} đ".replace(",", "."))
        if a.kind == "session" and guests * a.appeal > 0.9 * next(v.capacity for v in t.venues if v.id == a.venue):
            room = next((v for v in sorted(t.venues, key=lambda v: -v.capacity) if v.id != a.venue and v.capacity > next(x.capacity for x in t.venues if x.id == a.venue)
                         and not any(b.venue == v.id and b.kind == "session" and tod(b.start) < tod(a.end) and tod(a.start) < tod(b.end) for b in t.activities)), None)
            if room:
                add(f"room:{a.id}@{room.id}", f"Chuyển {a.name} sang {names[room.id]} rộng hơn", "đổi phòng")
    if sum(a.kind == "session" for a in t.activities) > 1:
        add("buffer:all", "Rút mỗi phiên 5 phút để có khoảng nghỉ bù trễ", "ngắn hơn 5 phút mỗi phiên")
    return list(out.values())[:10]


# ---- phân tích -------------------------------------------------------------------------------------
def analyze(t: EventTemplate, runs: int | None = None) -> dict[str, Any]:
    n = runs or int(os.environ.get("CAMPUS_INSIGHT_RUNS", 120))
    base = t.model_copy(update={"incidents": []})
    raw, seeds = base.model_dump_json(), [t.seed * 100_000 + i for i in range(n)]
    workers = max(1, min(4, (os.cpu_count() or 2) - 1))
    with ProcessPoolExecutor(workers, mp_context=get_context("spawn")) as pool:
        probes = _probes(base)
        calm = pool.submit(trial, (raw, seeds[0], False, []))
        hits = list(pool.map(trial, [(raw, seeds[0], False, [p]) for p in probes], chunksize=2))
        quiet = calm.result()
        fragile = []
        for p, r in zip(probes, hits):
            fragile.append({"id": p["id"], "kind": p["kind"], "name": p["name"], "extra": r["lost"] - quiet["lost"], "lost": r["lost"], "hurt": [x for x in r["hurt"] if x not in quiet["hurt"]], "breaks": quiet["ok"] and not r["ok"],
                            "missed": [k for k, v in quiet["came"].items() if v - r["came"].get(k, v) >= max(15, 0.25 * v)]})
        fragile.sort(key=lambda f: (-f["breaks"], -f["extra"]))
        fragile = [f for f in fragile if f["extra"] > max(60, quiet["lost"] * 0.1) or f["hurt"]]
        fixes = candidates(base, fragile)
        plans = {f["id"]: apply_fix(base, f["id"]).model_dump_json() for f in fixes}
        crowds = {m: _crowd(base, m).model_dump_json() for m in STRESS[1:]}
        jobs = [("base", raw, s) for s in seeds] + [(k, v, s) for k, v in plans.items() for s in seeds] + [(m, v, s) for m, v in crowds.items() for s in seeds]
        drivers = [r.type for r in base.risks if r.probability > 0 and r.type in DRIVERS]
        jobs += [("no:" + k, base.model_copy(update={"risks": [r for r in base.risks if r.type != k]}).model_dump_json(), s) for k in drivers for s in seeds]
        got: dict[Any, list[dict[str, Any]]] = {}
        for (key, _, _), r in zip(jobs, pool.map(trial, [(v, s, True, []) for _, v, s in jobs], chunksize=6)):
            got.setdefault(key, []).append(r)
        before = got[STRESS[0]] = got["base"]
        for f in fixes:
            f |= _versus(before, got[f["id"]])
        fixes.sort(key=lambda f: (-(f["after"] - f["before"]) if f["clear"] else 0, f["lost_after"] - f["lost_before"]))
        blame = [{"type": k, "label": DRIVERS[k][0], "action": DRIVERS[k][1]} | _versus(before, got["no:" + k]) for k in drivers]
        blame.sort(key=lambda b: (-b["after"], b["lost_after"]))
        # Có món dự phòng thì lúc sự cố đó xảy ra đỡ được bao nhiêu?
        cover = {f["id"]: x["id"] for f in fragile for x in fixes if x["id"] == f"spare:{f['id']}" or x["id"] == "backup:" + "+".join(_skills_of(base, f["id"])) and f["kind"] == "staff"}
        probe = {p["id"]: p for p in probes}
        for f, r in zip([f for f in fragile if f["id"] in cover], pool.map(trial, [(plans[cover[f["id"]]], seeds[0], False, [probe[f["id"]]]) for f in fragile if f["id"] in cover])):
            f |= {"fix": cover[f["id"]], "extra_fixed": max(0, r["lost"] - quiet["lost"]), "safe_fixed": r["ok"]}
        best = [f["id"] for f in fixes if f["clear"] and f["after"] > f["before"]]
        combo_ids: list[str] = []
        for x in best:  # hai cách cùng lo một kỹ năng thì chỉ lấy cách tốt hơn
            skill = x.split("@")[-1] if x.startswith("train:") else x.split(":")[1] if x.startswith("backup:") else x
            if skill not in [(y.split("@")[-1] if y.startswith("train:") else y.split(":")[1] if y.startswith("backup:") else y) for y in combo_ids] and len(combo_ids) < 3:
                combo_ids.append(x)
        combo = None
        if len(combo_ids) > 1:
            plan = base
            for x in combo_ids:
                plan = apply_fix(plan, x)
            combo = {"ids": combo_ids} | _versus(before, list(pool.map(trial, [(plan.model_dump_json(), s, True, []) for s in seeds], chunksize=6)))
    failures = [r for r in before if not r["ok"]]
    causes = sorted(((k, sum(not r["checks"][k] for r in failures)) for k in WHY), key=lambda x: -x[1])
    stress = [{"times": m, "guests": round(median(r["checked_in"] for r in got[m])), "rate": _rate(got[m]), "wait_min": round((median(r["wait"] or 0 for r in got[m])) / 60, 1),
               "breaks": min(WHY, key=lambda k: sum(r["checks"][k] for r in got[m]))} for m in STRESS]
    out = {"runs": n, "rate": _rate(before), "quiet_lost": quiet["lost"], "fragile": fragile[:6], "probed": len(probes), "fixes": fixes, "blame": blame, "combo": combo, "stress": stress,
           "causes": [{"check": k, "label": WHY[k], "share": round(c / len(failures), 3)} for k, c in causes if c], "failures": len(failures)}
    return refresh(t, out)


def refresh(t: EventTemplate, d: dict[str, Any]) -> dict[str, Any]:
    """Viết lại lời đánh giá từ số đã đo. Không chạy lại phép thử nên dùng được cho báo cáo cũ."""
    rows = []
    for f in d["fixes"]:
        guards = next((x for x in d["fragile"] if x.get("fix") == f["id"] and x.get("safe_fixed") and x["extra_fixed"] < 0.7 * x["extra"]), None)
        if f["clear"]:
            verdict = "Nên làm" if f["after"] > f["before"] else "Phản tác dụng"
        elif f["id"] == "buffer:all":
            verdict = "Chưa thấy khác biệt"  # Phiên ngắn lại thì số phút mất tự nhỏ đi, không phải khách được lợi.
        elif f["clear_lost"] and f["lost_after"] < f["lost_before"]:
            verdict = f"Giảm {_p(1 - f['lost_after'] / f['lost_before'])} thời gian khách bị mất"
        elif guards:
            verdict = f"Nên có để dự phòng: khi {guards['name']} {VERB[guards['kind']]}, giảm {_n(guards['extra'] - guards['extra_fixed'])} phút khách bị mất"
        else:
            verdict = "Chưa thấy khác biệt"
        rows.append(f | {"verdict": verdict})
    out = d | {"fixes": rows}
    return out | {"findings": findings(t, out)}


def _rate(rows: list[dict[str, Any]]) -> float:
    return round(sum(r["ok"] for r in rows) / len(rows), 4)


def _versus(before: list[dict[str, Any]], after: list[dict[str, Any]]) -> dict[str, Any]:
    """Cùng khách, cùng rủi ro ở hai phía nên so từng cặp; chênh lệch nhỏ hơn hai lần sai số thì coi là chưa rõ."""
    up, down = sum(b["ok"] > a["ok"] for a, b in zip(before, after)), sum(b["ok"] < a["ok"] for a, b in zip(before, after))
    diff = [a["lost"] - b["lost"] for a, b in zip(before, after)]
    mean = sum(diff) / len(diff)
    error = sqrt(sum((x - mean) ** 2 for x in diff) / max(1, len(diff) - 1) / len(diff))
    return {"before": _rate(before), "after": _rate(after), "clear_lost": abs(mean) > 2 * error and abs(mean) > 0.05 * max(1, sum(r["lost"] for r in before) / len(before)), "clear": abs(up - down) > 2 * sqrt(up + down), "saved": up, "worsened": down,
            "lost_before": round(sum(r["lost"] for r in before) / len(before)), "lost_after": round(sum(r["lost"] for r in after) / len(after))}


def _crowd(t: EventTemplate, times: float) -> EventTemplate:
    a = t.audience
    return t.model_copy(update={"audience": a.model_copy(update={"expected_registrations": min(8000, round(a.expected_registrations * times)), "potential": min(10000, max(a.potential, round(a.potential * times)))})})


def _probes(t: EventTemplate) -> list[dict[str, Any]]:
    out = []
    load = {s.id: sum(tod(a.end) - tod(a.start) for a in t.activities if s.id in a.staff) for s in t.staff}
    for s in sorted((x for x in t.staff if load[x.id]), key=lambda x: -load[x.id])[:40]:
        out.append({"id": s.id, "kind": "staff", "name": s.name, "title": f"{s.name} vắng", "at": t.d0 - 600, "effect": {"type": "mark_staff_absent", "target": s.id}})
    for g in t.equipment[:30]:
        users = sorted((a for a in t.activities if g.id in a.equipment), key=lambda a: a.start)
        if users:
            out.append({"id": g.id, "kind": "equipment", "name": g.name, "title": f"{g.name} hỏng", "at": t.sim(0, users[0].start) - 300, "effect": {"type": "disable_equipment", "target": g.id}})
    for a in [x for x in t.activities if x.has_speaker][:20]:
        out.append({"id": a.id, "kind": "speaker", "name": f"Người dẫn {a.name}", "title": "Người dẫn không đến", "at": max(t.d0 - 600, t.sim(0, a.start) - 1800), "effect": {"type": "speaker_absent", "target": a.id}})
    return out


def _n(v: float) -> str:
    return f"{round(v):,}".replace(",", ".")


def _p(v: float) -> str:
    return f"{round(v * 100)}%"


def _times(rate: float) -> str:
    return "không lần nào" if rate == 0 else f"chỉ {_p(rate)} số lần"


def _low(text: str) -> str:
    return text[0].lower() + text[1:]


def findings(t: EventTemplate, d: dict[str, Any]) -> list[dict[str, str]]:
    """Những điều đáng biết nhất, viết từ số liệu đo được."""
    out: list[dict[str, str]] = []
    top = next((b for b in d["blame"] if b["clear"] and b["after"] > b["before"]), None)
    if top:
        c = d["causes"][0]
        out.append({"kind": "cause", "big": f"{_p(top['before'])} → {_p(top['after'])}", "title": f"Rủi ro ảnh hưởng lớn nhất: {top['label']}",
                    "detail": f"Nếu loại bỏ được rủi ro này, tỷ lệ đạt mọi tiêu chí tăng từ {_p(top['before'])} lên {_p(top['after'])}, nhiều hơn mọi rủi ro khác. Kế hoạch chủ yếu thất bại vì {c['label']} ({_p(c['share'])} số lần thất bại). Nên làm: {_low(top['action'])}."})
    elif d["causes"]:
        c = d["causes"][0]
        out.append({"kind": "cause", "big": _p(c["share"]), "title": f"Khi thất bại, lý do chính là {c['label']}", "detail": f"{_p(c['share'])} trong {d['failures']} lần thất bại dính lỗi này. Không có rủi ro riêng lẻ nào nổi bật, nên nguyên nhân nằm ở cách sắp xếp kế hoạch."})
    bad = [f for f in d["fragile"] if f["breaks"] or f["hurt"]]
    if bad:
        f = bad[0]
        hurt = f"{', '.join(f['hurt'][:4])}{' và ' + str(len(f['hurt']) - 4) + ' phiên khác' if len(f['hurt']) > 4 else ''} trễ quá mức hoặc bị hủy" if f["hurt"] else "kế hoạch không còn đạt"
        verb, worst = VERB[f["kind"]], max(d["fragile"], key=lambda x: x["extra"])
        saved = (" Có sẵn món dự phòng thì gần như không ảnh hưởng gì." if f["extra_fixed"] < 60 else f" Có sẵn phương án dự phòng thì chỉ mất thêm {_n(f['extra_fixed'])} phút.") if f.get("safe_fixed") and f["extra_fixed"] < 0.7 * f["extra"] else ""
        more = f" Tương tự: {', '.join(x['name'] for x in bad[1:4])}." if len(bad) > 1 else ""
        out.append({"kind": "fragile", "big": f"−{_n(f['extra'])} phút", "title": f"{f['name']} {verb} là đủ để kế hoạch không đạt",
                    "detail": f"Một mình việc này khiến {hurt}. Khách mất thêm tổng cộng {_n(f['extra'])} phút, dù đã xử lý theo cách thông thường.{saved}{more}"
                    + (f" Gây mất nhiều thời gian nhất là {worst['name']} {VERB[worst['kind']]}: {_n(worst['extra'])} phút." if worst["extra"] > 1.2 * f["extra"] else "")})
    good = [f for f in d["fixes"] if f["clear"] and f["after"] > f["before"]]
    # Rút ngắn phiên tự nó làm số phút mất nhỏ đi, nên không tính là đỡ cho khách.
    softer = [f for f in d["fixes"] if f["id"] != "buffer:all" and f["clear_lost"] and f["lost_after"] < f["lost_before"]]
    if good:
        f = good[0]
        extra = f" Làm cả {len(d['combo']['ids'])} việc hàng đầu thì lên {_p(d['combo']['after'])}." if d["combo"] and d["combo"]["after"] > f["after"] else ""
        out.append({"kind": "fix", "big": f"{_p(f['before'])} → {_p(f['after'])}", "title": f"Đáng sửa nhất trong kế hoạch: {_low(f['title'])}", "detail": f"Tỷ lệ đạt mọi tiêu chí tăng từ {_p(f['before'])} lên {_p(f['after'])}. Cái giá: {f['cost']}.{extra}"})
    elif softer:
        f = max(softer, key=lambda x: x["lost_before"] - x["lost_after"])
        cut = 1 - f["lost_after"] / max(1, f["lost_before"])
        out.append({"kind": "fix", "big": f"−{_p(cut)}", "title": f"Giảm thời gian chờ của khách nhiều nhất: {_low(f['title'])}", "detail": f"Khách bớt {_p(cut)} thời gian chờ và lỡ phiên. Cái giá: {f['cost']}. Tỷ lệ đạt mọi tiêu chí gần như giữ nguyên ({_p(f['before'])} và {_p(f['after'])}), nên việc này cải thiện trải nghiệm chứ chưa khắc phục được rủi ro chính."})
    needed = {f.get("fix") for f in d["fragile"]}
    useless = [f for f in d["fixes"] if not f["clear"] and not f["clear_lost"] and f["id"] not in needed]
    useless.sort(key=lambda f: not f["id"].startswith(("desk", "backup")))
    if useless:
        f = useless[0]
        out.append({"kind": "skip", "big": f"{_p(f['before'])} → {_p(f['after'])}", "title": f"Chưa cần ưu tiên: {_low(f['title'])}", "detail": "Đã thử và kết quả gần như không đổi. Nên dành nguồn lực cho việc khác."})
    first = next((s for s in d["stress"][1:] if s["rate"] < 0.6 * d["stress"][0]["rate"]), None)
    if first:
        more = round((first["times"] - 1) * 100)
        out.append({"kind": "crowd", "big": f"+{more}% khách", "title": f"Khách đông hơn {more}% thì kế hoạch không đáp ứng được", "detail": f"Với khoảng {_n(first['guests'])} khách, {_times(first['rate'])} đạt mọi tiêu chí. Vấn đề xuất hiện đầu tiên: {WHY[first['breaks']]}."})
    else:
        last = d["stress"][-1]
        out.append({"kind": "crowd", "big": f"{_n(last['guests'])} khách", "title": "Kế hoạch vẫn đáp ứng được khi khách tăng gấp đôi", "detail": f"{_p(last['rate'])} số lần vẫn đạt. Lượng khách không phải điểm yếu của kế hoạch này."})
    return out
