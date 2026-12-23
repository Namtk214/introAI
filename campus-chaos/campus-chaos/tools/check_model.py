"""Kiểm tra key, model, streaming và gọi công cụ. Tốn một lần gọi model rất ngắn."""
import json, pathlib, time, urllib.error, urllib.request

root = pathlib.Path(__file__).resolve().parent.parent
env = dict(l.split("=", 1) for l in (root / ".env").read_text().splitlines() if "=" in l and not l.startswith("#"))
base, model = env["MODEL_BASE_URL"].rstrip("/"), env["MODEL_ID"]
headers = {"Authorization": f"Bearer {env['MODEL_API_KEY']}", "Content-Type": "application/json"}


def call(path, body=None):
    data = json.dumps(body).encode() if body else None
    try:
        return urllib.request.urlopen(urllib.request.Request(base + path, data, headers), timeout=60)
    except urllib.error.HTTPError as e:
        raise SystemExit(f"{path}: HTTP {e.code} {e.read().decode()[:400]}")


models = json.load(call("/models"))["data"]
print("Model gọi được công cụ:", sorted({m["id"] for m in models if m.get("capabilities", {}).get("function_calling")}))
print("Có", model, "trong danh sách:", any(m["id"] == model for m in models))

tool = {"type": "function", "function": {"name": "send_message", "description": "Gửi tin cho một ban khác.", "parameters": {
    "type": "object", "properties": {"recipient": {"type": "string", "enum": ["hr", "finance"]}, "content": {"type": "string"}}, "required": ["recipient", "content"]}}}
start = time.monotonic()
response = call("/chat/completions", {"model": model, "stream": True, "max_tokens": 300, "tools": [tool], "messages": [
    {"role": "system", "content": "Bạn là trưởng ban Hậu cần. Trao đổi với ban khác bằng công cụ send_message."},
    {"role": "user", "content": "Có 24 khách đang chờ check-in. Hỏi ban Nhân sự xem còn ai rảnh không."}]})
calls, usage, served, chunks = [], None, None, 0
for raw in response:
    line = raw.decode().strip()
    if not line.startswith("data:") or line == "data: [DONE]":
        continue
    chunk = json.loads(line[5:])
    chunks += 1
    served, usage = chunk.get("model", served), chunk.get("usage") or usage
    for choice in chunk.get("choices", []):
        calls += [c["function"] for c in choice["delta"].get("tool_calls") or []]
print(f"Model trả lời: {served}, {chunks} mảnh stream, {time.monotonic() - start:.1f}s, token: {usage}")
print("Lời gọi công cụ:", json.dumps(calls, ensure_ascii=False))
raise SystemExit(0 if calls else "Model không gọi công cụ")
