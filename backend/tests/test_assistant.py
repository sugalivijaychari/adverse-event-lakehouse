"""AI assistant: the tool loop (with a fake Claude client) and visitor hashing."""
from types import SimpleNamespace as NS

import pytest

from app import assistant, sql_console
from app.assistant import usage


def _usage():
    return NS(input_tokens=10, output_tokens=5, cache_read_input_tokens=100, cache_creation_input_tokens=0)


class FakeClient:
    """Replays scripted responses and records what the app sent."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []
        self.beta = NS(messages=NS(create=self._create))

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        return self.responses.pop(0)


def tool_call(query, block_id="t1"):
    return NS(stop_reason="tool_use", usage=_usage(),
              content=[NS(type="tool_use", id=block_id, input={"query": query})])


def final(text):
    return NS(stop_reason="end_turn", usage=_usage(), content=[NS(type="text", text=text)])


@pytest.fixture
def fake_sql(monkeypatch):
    def run_query(q):
        if "bad" in q:
            raise sql_console.QueryError('column "bad" does not exist')
        return {"columns": ["n"], "rows": [[5]], "row_count": 1, "truncated": False, "elapsed_ms": 1}
    monkeypatch.setattr(assistant.sql_console, "run_query", run_query)


def test_sql_question_runs_the_query_and_answers(monkeypatch, fake_sql):
    client = FakeClient([tool_call("SELECT count(*) AS n FROM gold.ae_case"), final("There are 5 cases.")])
    monkeypatch.setattr(assistant, "_anthropic", lambda: client)
    out = assistant.ask_sql("How many cases?")
    assert out["answer"] == "There are 5 cases."
    assert out["sql"] == "SELECT count(*) AS n FROM gold.ae_case"
    assert out["result"]["rows"] == [[5]]
    # The query result went back to Claude as a tool_result for the same tool_use id.
    sent = client.calls[1]["messages"][-1]["content"][0]
    assert sent["type"] == "tool_result" and sent["tool_use_id"] == "t1"
    # The project knowledge is marked for prompt caching.
    assert client.calls[0]["system"][0]["cache_control"] == {"type": "ephemeral"}


def test_failed_query_is_reported_back_so_claude_can_fix_it(monkeypatch, fake_sql):
    client = FakeClient([tool_call("SELECT bad FROM x"), tool_call("SELECT 5 AS n", "t2"), final("5.")])
    monkeypatch.setattr(assistant, "_anthropic", lambda: client)
    out = assistant.ask_sql("q")
    assert [q.get("error") is not None for q in out["queries"]] == [True, False]
    assert out["sql"] == "SELECT 5 AS n"                    # the last query that worked
    error_result = client.calls[1]["messages"][-1]["content"][0]
    assert error_result["is_error"] is True and "does not exist" in error_result["content"]


def test_refusal_gives_a_polite_answer(monkeypatch):
    refusal = NS(stop_reason="refusal", usage=_usage(), content=[])
    monkeypatch.setattr(assistant, "_anthropic", lambda: FakeClient([refusal]))
    assert "can't help" in assistant.chat([{"role": "user", "content": "x"}])["answer"]


def test_too_many_steps_stops(monkeypatch, fake_sql):
    client = FakeClient([tool_call("SELECT 1", f"t{i}") for i in range(assistant.MAX_STEPS)])
    monkeypatch.setattr(assistant, "_anthropic", lambda: client)
    with pytest.raises(assistant.AssistantError):
        assistant.ask_sql("q")


def test_visitor_is_the_address_cloudfront_saw_and_is_hashed():
    spoofed = usage.client_hash("1.1.1.1, 203.0.113.9, 130.176.0.1", "172.18.0.5")
    real = usage.client_hash("203.0.113.9, 130.176.0.1", "172.18.0.5")
    assert spoofed == real                                   # a forged first entry changes nothing
    assert "203.0.113.9" not in real and len(real) == 16     # stored as a hash, not the address
    assert usage.valid_session("0b6c1f7e-3a7e-4c8e-9d5a-2f1e8a9b7c6d")
    assert not usage.valid_session("x") and not usage.valid_session("bad id with spaces")
