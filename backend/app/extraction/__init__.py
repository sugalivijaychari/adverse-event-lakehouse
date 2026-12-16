"""Extraction entry point: LLM first (if enabled), rule-based fallback always available."""
from __future__ import annotations

import logging

from ..config import settings
from ..reference_data import (
    OUTCOMES,
    REPORTER_TYPES,
    SERIOUSNESS_CRITERIA,
    find_product,
    normalise_country,
    standardise_event,
)
from .llm import breaker, extract_llm
from .rules import extract_rules, parse_date

log = logging.getLogger(__name__)


def extract(text: str) -> tuple[dict, str, list[str]]:
    """Return (record, method, notes). method is 'llm' or 'rules'."""
    notes: list[str] = []
    if settings.extractor in ("auto", "bedrock"):
        if breaker.allow():
            try:
                record = _normalise_llm(extract_llm(text))
                breaker.record_success()
                return record, "llm", notes
            except Exception as exc:  # any LLM failure must never stop the pipeline
                breaker.record_failure()
                log.warning("LLM extraction failed, falling back to rules: %s", exc)
                notes.append(f"LLM unavailable ({type(exc).__name__}); used rule-based fallback")
        else:
            notes.append("LLM circuit breaker open; used rule-based fallback")
    return extract_rules(text), "rules", notes


def _normalise_llm(raw: dict) -> dict:
    """Map the model's answer onto the same canonical vocabulary the rules use."""
    product, generic, _ = find_product(raw.get("suspect_drug"))
    verbatim = raw.get("event_verbatim")
    _, event_pt = standardise_event(verbatim)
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
        "event_pt": event_pt or (verbatim.strip().capitalize() if verbatim else None),
        "onset_date": parse_date(raw.get("onset_date")),
        "is_serious": True if criteria else (False if report_type == "initial" else None),
        "seriousness_criteria": criteria,
        "outcome": outcome or ("Unknown" if report_type == "initial" else None),
        "extraction_confidence": round(float(raw.get("confidence") or 0.9), 2),
    }
