import httpx
import pytest

from rw import llm
from rw.write.common import Block


@pytest.fixture
def gemini(monkeypatch):
    asked = []
    good = {"candidates": [{"content": {"parts": [{"text": '{"kind": "fact", "text": "ก", "fact_ids": [1]}'}]}}]}
    answers = {"gemini-3.8-flash": httpx.Response(429, text="GenerateRequestsPerDayPerProjectPerModel-FreeTier"),
               "gemini-3.7-flash": httpx.Response(503, text="busy")}

    def post(url, **_):
        model = url.split("/")[-1].split(":")[0]
        asked.append(model)
        return answers.get(model) or httpx.Response(200, json=good)

    monkeypatch.setattr(llm.httpx, "post", post)
    monkeypatch.setattr(llm, "secret", lambda name: "key")
    monkeypatch.setattr(llm, "throttle", lambda per_minute: None)
    monkeypatch.setattr(llm, "_busy", set())
    monkeypatch.setattr(llm, "_refused", set())
    return asked


def test_spent_and_busy_models_are_passed_over(gemini):
    assert llm.ask_gemini("p", "s", Block)[1] == "gemini-3.6-flash"
    assert gemini == ["gemini-3.8-flash", "gemini-3.7-flash", "gemini-3.6-flash"]
    llm.ask_gemini("p", "s", Block)
    assert gemini[3:] == ["gemini-3.6-flash"]
