"""HTTP API. Mặc định chỉ nhận localhost; khi đưa lên mạng thì khai báo tên miền trong CAMPUS_ALLOWED_HOSTS."""
from __future__ import annotations

import asyncio
import json
import os
from contextlib import asynccontextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any, Callable
from urllib.parse import unquote

import yaml
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, Response, StreamingResponse
from pydantic import BaseModel, Field, ValidationError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from campus.domain.template import CAPABILITIES, REQUIRED_ROLES, SLUG, Effect, EventTemplate, Incident, lint_plan
from campus.reporting.document import document, to_docx, to_markdown, to_page
from campus.runtime.client import load_config
from campus.runtime.manager import Conflict, RunManager
from campus.runtime.run import CLOSED, Run
from campus.simulation.insights import analyze, apply_fix
from campus.simulation.montecarlo import check_plan
from campus.storage.db import Database, dump, now

ROOT = Path(__file__).resolve().parents[3]


class RunRequest(BaseModel):
    template: dict[str, Any]


class CheckRequest(BaseModel):
    template: dict[str, Any]
    runs: int = Field(200, ge=20, le=500)
    reaction: bool = True


class FixRequest(BaseModel):
    template: dict[str, Any]
    fixes: list[str] = Field(min_length=1, max_length=10)


class IncidentRequest(BaseModel):
    title: str = Field(min_length=3, max_length=120)
    effects: list[Effect] = Field(min_length=1, max_length=4)
    in_minutes: int = Field(1, ge=1, le=1440)


class DecisionRequest(BaseModel):
    reason: str = Field("", max_length=300)


class ForkRequest(BaseModel):
    template: dict[str, Any] | None = None
    reuse_incidents: bool = True


def explain(error: ValidationError) -> list[str]:
    rows: list[str] = []
    for e in error.errors():
        message = e["msg"].removeprefix("Value error, ")
        where = " → ".join(str(p + 1) if isinstance(p, int) else str(p) for p in e["loc"])
        rows += [f"{where}: {x}" if where else x for x in message.split("\n")]
    return rows


def parse(raw: dict[str, Any]) -> EventTemplate:
    try:
        return EventTemplate.model_validate(raw)
    except ValidationError as error:
        raise HTTPException(422, {"errors": explain(error)}) from error


class NameRequest(BaseModel):
    name: str = Field(min_length=1, max_length=40)


def named(x_user: str | None = Header(None, max_length=400)) -> str:
    """Tên người dùng gửi kèm mỗi yêu cầu, đã mã hóa vì header không chứa được dấu tiếng Việt."""
    name = " ".join(unquote(x_user or "").split())[:40]
    if not name:
        raise HTTPException(401, "Hãy nhập tên của bạn trước")
    return name


def create_app(root: Path = ROOT, data: Path | None = None, client_factory: Callable[..., Any] | None = None, fake: bool = False, pace_s: float = 0.12) -> FastAPI:
    config = load_config(root)
    if fake:
        config = replace(config, model="model giả")
    builtin, folder = root / "templates", data or Path(os.environ.get("CAMPUS_DATA_DIR") or root / "data")
    db = Database(folder / "eventlab.db")
    db.import_folder(folder if data else root / "runs")
    state: dict[str, RunManager] = {}
    check_lock = asyncio.Semaphore(1)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        state["m"] = RunManager(db, config, client_factory, pace_s)
        yield
        await state["m"].close()
        db.close()

    app = FastAPI(title="Event Labs", lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver", *(h.strip() for h in os.environ.get("CAMPUS_ALLOWED_HOSTS", "").split(",") if h.strip())])

    @app.exception_handler(KeyError)
    async def missing(_: Request, error: KeyError) -> JSONResponse:
        return JSONResponse({"detail": f"Không tìm thấy {error.args[0]}"}, 404)

    @app.exception_handler(Conflict)
    async def conflict(_: Request, error: Conflict) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, 409)

    def manager() -> RunManager:
        return state["m"]

    def live(run_id: str) -> Run:
        run = manager().live.get(run_id)
        if run is None:
            manager().row(run_id)
            raise Conflict("Lần chạy này đã kết thúc")
        if run.status in CLOSED:
            raise Conflict("Lần chạy này đã kết thúc")
        return run

    def mine(run_id: str, user: str) -> Run:
        run, owner = live(run_id), manager().row(run_id)["user"]
        if owner and owner.casefold() != user.casefold():
            raise HTTPException(403, f"Lần chạy này của {owner}, bạn chỉ xem được")
        return run

    # ---- người dùng ----------------------------------------------------------------------------
    @app.post("/api/users")
    def sign_in(body: NameRequest) -> dict[str, Any]:
        name = named(body.name)
        return {"id": db.user(name), "name": name}

    @app.get("/api/estimate")
    def estimate() -> dict[str, Any]:
        return manager().estimate()

    # ---- thông tin chung, mẫu ------------------------------------------------------------
    @app.get("/api/meta")
    def meta() -> dict[str, Any]:
        return {"model": config.model, "fake": fake, "problem": None if fake else config.problem, "capabilities": CAPABILITIES, "required_roles": REQUIRED_ROLES,
                "schema": EventTemplate.model_json_schema()}

    def load_template(tid: str) -> tuple[dict[str, Any], str | None]:
        """Kế hoạch và tên chủ; mẫu có sẵn thì không có chủ."""
        if not SLUG.fullmatch(tid):
            raise KeyError(tid)
        row = db.one("SELECT t.body, u.name AS user FROM templates t JOIN users u ON u.id = t.user_id WHERE t.id=?", tid)
        if row:
            return json.loads(row["body"]), row["user"]
        if (builtin / f"{tid}.yaml").exists():
            return yaml.safe_load((builtin / f"{tid}.yaml").read_text(encoding="utf-8")), None
        raise KeyError(tid)

    @app.get("/api/templates")
    def templates(x_user: str | None = Header(None, max_length=400)) -> list[dict[str, Any]]:
        who = " ".join(unquote(x_user or "").split()).casefold()
        saved = [json.loads(r["body"]) for r in db.all("SELECT t.body FROM templates t JOIN users u ON u.id = t.user_id WHERE u.name_key=? ORDER BY t.updated_at DESC", who)]
        plans = [(d, True) for d in saved] + [(yaml.safe_load(p.read_text(encoding="utf-8")), False) for p in sorted(builtin.glob("*.yaml"))]
        return [{"id": d["id"], "name": d["name"], "description": d.get("description", ""), "own": own, "open": d["open"], "close": d["close"], "target": d["audience"]["target"],
                 "activities": len(d["activities"]), "staff": len(d["staff"]), "departments": len(d["departments"])} for d, own in plans]

    @app.get("/api/templates/{tid}")
    def template(tid: str, x_user: str | None = Header(None, max_length=400)) -> dict[str, Any]:
        d, owner = load_template(tid)
        return {"own": owner is not None and owner.casefold() == " ".join(unquote(x_user or "").split()).casefold(), "template": EventTemplate.model_validate(d).model_dump()}

    @app.post("/api/templates/validate")
    def validate(body: RunRequest) -> dict[str, Any]:
        try:
            t = EventTemplate.model_validate(body.template)
        except ValidationError as error:
            return {"ok": False, "errors": explain(error), "warnings": []}
        return {"ok": True, "errors": [], "warnings": lint_plan(t)}

    @app.put("/api/templates/{tid}")
    def save(tid: str, body: RunRequest, user: str = Depends(named)) -> dict[str, Any]:
        t = parse(body.template)
        if t.id != tid:
            raise HTTPException(422, {"errors": ["Mã sự kiện không khớp đường dẫn"]})
        if (builtin / f"{tid}.yaml").exists():
            raise Conflict("Đây là mẫu có sẵn. Hãy lưu thành sự kiện của bạn với tên khác")
        uid = db.user(user)
        old = db.one("SELECT user_id FROM templates WHERE id=?", tid)
        if old and old["user_id"] != uid:
            raise Conflict("Đã có người khác dùng tên sự kiện này. Hãy đổi tên rồi lưu lại")
        db.run("INSERT INTO templates(id, user_id, name, body, updated_at) VALUES(?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name, body=excluded.body, updated_at=excluded.updated_at", tid, uid, t.name, t.model_dump_json(), now())
        return {"id": tid}

    @app.delete("/api/templates/{tid}")
    def remove(tid: str, user: str = Depends(named)) -> dict[str, Any]:
        _, owner = load_template(tid)
        if owner is None:
            raise Conflict("Không xóa được mẫu có sẵn")
        if owner.casefold() != user.casefold():
            raise HTTPException(403, f"Kịch bản này của {owner}")
        db.run("DELETE FROM templates WHERE id=?", tid)
        return {"id": tid}

    @app.post("/api/plan-checks")
    async def plan_check(body: CheckRequest) -> dict[str, Any]:
        t = parse(body.template)
        async with check_lock:
            result = await asyncio.to_thread(check_plan, t, body.runs, body.reaction)
        return {**result, "warnings": lint_plan(t)}

    @app.post("/api/plan-insights")
    async def plan_insights(body: CheckRequest) -> dict[str, Any]:
        t = parse(body.template)
        async with check_lock:
            return await asyncio.to_thread(analyze, t)

    @app.post("/api/plan-fixes")
    def plan_fix(body: FixRequest) -> dict[str, Any]:
        t = parse(body.template)
        for x in body.fixes:
            try:
                t = apply_fix(t, x)
            except (ValueError, KeyError) as error:
                raise HTTPException(422, "Không áp dụng được cách sửa này cho kế hoạch hiện tại") from error
        return {"template": t.model_dump()}

    # ---- lần chạy ------------------------------------------------------------------------------
    @app.get("/api/runs")
    def run_list() -> list[dict[str, Any]]:
        return manager().listing()

    def start(t: EventTemplate, key: str | None, user: str, parent: str | None = None) -> JSONResponse:
        if config.problem and not fake:
            raise HTTPException(503, config.problem)
        run_id, _ = manager().create(t, key, parent, db.user(user))
        run = manager().live.get(run_id)
        return JSONResponse({"run_id": run_id, "status": run.status if run else "FINISHED", "stream_url": f"/api/runs/{run_id}/stream?after=0"}, 202)

    @app.post("/api/runs", status_code=202)
    async def run_create(body: RunRequest, idempotency_key: str | None = Header(None, max_length=100), user: str = Depends(named)) -> JSONResponse:
        return start(parse(body.template), idempotency_key, user)

    @app.post("/api/runs/{run_id}/fork", status_code=202)
    async def fork(run_id: str, body: ForkRequest, idempotency_key: str | None = Header(None, max_length=100), user: str = Depends(named)) -> JSONResponse:
        t = parse(body.template) if body.template else manager().template(run_id)
        if body.reuse_incidents:
            data = manager().metrics(run_id)
            if data is None:
                raise Conflict("Lần chạy gốc chưa có báo cáo nên chưa lấy lại được sự cố")
            known = {i.id for i in t.incidents}
            again = [Incident(id=s["id"], title=s["title"], day=s["day"], time=s["time"], effects=s["effects"], only_if_running=s["only_if_running"]) for s in data["scenarios"] if s["id"] not in known]
            t = parse({**t.model_dump(), "incidents": [i.model_dump() for i in [*t.incidents, *again]], "chaos": {**t.chaos.model_dump(), "mode": "fixed"}})
        return start(t, idempotency_key, user, run_id)

    @app.get("/api/runs/{run_id}/template")
    def run_template(run_id: str) -> dict[str, Any]:
        return manager().template(run_id).model_dump()

    @app.get("/api/runs/{run_id}/state")
    def run_state(run_id: str) -> dict[str, Any]:
        row, run = manager().row(run_id), manager().live.get(run_id)
        if run:
            return run.snapshot() | {"progress": manager().progress(run_id), "user": row["user"]}
        return (json.loads(row["state"]) if row["state"] else {"run_id": run_id, "as_of_seq": manager().journal(run_id).seq}) | {"status": row["status"], "user": row["user"]}

    @app.get("/api/runs/{run_id}/events")
    def run_events(run_id: str, after: int = 0, limit: int = 500) -> dict[str, Any]:
        journal = manager().journal(run_id)
        page = journal.events[max(0, after):max(0, after) + min(max(limit, 1), 1000)]
        return {"events": [journal.public(e) for e in page], "last_seq": journal.seq, "closed": journal.closed}

    @app.get("/api/runs/{run_id}/stream")
    async def run_stream(run_id: str, after: int = 0, last_event_id: str | None = Header(None)) -> StreamingResponse:
        journal = manager().journal(run_id)
        cursor = max(0, after, int(last_event_id) if last_event_id and last_event_id.isdigit() else 0)

        async def body():
            yield "retry: 1500\n\n"
            async for event in journal.stream(cursor):
                yield ": ping\n\n" if event is None else f"id: {event['seq']}\ndata: {dump(event)}\n\n"
            yield "event: end\ndata: {}\n\n"
        return StreamingResponse(body(), media_type="text/event-stream", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

    def of_type(run_id: str, *names: str) -> list[dict[str, Any]]:
        journal = manager().journal(run_id)
        return [journal.public(e) for e in journal.events if e["event_type"] in names]

    @app.get("/api/runs/{run_id}/agents")
    def run_agents(run_id: str) -> list[dict[str, Any]]:
        return [e["payload"] for e in of_type(run_id, "SESSION_SPAWNED")]

    @app.get("/api/runs/{run_id}/tasks")
    def run_tasks(run_id: str) -> list[dict[str, Any]]:
        rows: dict[str, dict[str, Any]] = {}
        for e in of_type(run_id, "TASK_CREATED", "TASK_UPDATED"):
            rows.setdefault(e["payload"]["task_id"], {}).update(e["payload"])
        return list(rows.values())

    @app.get("/api/runs/{run_id}/discussions")
    def run_discussions(run_id: str) -> list[dict[str, Any]]:
        rows = {e["discussion_id"]: {"id": e["discussion_id"], **e["payload"], "messages": 0} for e in of_type(run_id, "DISCUSSION_OPENED")}
        for e in of_type(run_id, "MESSAGE_SENT", "DISCUSSION_CLOSED"):
            row = rows[e["discussion_id"]]
            if e["event_type"] == "MESSAGE_SENT":
                row["messages"] += 1
            else:
                row["outcome"] = e["payload"]["outcome"]
        return list(rows.values())

    @app.get("/api/runs/{run_id}/discussions/{did}/messages")
    def run_messages(run_id: str, did: str) -> list[dict[str, Any]]:
        return [{"seq": e["seq"], "sim_s": e["sim_s"], **e["payload"]} for e in of_type(run_id, "MESSAGE_SENT") if e.get("discussion_id") == did]

    @app.post("/api/runs/{run_id}/{command}", status_code=202)
    async def control(run_id: str, command: str, body: dict[str, Any] | None = None, user: str = Depends(named)) -> dict[str, Any]:
        if command not in ("pause", "resume", "step", "stop", "incidents"):
            raise HTTPException(404, "Không có lệnh này")
        run = mine(run_id, user)
        if command == "pause":
            if run.status not in ("RUNNING", "WAITING_HUMAN"):
                raise Conflict("Chỉ tạm dừng được khi đang chạy")
            run.pause()
        elif command == "resume":
            if not run.pause_requested:
                raise Conflict("Lần chạy không ở trạng thái tạm dừng")
            run.resume()
        elif command == "step":
            if run.status != "PAUSED":
                raise Conflict("Hãy tạm dừng trước khi chạy từng bước")
            run.step_once()
        elif command == "stop":
            run.stop()
        else:
            try:
                request = IncidentRequest.model_validate(body or {})
            except ValidationError as error:
                raise HTTPException(422, {"errors": explain(error)}) from error
            at = run.engine.now + request.in_minutes * 60
            for effect in request.effects:
                problem = run.engine.effect_problem(effect, at)
                if problem:
                    raise HTTPException(422, {"errors": [problem]})
            sid = run.next_id("manual")
            run.engine.schedule_incident(sid, request.title, "manual", at, request.effects)
            run.scenarios_manual.append({"id": sid, "title": request.title, "reason": "Người dùng thêm", "at": at, "effects": [e.model_dump(exclude_none=True) for e in request.effects]})
            run.log("MANUAL_INCIDENT_SCHEDULED", {"title": request.title, "at": at}, source="human")
        return {"run_id": run_id, "command": command, "status": run.status}

    @app.post("/api/runs/{run_id}/decisions/{pid}/{answer}", status_code=202)
    async def decide(run_id: str, pid: str, answer: str, body: DecisionRequest, user: str = Depends(named)) -> dict[str, Any]:
        if answer not in ("approve", "reject"):
            raise HTTPException(404, "Không có lệnh này")
        run = mine(run_id, user)
        try:
            run.human_decision(pid, answer == "approve", body.reason)
        except ValueError as error:
            raise Conflict(str(error)) from error
        return {"proposal_id": pid, "status": run.proposals[pid].status}

    @app.get("/api/runs/{run_id}/report")
    async def report(run_id: str) -> dict[str, Any]:
        data = manager().metrics(run_id)
        if data is None:
            raise HTTPException(404, "Chưa có báo cáo cho lần chạy này")
        if "deep" in data:  # đã phân tích sẵn, không phải xếp hàng sau lượt phân tích của người khác
            return await asyncio.to_thread(manager().insights, run_id)
        async with check_lock:
            return await asyncio.to_thread(manager().insights, run_id)

    @app.get("/api/runs/{run_id}/report.{kind}")
    async def report_file(run_id: str, kind: str, print: int = 0) -> Any:
        if kind not in ("md", "html", "docx"):
            raise HTTPException(404, "Chưa có báo cáo cho lần chạy này")
        data = await report(run_id)
        blocks = document(data, manager().template(run_id), manager().journal(run_id).events)
        if kind == "docx":
            return Response(to_docx(blocks), media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document", headers={"Content-Disposition": f'attachment; filename="bao-cao-{run_id}.docx"'})
        return PlainTextResponse(to_markdown(blocks), media_type="text/markdown") if kind == "md" else HTMLResponse(to_page(blocks, autoprint=bool(print)))

    @app.get("/api/compare")
    def compare(a: str, b: str) -> dict[str, Any]:
        rows = []
        for run_id in (a, b):
            data = manager().metrics(run_id)
            if data is None:
                raise HTTPException(404, f"{run_id} chưa có báo cáo")
            rows.append({k: data[k] for k in ("run_id", "name", "seed", "chaos_mode", "result", "scenarios", "agents", "insight")} | {"layer1": {k: data["layer1"][k] for k in ("on_plan_rate", "checks")}})
        before, after = (manager().template(x).model_dump() for x in (a, b))
        for r, plan in zip(rows, (before, after)):  # sự cố có sẵn trong kế hoạch cộng sự cố Chaos hoặc người dùng đặt thêm
            r["initial"] = sorted({i["title"] for i in plan["incidents"]} | {s["title"] for s in r["scenarios"]})
        changes = []

        def walk(x: Any, y: Any, path: str) -> None:
            if isinstance(x, dict) and isinstance(y, dict):
                for k in x.keys() | y.keys():
                    walk(x.get(k), y.get(k), f"{path}.{k}" if path else k)
            elif isinstance(x, list) and isinstance(y, list) and all(isinstance(i, dict) and "id" in i for i in [*x, *y]):
                walk({i["id"]: i for i in x}, {i["id"]: i for i in y}, path)
            elif x != y:
                changes.append({"path": path, "before": x, "after": y})
        walk({k: v for k, v in before.items() if k not in ("incidents", "chaos", "id", "name")}, {k: v for k, v in after.items() if k not in ("incidents", "chaos", "id", "name")}, "")
        return {"a": rows[0], "b": rows[1], "changes": sorted(changes, key=lambda c: c["path"])[:60], "fair": rows[0]["seed"] == rows[1]["seed"] and rows[0]["initial"] == rows[1]["initial"]}

    # ---- trang web đã build ----------------------------------------------------------------------
    dist = root / "frontend" / "dist"

    @app.get("/{path:path}", include_in_schema=False)
    def site(path: str) -> Any:
        if path.startswith("api/"):
            raise HTTPException(404, "Không có đường dẫn này")
        target = (dist / path).resolve()
        if path and target.is_relative_to(dist.resolve()) and target.is_file():
            return FileResponse(target)
        if not (dist / "index.html").exists():
            return PlainTextResponse("Chưa build giao diện. Chạy: make build", 503)
        return FileResponse(dist / "index.html", headers={"Cache-Control": "no-store"})

    return app


def server() -> FastAPI:
    """Điểm vào cho uvicorn. CAMPUS_FAKE_MODEL chỉ để kiểm thử giao diện và luôn hiện cảnh báo trên web."""
    if os.environ.get("CAMPUS_FAKE_MODEL") == "1":
        import sys
        sys.path.insert(0, str(ROOT / "backend" / "tests"))
        from fake_model import fake_factory
        return create_app(client_factory=fake_factory(delay=0.6), fake=True, data=ROOT / "runs-fake")
    return create_app()
