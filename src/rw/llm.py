import hashlib
import time
from datetime import datetime

import httpx
from pydantic import ValidationError
from sqlalchemy import func, select

from rw import snapshot
from rw.config import secret, settings, today
from rw.db import ModelCall, session


class WriterFailed(Exception):
    pass


_last_call = 0.0
_busy = set()
_refused = set()
DAILY = "โควตารายวันหมด"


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


def ask_gemini(prompt, system, shape, run_id=None, task="", version="1"):
    run_id = run_id or f"{today()}-other"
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
    problems, refused = [], out_of_quota(run_id)

    def noted(model, began, output="", error=None):
        log(run_id, task, "gemini", model, version, system + prompt, time.monotonic() - began, output, error)
        if error:
            problems.append(f"{model}: {error}")

    for attempt in range(options["tries_per_model"]):
        if attempt:
            time.sleep(10 * attempt)
        for model in sorted(options["models"], key=lambda name: name in _busy):
            if model in refused:
                continue
            if limit_left(run_id) <= 0:
                raise WriterFailed("; ".join([*problems, f"ครบ {options['requests_per_run']} คำขอของรอบนี้แล้ว"]))
            throttle(options["requests_per_minute"])
            began = time.monotonic()
            try:
                reply = httpx.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                    headers={"x-goog-api-key": key}, json=body, timeout=options["timeout_s"],
                )
            except httpx.TimeoutException:
                noted(model, began, error="หมดเวลา")
                _busy.add(model)
                continue
            if reply.status_code == 200:
                try:
                    output = "".join(p.get("text", "") for p in reply.json()["candidates"][0]["content"]["parts"])
                    made = shape.model_validate_json(output)
                except (KeyError, IndexError, ValidationError) as error:
                    noted(model, began, reply.text[:20000], f"รูปแบบคำตอบผิด ({type(error).__name__})")
                    continue
                noted(model, began, output)
                return made, model
            daily = reply.status_code == 429 and "PerDay" in reply.text
            noted(model, began, error=f"HTTP {reply.status_code}" + (f" {DAILY}" if daily else ""))
            _busy.add(model)
            if daily or reply.status_code not in (429, 500, 503):
                refused.add(model)
    raise WriterFailed("; ".join(problems))


def ask_local(prompt, system, shape, run_id=None, task="", version="1"):
    options, began = settings()["reader"], time.monotonic()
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
    output = reply.json()["choices"][0]["message"]["content"]
    if run_id:
        log(run_id, task, "local", options["model"], version, system + prompt, time.monotonic() - began, "")
    return shape.model_validate_json(output), options["model"]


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


def out_of_quota(run_id):
    with session() as db:
        return _refused | set(db.scalars(select(ModelCall.model).where(ModelCall.run_id.startswith(run_id[:10]), ModelCall.provider == "gemini", ModelCall.error.contains(DAILY))))


def limit_left(run_id):
    with session() as db:
        used = db.scalar(select(func.count()).select_from(ModelCall).where(ModelCall.run_id == run_id, ModelCall.provider == "gemini"))
    return settings()["writer"]["requests_per_run"] - used


def log(run_id, task, provider, model, version, body, seconds, output="", error=None):
    with session() as db:
        db.add(ModelCall(run_id=run_id, task=task, provider=provider, model=model, prompt_version=version, input_hash=hashlib.sha256(body.encode()).hexdigest(), output=output, error=error, seconds=round(seconds, 2), at=datetime.now().astimezone().isoformat(timespec="seconds")))
        db.commit()
