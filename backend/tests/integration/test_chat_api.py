"""Chat: retrieval over the deal, a streamed answer, citations checked after the stream."""

import json

import pytest

from app.api import chat as chat_api
from app.llm.fake_client import FakeProvider, FakeReply
from tests.integration.helpers import drain, submit_deck
from tests.support.scripts import ARR_QUOTE, acme_script


def _events(body: str) -> list[tuple[str, object]]:
    events = []
    for block in body.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines())
        events.append((lines["event"], json.loads(lines["data"])))
    return events


@pytest.fixture
def chat_answer(monkeypatch):
    def use(text: str, *, fail: bool = False):
        def script(request):
            if fail:
                raise RuntimeError("provider down")
            return FakeReply(text=text)

        monkeypatch.setattr(chat_api, "chat_provider_override", FakeProvider(script=script))

    return use


def _deal_conversation(analyst):
    result = submit_deck(analyst.firm.id)
    drain(acme_script())
    conversation = analyst.client.post(f"/api/v1/deals/{result.deal.id}/conversations").json()
    return result.deal.id, conversation["id"]


def test_a_streamed_answer_with_checked_citations(member, chat_answer):
    analyst = member()
    deal_id, conversation_id = _deal_conversation(analyst)
    chat_answer(f'ARR is $2.0M [K1: "{ARR_QUOTE}"]. Churn is 1% [K1: "churn is 1%"].')
    response = analyst.client.post(
        f"/api/v1/conversations/{conversation_id}/messages", json={"content": "What is ARR?"}
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = _events(response.text)
    kinds = [kind for kind, _ in events]
    assert kinds.count("token") > 1 and kinds[-2:] == ["citations", "done"]
    streamed = "".join(data["text"] for kind, data in events if kind == "token")
    assert streamed.startswith("ARR is $2.0M")
    citations = events[-2][1]
    assert [c["verified"] for c in citations] == [True, False]
    assert citations[0]["page"] == 2 and citations[0]["quote"] == ARR_QUOTE

    stored = analyst.client.get(f"/api/v1/conversations/{conversation_id}").json()
    assert [m["role"] for m in stored["messages"]] == ["user", "assistant"]
    assert stored["title"] == "What is ARR?"
    assert stored["messages"][1]["citations"][0]["verified"] is True
    listed = analyst.client.get(f"/api/v1/deals/{deal_id}/conversations").json()
    assert [c["id"] for c in listed] == [conversation_id]


def test_retrieval_uses_the_question(member, chat_answer):
    analyst = member()
    _, conversation_id = _deal_conversation(analyst)
    seen = {}

    def script(request):
        seen["text"] = request.user_text
        return FakeReply(text="The CEO is Dana Whitfield.")

    chat_api.chat_provider_override = FakeProvider(script=script)
    try:
        analyst.client.post(
            f"/api/v1/conversations/{conversation_id}/messages",
            json={"content": "Who is the CEO and what did they do before?"},
        )
    finally:
        chat_api.chat_provider_override = None
    assert "Dana Whitfield" in seen["text"]
    assert "Who is the CEO" in seen["text"]


def test_a_failed_stream_reports_an_error_event(member, chat_answer):
    analyst = member()
    _, conversation_id = _deal_conversation(analyst)
    chat_answer("", fail=True)
    events = _events(
        analyst.client.post(
            f"/api/v1/conversations/{conversation_id}/messages", json={"content": "ARR?"}
        ).text
    )
    assert events[-1][0] == "error"
    stored = analyst.client.get(f"/api/v1/conversations/{conversation_id}").json()
    assert stored["messages"][-1]["status"] == "failed"


def test_conversations_are_private_to_their_user(member, chat_answer):
    analyst = member()
    _, conversation_id = _deal_conversation(analyst)
    colleague = member("partner", firm=analyst.firm)
    assert colleague.client.get(f"/api/v1/conversations/{conversation_id}").status_code == 404


def test_chat_rate_limit(member, chat_answer):
    from app.config import Settings, get_settings
    from app.main import app

    analyst = member()
    _, conversation_id = _deal_conversation(analyst)
    chat_answer("Fine.")
    limited = Settings(chat_messages_per_user_per_hour=1)
    app.dependency_overrides[get_settings] = lambda: limited
    try:
        url = f"/api/v1/conversations/{conversation_id}/messages"
        assert analyst.client.post(url, json={"content": "One"}).status_code == 200
        assert analyst.client.post(url, json={"content": "Two"}).status_code == 429
    finally:
        app.dependency_overrides.clear()
