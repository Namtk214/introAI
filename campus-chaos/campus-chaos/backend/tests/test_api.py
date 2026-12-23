import json
import time
from urllib.parse import quote

import pytest
from conftest import ROOT, load
from fake_model import fake_factory
from fastapi.testclient import TestClient

from campus.api.app import create_app


@pytest.fixture
def web(tmp_path):
    with TestClient(create_app(ROOT, tmp_path / "data", fake_factory(), fake=True, pace_s=0), headers={"X-User": quote("Người kiểm thử")}) as client:
        yield client


def finish(web, run_id):
    for _ in range(600):
        state = web.get(f"/api/runs/{run_id}/state").json()
        if state["status"] in ("FINISHED", "FAILED", "STOPPED"):
            return state
        time.sleep(0.05)
    raise AssertionError("quá lâu")


def stream(web, run_id, after=0, **headers):
    text = web.get(f"/api/runs/{run_id}/stream?after={after}", headers=headers).text
    return [json.loads(x[6:]) for x in text.splitlines() if x.startswith("data: {\"run_id")]


def test_run_stream_report_fork_compare(web):
    body = {"template": load("campus_devfest_lab").model_dump()}
    first = web.post("/api/runs", json=body, headers={"Idempotency-Key": "k1"})
    assert first.status_code == 202
    rid = first.json()["run_id"]
    assert web.post("/api/runs", json=body, headers={"Idempotency-Key": "k1"}).json()["run_id"] == rid
    other = {"template": {**body["template"], "seed": 7}}
    assert web.post("/api/runs", json=other, headers={"Idempotency-Key": "k1"}).status_code == 409
    assert finish(web, rid)["status"] == "FINISHED"
    events = stream(web, rid)
    assert [e["seq"] for e in events] == list(range(1, len(events) + 1))
    assert stream(web, rid, 5, **{"Last-Event-ID": "9"})[0]["seq"] == 10
    talks = web.get(f"/api/runs/{rid}/discussions").json()
    assert any(d["messages"] >= 2 for d in talks) and len(web.get(f"/api/runs/{rid}/agents").json()) == 10
    report = web.get(f"/api/runs/{rid}/report").json()
    assert report["quiet"]["guest_minutes_lost"] <= report["no_reaction"]["guest_minutes_lost"]
    assert "text/html" in web.get(f"/api/runs/{rid}/report.html").headers["content-type"]
    assert web.post(f"/api/runs/{rid}/pause").status_code == 409
    changed = {**body["template"], "activities": [{**a, "service_seconds": 20} if a["id"] == "checkin" else a for a in body["template"]["activities"]]}
    second = web.post(f"/api/runs/{rid}/fork", json={"template": changed}).json()["run_id"]
    assert finish(web, second)["status"] == "FINISHED"
    diff = web.get(f"/api/compare?a={rid}&b={second}").json()
    assert diff["fair"] and [c["path"] for c in diff["changes"]] == ["activities.checkin.service_seconds"]
    calm = {**body["template"], "incidents": [], "chaos": {**body["template"]["chaos"], "mode": "off"}}
    third = web.post("/api/runs", json={"template": calm}).json()["run_id"]
    assert finish(web, third)["status"] == "FINISHED"
    assert not web.get(f"/api/compare?a={third}&b={second}").json()["fair"]  # khác sự cố ban đầu thì không so được
    assert {i["title"] for i in web.get(f"/api/runs/{second}/report").json()["incidents"] if i["origin"] == "scripted"}


def test_templates_and_validation(web):
    raw = web.get("/api/templates/campus_music_night").json()["template"]
    assert web.put("/api/templates/campus_music_night", json={"template": raw}).status_code == 409
    raw["id"] = "cua_toi"
    assert web.put("/api/templates/cua_toi", json={"template": raw}).status_code == 200
    assert any(t["own"] and t["id"] == "cua_toi" for t in web.get("/api/templates").json())
    assert web.delete("/api/templates/cua_toi").status_code == 200
    raw["departments"] = raw["departments"][1:]
    answer = web.post("/api/templates/validate", json={"template": raw}).json()
    assert not answer["ok"] and any("director" in e for e in answer["errors"])
    assert web.post("/api/runs", json={"template": raw}).status_code == 422
    assert web.get("/api/runs/..%2f..%2fetc/state").status_code == 404 and web.get("/api/templates/..%2fx").status_code == 404
    assert web.get("/api/meta", headers={"host": "evil.example"}).status_code == 400


def test_interrupted_run_is_marked_after_restart(tmp_path):
    folder = tmp_path / "data" / "run-20260101-000000-abcd"
    folder.mkdir(parents=True)
    (folder / "config.json").write_text(json.dumps({"run_id": folder.name, "name": "x", "key": None, "hash": "h"}))
    (folder / "events.jsonl").write_text(json.dumps({"run_id": folder.name, "seq": 1, "event_id": "evt-1", "event_type": "RUN_CREATED", "sim_s": 0, "payload": {}}, separators=(",", ":")) + "\n")
    with TestClient(create_app(ROOT, tmp_path / "data", fake_factory(), fake=True)) as web:
        assert web.get("/api/runs").json()[0]["status"] == "FAILED" and (folder / "events.jsonl").exists()
        assert "khởi động lại" in web.get(f"/api/runs/{folder.name}/events").json()["events"][-1]["payload"]["reason"]


def test_report_files_and_gist(web):
    from campus.reporting.document import gist

    assert gist("Trả lời msg-012: Còn 2 người rảnh. Chi tiết như sau…") == "Còn 2 người rảnh."
    assert gist("Chào marketing, analytics cần số đăng ký") == "Analytics cần số đăng ký"
    assert len(gist("dài " * 100)) <= 112 and gist("msg-001") == "Msg-001"
    rid = web.post("/api/runs", json={"template": load("campus_devfest_lab").model_dump()}).json()["run_id"]
    going = web.get(f"/api/runs/{rid}/state").json().get("progress")
    assert going is None or (0 <= going["percent"] <= 95 and going["minutes_left"] >= 1)
    assert finish(web, rid)["status"] == "FINISHED"
    page, word = web.get(f"/api/runs/{rid}/report.html").text, web.get(f"/api/runs/{rid}/report.docx")
    assert "2. Phát hiện chính" in page and "3. Đề xuất cải thiện" in page and "print()" not in page and "print()" in web.get(f"/api/runs/{rid}/report.html?print=1").text
    assert word.content[:2] == b"PK" and "attachment" in word.headers["content-disposition"]
    assert web.get(f"/api/runs/{rid}/report.exe").status_code == 404
    sent = [e["payload"] for e in web.get(f"/api/runs/{rid}/events?limit=1000").json()["events"] if e["event_type"] == "MESSAGE_SENT"]
    assert sent and all(m["summary"] for m in sent)


def test_insights_and_one_click_fix(web):
    t = load("campus_devfest_lab").model_dump()
    deep = web.post("/api/plan-insights", json={"template": t}).json()
    assert 3 <= len(deep["findings"]) <= 6 and deep["stress"][0]["times"] == 1
    fixed = web.post("/api/plan-fixes", json={"template": t, "fixes": [f["id"] for f in deep["fixes"]][:3]})
    assert fixed.status_code == 200 and fixed.json()["template"] != t
    assert web.post("/api/plan-fixes", json={"template": t, "fixes": ["desk:khong_co"]}).status_code == 422


def test_names_separate_people_without_login(web):
    raw, other = load("campus_music_night").model_dump(), {"X-User": quote("Thầy Nam")}
    raw["id"] = "cua_toi"
    assert web.post("/api/runs", json={"template": raw}, headers={"X-User": " "}).status_code == 401
    assert web.post("/api/users", json={"name": "  Thầy   Nam "}).json() == {"id": web.post("/api/users", json={"name": "thầy nam"}).json()["id"], "name": "Thầy Nam"}
    assert web.put("/api/templates/cua_toi", json={"template": raw}).status_code == 200
    assert not any(t["own"] for t in web.get("/api/templates", headers=other).json())
    assert web.put("/api/templates/cua_toi", json={"template": raw}, headers=other).status_code == 409 and web.delete("/api/templates/cua_toi", headers=other).status_code == 403
    before = web.get("/api/estimate").json()
    assert before["low"] < before["high"] and before["active"] == 0 and before["free_in"] == 0
    rid = web.post("/api/runs", json={"template": raw}).json()["run_id"]
    if web.get(f"/api/runs/{rid}/state").json()["status"] == "RUNNING":
        assert web.post(f"/api/runs/{rid}/stop", headers=other).status_code in (403, 409)
    finish(web, rid)
    assert web.get("/api/runs").json()[0]["user"] == "Người kiểm thử"
