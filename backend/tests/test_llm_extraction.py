"""LLM path without network or database: fallback, cache and normalisation.

Run from backend/:  python -m pytest -q
"""
import dataclasses
from datetime import date

import pytest

import app.extraction as extraction
from app.extraction.llm import CircuitBreaker

# What Claude returns for sample 01 (brand name and the reporter's own words).
CLAUDE_01 = dict(
    case_id="ae-2026-0142", report_type="initial", received_date="2026-11-04",
    reporter_type="Physician", reporter_country="Hyderabad, India", patient_initials="RK",
    patient_age=67, patient_sex="M", suspect_drug="cardiolix", dose_text="5 mg twice daily",
    event_verbatim="black tarry stools", onset_date="2026-11-02",
    seriousness_criteria=["Hospitalization"], outcome="Recovering", confidence=0.95,
)


@pytest.fixture
def claude_mode(monkeypatch):
    """EXTRACTOR=claude with a fresh breaker and an in-memory cache."""
    cache: dict = {}
    monkeypatch.setattr(extraction, "settings", dataclasses.replace(
        extraction.settings, extractor="claude", anthropic_api_key="test-key"))
    monkeypatch.setattr(extraction, "breaker", CircuitBreaker(threshold=2, cooldown_s=300))
    monkeypatch.setattr(extraction, "_cache_get", lambda key, model, version: cache.get((key, model, version)))
    monkeypatch.setattr(extraction, "_cache_put",
                        lambda key, provider, model, version, raw, ms: cache.setdefault((key, model, version), raw))
    return cache


def test_claude_answer_is_mapped_to_the_dictionaries(claude_mode, monkeypatch):
    monkeypatch.setattr(extraction.claude_api, "extract_claude", lambda text: dict(CLAUDE_01))
    record, method, notes = extraction.extract("any text")
    assert method == "llm"
    assert record["case_id"] == "AE-2026-0142"
    assert record["suspect_drug"] == "Cardiolix"            # product master, not the raw spelling
    assert record["event_pt"] == "Gastrointestinal haemorrhage"  # same event dictionary as the rules
    assert record["reporter_country"] == "India"
    assert record["patient_initials"] == "R.K."
    assert record["onset_date"] == date(2026, 11, 2)
    assert record["is_serious"] is True
    assert "Anthropic API" in notes[0]


def test_failure_falls_back_to_rules_and_opens_the_breaker(claude_mode, monkeypatch):
    def down(text):
        raise TimeoutError("API timed out")
    monkeypatch.setattr(extraction.claude_api, "extract_claude", down)
    text = "Case AE-2026-0142. A 67-year-old man on Cardiolix 5 mg developed black tarry stools."
    for _ in range(2):
        record, method, notes = extraction.extract(text)
        assert method == "rules" and record["suspect_drug"] == "Cardiolix"
        assert "used rule-based fallback" in notes[0]
    assert extraction.breaker.state() == "open"
    _, method, notes = extraction.extract(text)              # no call while the breaker is open
    assert method == "rules" and "circuit breaker open" in notes[0]


def test_identical_text_reuses_the_cached_answer(claude_mode, monkeypatch):
    calls = []
    monkeypatch.setattr(extraction.claude_api, "extract_claude",
                        lambda text: calls.append(text) or dict(CLAUDE_01))
    first, _, _ = extraction.extract("same text")
    second, method, notes = extraction.extract("same text")
    assert len(calls) == 1 and method == "llm" and second == first
    assert "cached answer" in notes[0]


def test_unknown_product_stays_unknown(claude_mode, monkeypatch):
    monkeypatch.setattr(extraction.claude_api, "extract_claude",
                        lambda text: {**CLAUDE_01, "suspect_drug": "Zanthorex"})
    record, _, _ = extraction.extract("text naming a product we do not market")
    assert record["suspect_drug"] is None                    # so validation quarantines it


def test_rules_mode_never_calls_the_llm(monkeypatch):
    monkeypatch.setattr(extraction, "settings", dataclasses.replace(extraction.settings, extractor="rules"))
    monkeypatch.setattr(extraction.claude_api, "extract_claude",
                        lambda text: pytest.fail("LLM called in rules mode"))
    _, method, _ = extraction.extract("Cardiolix 5 mg, black tarry stools")
    assert method == "rules"


def test_follow_up_wording_does_not_overwrite_the_coded_event(claude_mode, monkeypatch):
    monkeypatch.setattr(extraction.claude_api, "extract_claude", lambda text: {
        **CLAUDE_01, "report_type": "follow_up", "event_verbatim": "the bleed", "event_term": None})
    record, _, _ = extraction.extract("follow-up text")
    assert record["event_pt"] is None                        # Gold keeps the existing term


def test_model_term_is_used_when_the_dictionary_misses(claude_mode, monkeypatch):
    monkeypatch.setattr(extraction.claude_api, "extract_claude", lambda text: {
        **CLAUDE_01, "event_verbatim": "bleeding ulcer in the duodenum",
        "event_term": "Gastrointestinal haemorrhage"})
    record, _, _ = extraction.extract("text")
    assert record["event_pt"] == "Gastrointestinal haemorrhage"
