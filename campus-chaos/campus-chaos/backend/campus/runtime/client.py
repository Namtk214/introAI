"""Client gọi model theo chuẩn chat/completions (Mistral và các nhà cung cấp tương thích), dùng cho OpenHarness.

Tự viết thay vì dùng client có sẵn để giới hạn đúng số lần thử lại và đếm mọi lần gọi.
"""
from __future__ import annotations

import asyncio
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, AsyncIterator, Protocol

import httpx
from openharness.api.client import ApiMessageCompleteEvent, ApiMessageRequest, ApiRetryEvent, ApiStreamEvent
from openharness.api.usage import UsageSnapshot
from openharness.engine.messages import ConversationMessage, TextBlock, ToolResultBlock, ToolUseBlock

RETRYABLE = {408, 409, 429, 500, 502, 503, 504, 529}


@dataclass(frozen=True)
class ModelConfig:
    model: str
    api_key: str
    base_url: str

    @property
    def problem(self) -> str | None:
        missing = [n for n, v in (("MODEL_ID", self.model), ("MODEL_API_KEY", self.api_key)) if not v]
        return f"Thiếu {', '.join(missing)} trong file .env" if missing else None


def load_config(root: Path) -> ModelConfig:
    values: dict[str, str] = {}
    env = root / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                name, value = line.split("=", 1)
                values[name.strip()] = value.strip().strip('"')
    get = lambda n: os.environ.get(n) or values.get(n, "")  # noqa: E731
    return ModelConfig(get("MODEL_ID"), get("MODEL_API_KEY"), get("MODEL_BASE_URL") or "https://api.mistral.ai/v1")


class ModelError(RuntimeError):
    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class Meter(Protocol):
    def begin(self) -> str: ...
    def end(self, invocation: str, ok: bool, usage: UsageSnapshot | None, model: str | None, error: str | None) -> None: ...


def to_wire(request: ApiMessageRequest) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = [{"role": "system", "content": request.system_prompt}] if request.system_prompt else []
    for m in request.messages:
        if m.role == "assistant":
            row: dict[str, Any] = {"role": "assistant", "content": m.text}
            if m.tool_uses:
                row["tool_calls"] = [{"id": t.id, "type": "function", "function": {"name": t.name, "arguments": json.dumps(t.input, ensure_ascii=False)}} for t in m.tool_uses]
            rows.append(row)
            continue
        rows += [{"role": "tool", "tool_call_id": b.tool_use_id, "content": b.content} for b in m.content if isinstance(b, ToolResultBlock)]
        if m.text:
            rows.append({"role": "user", "content": m.text})
    return rows


class ChatClient:
    """Một client cho mỗi phiên; dùng chung kết nối HTTP."""

    def __init__(self, http: httpx.AsyncClient, config: ModelConfig, meter: Meter, timeout_s: float, max_retries: int) -> None:
        self.http, self.config, self.meter = http, config, meter
        self.timeout_s, self.max_retries = timeout_s, max_retries

    async def stream_message(self, request: ApiMessageRequest) -> AsyncIterator[ApiStreamEvent]:
        if request.model != self.config.model:
            raise ModelError(f"Yêu cầu dùng model '{request.model}' khác cấu hình")
        attempt = 0
        while True:
            invocation = self.meter.begin()
            try:
                async with asyncio.timeout(self.timeout_s):
                    message, usage, served, stop = await self._once(request)
            except (ModelError, httpx.HTTPError, TimeoutError) as error:
                status = getattr(error, "status", None)
                text = str(error) or type(error).__name__
                self.meter.end(invocation, False, None, None, text)
                if attempt >= self.max_retries or (status is not None and status not in RETRYABLE):
                    raise ModelError(text, status) from error
                delay = 8.0 if status == 429 else 2.0
                attempt += 1
                yield ApiRetryEvent(text, attempt, self.max_retries + 1, delay)
                await asyncio.sleep(delay)
                continue
            except asyncio.CancelledError:
                self.meter.end(invocation, False, None, None, "Bị dừng")
                raise
            self.meter.end(invocation, True, usage, served, None)
            yield ApiMessageCompleteEvent(message, usage, stop)
            return

    async def _once(self, request: ApiMessageRequest) -> tuple[ConversationMessage, UsageSnapshot, str | None, str | None]:
        body: dict[str, Any] = {"model": request.model, "messages": to_wire(request), "max_tokens": request.max_tokens, "stream": True}
        if request.tools:
            body["tools"] = [{"type": "function", "function": {"name": t["name"], "description": t["description"], "parameters": t["input_schema"]}} for t in request.tools]
        text, calls, usage, served, stop = "", {}, UsageSnapshot(), None, None
        headers = {"Authorization": f"Bearer {self.config.api_key}"}
        async with self.http.stream("POST", self.config.base_url.rstrip("/") + "/chat/completions", json=body, headers=headers) as response:
            if response.status_code != 200:
                detail = (await response.aread()).decode(errors="replace")[:300]
                raise ModelError(f"HTTP {response.status_code}: {detail}", response.status_code)
            async for line in response.aiter_lines():
                if not line.startswith("data:") or line[5:].strip() == "[DONE]":
                    continue
                chunk = json.loads(line[5:])
                served = chunk.get("model") or served
                if chunk.get("usage"):
                    usage = UsageSnapshot(input_tokens=chunk["usage"].get("prompt_tokens") or 0, output_tokens=chunk["usage"].get("completion_tokens") or 0)
                for choice in chunk.get("choices") or []:
                    stop = choice.get("finish_reason") or stop
                    delta = choice.get("delta") or {}
                    content = delta.get("content")
                    if isinstance(content, str):
                        text += content
                    elif isinstance(content, list):  # bỏ phần suy luận nội bộ, chỉ giữ văn bản
                        text += "".join(part.get("text", "") for part in content if part.get("type") == "text")
                    for call in delta.get("tool_calls") or []:
                        slot = calls.setdefault(call.get("index", len(calls)), {"id": "", "name": "", "args": ""})
                        slot["id"] = call.get("id") or slot["id"]
                        fn = call.get("function") or {}
                        slot["name"] += fn.get("name") or ""
                        arguments = fn.get("arguments") or ""
                        slot["args"] += arguments if isinstance(arguments, str) else json.dumps(arguments)
        blocks: list[Any] = [TextBlock(text=text)] if text.strip() else []
        for slot in calls.values():
            try:
                arguments = json.loads(slot["args"] or "{}")
            except json.JSONDecodeError:
                arguments = {"_invalid_json": slot["args"][:200]}
            blocks.append(ToolUseBlock(**({"id": slot["id"]} if slot["id"] else {}), name=slot["name"], input=arguments if isinstance(arguments, dict) else {}))
        return ConversationMessage(role="assistant", content=blocks), usage, served, stop
