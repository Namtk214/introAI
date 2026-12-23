"""Chạy bộ thí nghiệm qua web server đang mở, cùng đường với nút Bắt đầu.

python experiments/run_suite.py --seeds 42              # chạy thử, mỗi case một lần
python experiments/run_suite.py --seeds 43 44           # phần còn lại
python experiments/run_suite.py --check                 # chỉ kiểm tra cấu hình, không gọi AI
Chạy lại lệnh cũ sẽ tiếp tục phần còn thiếu, không tạo trùng. Lần chạy hỏng vẫn được giữ trong bảng.
"""
from __future__ import annotations

import argparse
import csv
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock
from typing import Any
from urllib.parse import quote

import httpx
import yaml
from common import HERE, digest, load, preflight, resolve

COLUMNS = ["suite_id", "config_id", "seed", "attempt", "run_id", "model_id", "config_hash", "status", "started_at", "finished_at", "termination_reason", "path"]
DONE = ("FINISHED", "FAILED", "STOPPED")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--suite", default=str(HERE / "suite.yaml"))
    p.add_argument("--seeds", nargs="+", type=int)
    p.add_argument("--cases", nargs="+")
    p.add_argument("--attempt", type=int, default=1, help="tăng lên để chạy lại cả nhóm sau khi sửa lỗi")
    p.add_argument("--url", default="http://127.0.0.1:8000")
    p.add_argument("--check", action="store_true")
    p.add_argument("--fake", action="store_true", help="cho phép model giả; kết quả để riêng")
    a = p.parse_args()
    suite = load(Path(a.suite))
    jobs = [(c, s) for s in (a.seeds or suite["seeds"]) for c in suite["cases"] if not a.cases or c["id"] in a.cases]
    plans = {}
    for c, s in jobs:
        t = resolve(suite, c, s)
        preflight(t, len(t.incidents))
        plans[c["id"], s] = t
    print(f"Cấu hình hợp lệ: {len(jobs)} lần chạy")
    if a.check:
        return
    http = httpx.Client(base_url=a.url, timeout=60, headers={"X-User": quote("Thí nghiệm")})
    meta = http.get("/api/meta").json()
    fake = meta["fake"]
    if fake != a.fake:
        sys.exit("Máy chủ đang dùng model giả. Thêm --fake nếu đúng ý" if fake else "Máy chủ đang dùng AI thật, bỏ --fake")
    out = HERE / "results" / (suite["suite_id"] + ("-fake" if fake else ""))
    out.mkdir(parents=True, exist_ok=True)
    index = out / "run_index.csv"
    rows: dict[tuple[str, str, str], dict[str, Any]] = {}
    if index.exists():
        with index.open(encoding="utf-8") as f:
            rows = {(r["config_id"], r["seed"], r["attempt"]): r for r in csv.DictReader(f)}
    lock = Lock()

    def save(row: dict[str, Any]) -> None:
        with lock:
            rows[row["config_id"], str(row["seed"]), str(row["attempt"])] = row
            tmp = index.with_suffix(".tmp")
            with tmp.open("w", encoding="utf-8", newline="") as f:
                w = csv.DictWriter(f, COLUMNS)
                w.writeheader()
                w.writerows(sorted(rows.values(), key=lambda r: (str(r["config_id"]), str(r["seed"]), str(r["attempt"]))))
            tmp.replace(index)
            resolved = out / "manifest_resolved.yaml"
            known = load(resolved) if resolved.exists() else {}
            known[f"{row['config_id']}-{row['seed']}-{row['attempt']}"] = {"config_hash": row["config_hash"], "plan": plans[row["config_id"], int(row["seed"])].model_dump(mode="json")}
            resolved.write_text(yaml.safe_dump(known, allow_unicode=True, sort_keys=False), encoding="utf-8")

    def one(job: tuple[dict[str, Any], int]) -> None:
        case, seed = job
        t = plans[case["id"], seed]
        old = rows.get((case["id"], str(seed), str(a.attempt)))
        if old and old["status"] in DONE:
            if old["config_hash"] != digest(t):
                print(f"{case['id']} seed {seed}: cấu hình đã đổi sau lần chạy cũ, dùng --attempt {a.attempt + 1}")
            return
        key = f"{suite['suite_id']}-{case['id']}-{seed}-{a.attempt}-{digest(t)}"
        while True:
            r = http.post("/api/runs", json={"template": t.model_dump(mode="json")}, headers={"Idempotency-Key": key})
            if r.status_code != 409:
                break
            time.sleep(5)
        r.raise_for_status()
        run_id = r.json()["run_id"]
        row = {"suite_id": suite["suite_id"], "config_id": case["id"], "seed": seed, "attempt": a.attempt, "run_id": run_id, "config_hash": digest(t), "status": "RUNNING", "path": f"{'runs-fake' if fake else 'data'}/eventlab.db"}
        while True:
            info = next(x for x in http.get("/api/runs").json() if x["run_id"] == run_id)
            row |= {"model_id": info["model"], "started_at": info["created"], "status": info["status"]}
            if info["status"] in (*DONE, "WAITING_HUMAN"):
                break
            time.sleep(1 if fake else 5)
        last = http.get(f"/api/runs/{run_id}/state").json()
        row |= {"finished_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "termination_reason": last.get("error") or row["status"]}
        save(row)
        print(f"{case['id']} seed {seed}: {row['status']} {run_id}", flush=True)

    with ThreadPoolExecutor(2) as pool:  # máy chủ cho tối đa hai lần chạy cùng lúc
        for f in [pool.submit(one, j) for j in jobs]:
            f.result()


if __name__ == "__main__":
    main()
