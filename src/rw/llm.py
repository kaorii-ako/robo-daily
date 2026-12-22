import time
from datetime import datetime

import httpx
from pydantic import ValidationError

from rw import snapshot
from rw.config import secret, settings


class WriterFailed(Exception):
    pass


_last_call = 0.0
_busy = set()
_refused = set()


def throttle(per_minute):
    global _last_call
    wait = _last_call + 60 / per_minute - time.monotonic()
    if wait > 0:
        time.sleep(wait)
    _last_call = time.monotonic()


def flat_schema(shape):
    schema = shape.model_json_schema()
    definitions = schema.pop("$defs", {})

    def expand(node):
        if isinstance(node, dict):
            if "$ref" in node:
                return expand(definitions[node["$ref"].split("/")[-1]])
            return {k: expand(v) for k, v in node.items() if k not in ("title", "default")}
        return [expand(v) for v in node] if isinstance(node, list) else node

    return expand(schema)


def ask_gemini(prompt, system, shape):
    options, key = settings()["writer"], secret("GEMINI_API_KEY")
    if not key:
        raise WriterFailed("ยังไม่ได้ตั้งค่า GEMINI_API_KEY")
    body = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "responseJsonSchema": flat_schema(shape),
            "thinkingConfig": {"thinkingLevel": "low"},
        },
    }
    problems = []
    for attempt in range(options["tries_per_model"]):
        if attempt:
            time.sleep(10 * attempt)
        for model in sorted(options["models"], key=lambda name: name in _busy):
            if model in _refused:
                continue
            throttle(options["requests_per_minute"])
            try:
                reply = httpx.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                    headers={"x-goog-api-key": key}, json=body, timeout=options["timeout_s"],
                )
            except httpx.TimeoutException:
                problems.append(f"{model}: หมดเวลา")
                _busy.add(model)
                continue
            if reply.status_code == 200:
                try:
                    parts = reply.json()["candidates"][0]["content"]["parts"]
                    return shape.model_validate_json("".join(p.get("text", "") for p in parts)), model
                except (KeyError, IndexError, ValidationError) as error:
                    problems.append(f"{model}: รูปแบบคำตอบผิด ({type(error).__name__})")
                    continue
            problems.append(f"{model}: HTTP {reply.status_code}")
            _busy.add(model)
            if reply.status_code not in (429, 500, 503) or "PerDay" in reply.text:
                _refused.add(model)
    raise WriterFailed("; ".join(problems))


def ask_local(prompt, system, shape):
    options = settings()["reader"]
    reply = httpx.post(
        f"{options['url']}/v1/chat/completions",
        json={
            "model": options["model"],
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            "response_format": {"type": "json_schema", "json_schema": {"name": "reply", "schema": flat_schema(shape)}},
            "chat_template_kwargs": {"enable_thinking": False},
            "temperature": 0,
            "max_tokens": 3500,
        },
        timeout=180,
    )
    reply.raise_for_status()
    return shape.model_validate_json(reply.json()["choices"][0]["message"]["content"]), options["model"]


def generate(edition, task, prompt, system, shape, provider=None):
    provider = provider or settings()["writer"]["provider"]
    if provider == "fixture":
        saved = snapshot.read(edition, f"llm-{task}.json")
        if saved is None:
            raise WriterFailed(f"ไม่มีคำตอบที่บันทึกไว้สำหรับ {task}")
        return shape.model_validate(saved["output"]), saved["model"]
    return {"gemini": ask_gemini, "local": ask_local}[provider](prompt, system, shape)


def keep(edition, task, output, model):
    snapshot.write(edition, f"llm-{task}.json", {
        "model": model, "at": datetime.now().isoformat(timespec="seconds"), "output": output.model_dump(mode="json"),
    })
