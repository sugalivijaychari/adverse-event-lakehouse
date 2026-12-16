"""Extraction entry point: LLM first (if enabled), rule-based fallback always available.

Order for each document: (1) a cached LLM answer for the same text, model and prompt
version, (2) a live LLM call if the circuit breaker is closed, (3) the rules. Caching
keeps replays reproducible and free: the same Bronze text always gets the same answer.
"""
from __future__ import annotations

import hashlib
import logging
import time

from psycopg.types.json import Jsonb

from ..config import settings
from ..reference_data import (
    OUTCOMES,
    REPORTER_TYPES,
    SERIOUSNESS_CRITERIA,
    find_product,
    normalise_country,
    standardise_event,
)
from . import claude_api
from .claude_api import PREFERRED_TERMS
from .llm import breaker, extract_llm
from .rules import extract_rules, parse_date

log = logging.getLogger(__name__)

PROVIDER_LABEL = {"anthropic": "Claude via the Anthropic API", "bedrock": "Claude via Amazon Bedrock"}
BEDROCK_PROMPT_VERSION = "bedrock-1"


def extract(text: str) -> tuple[dict, str, list[str]]:
    """Return (record, method, notes). method is 'llm' or 'rules'."""
    notes: list[str] = []
    provider = settings.llm_provider
    if provider:
        model, version = _model_and_version(provider)
        key = hashlib.sha256(text.encode("utf-8")).hexdigest()
        cached = _cache_get(key, model, version)
        if cached is not None:
            notes.append(f"{PROVIDER_LABEL[provider]} ({model}): cached answer for identical text")
            return _normalise_llm(cached), "llm", notes
        if breaker.allow():
            t0 = time.perf_counter()
            try:
                raw = claude_api.extract_claude(text) if provider == "anthropic" else extract_llm(text)
                record = _normalise_llm(raw)
                breaker.record_success()
            except Exception as exc:  # any LLM failure must never stop the pipeline
                breaker.record_failure()
                log.warning("LLM extraction failed, falling back to rules: %s", exc)
                notes.append(f"LLM unavailable ({type(exc).__name__}); used rule-based fallback")
            else:
                ms = int((time.perf_counter() - t0) * 1000)
                _cache_put(key, provider, model, version, raw, ms)
                notes.append(f"Extracted by {PROVIDER_LABEL[provider]} ({model}) in {ms / 1000:.1f} s")
                return record, "llm", notes
        else:
            notes.append("LLM circuit breaker open; used rule-based fallback")
    return extract_rules(text), "rules", notes


def _model_and_version(provider: str) -> tuple[str, str]:
    if provider == "anthropic":
        return settings.anthropic_model, claude_api.PROMPT_VERSION
    return settings.bedrock_model_id, BEDROCK_PROMPT_VERSION


def _cache_get(key: str, model: str, version: str) -> dict | None:
    try:
        from ..db import pool
        with pool.connection() as conn:
            row = conn.execute(
                "SELECT fields FROM ops.llm_extractions "
                "WHERE text_sha256 = %s AND model = %s AND prompt_version = %s",
                (key, model, version),
            ).fetchone()
        return row["fields"] if row else None
    except Exception as exc:  # the cache is an optimisation, never a dependency
        log.warning("LLM cache read skipped: %s", exc)
        return None


def _cache_put(key: str, provider: str, model: str, version: str, raw: dict, ms: int) -> None:
    try:
        from ..db import pool
        with pool.connection() as conn:
            conn.execute(
                "INSERT INTO ops.llm_extractions "
                "(text_sha256, provider, model, prompt_version, fields, latency_ms) "
                "VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
                (key, provider, model, version, Jsonb(raw), ms),
            )
    except Exception as exc:
        log.warning("LLM cache write skipped: %s", exc)


def _normalise_llm(raw: dict) -> dict:
    """Map the model's answer onto the same canonical vocabulary the rules use."""
    product, generic, _ = find_product(raw.get("suspect_drug"))
    verbatim = raw.get("event_verbatim")
    _, event_pt = standardise_event(verbatim)
    # Dictionary first (deterministic), then the model's pick from the same controlled list.
    event_pt = event_pt or (raw.get("event_term") if raw.get("event_term") in PREFERRED_TERMS else None)
    criteria = [c for c in (raw.get("seriousness_criteria") or []) if c in SERIOUSNESS_CRITERIA]
    age = raw.get("patient_age")
    report_type = raw.get("report_type") if raw.get("report_type") in ("initial", "follow_up") else "initial"
    initials = raw.get("patient_initials")
    if initials:
        letters = [c for c in initials if c.isalpha() and c.isupper()]
        initials = ".".join(letters) + "." if len(letters) >= 2 else None
    outcome = raw.get("outcome") if raw.get("outcome") in OUTCOMES else None
    return {
        "case_id": (raw.get("case_id") or "").upper() or None,
        "report_type": report_type,
        "received_date": parse_date(raw.get("received_date")),
        "reporter_type": raw.get("reporter_type") if raw.get("reporter_type") in REPORTER_TYPES else None,
        "reporter_country": normalise_country(raw.get("reporter_country")),
        "patient_initials": initials,
        "patient_age": age if isinstance(age, int) and 0 <= age <= 120 else None,
        "patient_sex": raw.get("patient_sex") if raw.get("patient_sex") in ("M", "F", "U") else None,
        # Unknown products stay unknown -> validation quarantines them (product master check).
        "suspect_drug": product,
        "drug_generic": generic,
        "dose_text": raw.get("dose_text"),
        "event_verbatim": verbatim,
        # A follow-up's unmapped wording ("the bleed") must not overwrite the case's coded term.
        "event_pt": event_pt or (verbatim.strip().capitalize() if verbatim and report_type == "initial" else None),
        "onset_date": parse_date(raw.get("onset_date")),
        "is_serious": True if criteria else (False if report_type == "initial" else None),
        "seriousness_criteria": criteria,
        "outcome": outcome or ("Unknown" if report_type == "initial" else None),
        "extraction_confidence": round(float(raw.get("confidence") or 0.9), 2),
    }
