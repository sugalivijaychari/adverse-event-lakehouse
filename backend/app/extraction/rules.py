"""Rule-based extractor: regular expressions + reference dictionaries.

Deterministic, fast, free and explainable. It is the default in local/demo mode
and the automatic fallback whenever the LLM path is unavailable.
"""
from __future__ import annotations

import re
from datetime import date
from email.utils import parsedate_to_datetime

from dateutil import parser as dateparser

from ..reference_data import (
    CITY_TO_COUNTRY,
    COUNTRY_ALIASES,
    EVENT_TERMS,
    PRODUCTS,
    find_product,
    normalise_country,
)

I, M = re.IGNORECASE, re.MULTILINE

# ------------------------------------------------------------------ dates ----
_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
DATE_RE = re.compile(
    r"\b\d{4}-\d{2}-\d{2}\b"                                  # 2026-11-03
    r"|\b\d{1,2}[/.-]\d{1,2}[/.-]\d{4}\b"                     # 03/11/2026 (day first)
    rf"|\b\d{{1,2}}(?:st|nd|rd|th)?\s+{_MONTH}\s+\d{{4}}\b"   # 3 Nov 2026
    rf"|\b{_MONTH}\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+\d{{4}}\b",  # November 3, 2026
    I,
)


def parse_date(value: str | None) -> date | None:
    if not value:
        return None
    value = value.strip()
    try:
        if m := re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", value):
            return date(int(m[1]), int(m[2]), int(m[3]))
        if m := re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", value):
            return date(int(m[3]), int(m[2]), int(m[1]))  # India/EU convention: day first
        return dateparser.parse(value, dayfirst=True, fuzzy=True).date()
    except (ValueError, OverflowError, TypeError):
        return None


def _first_date(text: str) -> date | None:
    m = DATE_RE.search(text)
    return parse_date(m.group(0)) if m else None


# ------------------------------------------------------------- negation ----
_NEGATION = re.compile(
    r"\b(?:no|not|never|denies|denied|without|negative for|did not|didn't|wasn't|was not)\b[^.;\n]{0,25}$",
    I,
)


def _negated(text: str, start: int) -> bool:
    """True if a negation word appears shortly before `start` in the same clause."""
    return bool(_NEGATION.search(text[max(0, start - 45):start]))


def _search_affirmed(pattern: str, text: str) -> re.Match | None:
    for m in re.finditer(pattern, text, I):
        if not _negated(text, m.start()):
            return m
    return None


# ----------------------------------------------------------- field rules ----
CASE_ID_RE = re.compile(r"\bAE-\d{4}-\d{4}\b", I)
FOLLOW_UP_RE = re.compile(
    r"follow[\s-]?up\s+(?:report|information|info)"
    r"|report\s*type\s*:\s*follow"
    r"|update\s+(?:on|to|for)\s+case"
    r"|additional\s+information\s+(?:for|on|regarding)\s+case",
    I,
)
RECEIVED_LABEL_RE = re.compile(
    r"^\s*(?:date|call date|received(?: date)?|date received|report date|submitted)\s*:\s*(.+)$", I | M
)
ONSET_LABEL_RE = re.compile(r"\bonset(?:\s+date)?\s*:\s*(" + DATE_RE.pattern + ")", I)
ONSET_CUE_RE = re.compile(
    r"\b(?:onset|developed|began|begun|noticed|experienced|presented|since|first (?:noticed|observed))\b", I
)
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z])|\n+")

AGE_RES = [
    re.compile(r"\baged?\s*[:\-]?\s*(\d{1,3})\b", I),
    re.compile(r"\b(\d{1,3})[\s-]*(?:years?|yrs?)[\s-]*old\b", I),
    re.compile(r"\b(\d{1,3})\s*(?:y/o|yo|yrs?)\b", I),
]
SEX_LABEL_RE = re.compile(r"\b(?:sex|gender)\s*:\s*(male|female|m|f)\b", I)
AGE_SEX_RE = re.compile(r"\b\d{1,3}\s?([MF])\b")  # "67M" (case-sensitive on purpose)
FEMALE_RE = re.compile(r"\b(?:female|woman|lady|girl|mother|wife|daughter|sister|grandmother)\b", I)
MALE_RE = re.compile(r"\b(?:male|man|gentleman|boy|father|husband|son|brother|grandfather)\b", I)

INITIALS_RES = [
    re.compile(r"(?i:\binitials)\s*[:\-]?\s*([A-Z]\.?\s?[A-Z]\.?)(?![a-z])"),
    re.compile(r"(?i:\b(?:patient|pt))\.?\s*[:\-]?\s*\(?([A-Z]\.\s?[A-Z]\.)"),
]

DOSE_RE = re.compile(
    r"\b\d+(?:\.\d+)?\s?(?:mg|mcg|µg|g|ml|units?|iu)(?:/(?:kg|m2|m²))?(?!\s*/\s*d?l\b)"
    r"(?:\s+(?:orally|subcutaneously|intravenously|iv|sc|po))?"
    r"(?:\s+(?:once|twice|three times)?\s*(?:a day|daily|weekly|every \d+ (?:days|weeks)|bid|tid|od|qd|q\d+w)\b)?",
    I,
)

SERIOUSNESS_RULES = [
    ("Death", r"\b(?:died|death|deceased|passed away|fatal)\b"),
    ("Life-threatening", r"life[\s-]threatening"),
    ("Hospitalization",
     r"hospitali[sz](?:ed|ation)|admitted (?:to|in)(?:to)? (?:the )?(?:hospital|icu|ward)"
     r"|admission to (?:the )?hospital|(?:remains|remained|still|was|is) in hospital"),
    ("Disability", r"disabilit(?:y|ies)|incapacitat"),
    ("Congenital anomaly", r"congenital anomal|birth defect"),
    ("Medically important", r"medically important|important medical event"),
]
NON_SERIOUS_RE = re.compile(r"non[\s-]?serious|not serious", I)

OUTCOME_RULES = [
    ("Fatal", r"\b(?:died|fatal|passed away|deceased)\b"),
    ("Recovered with sequelae", r"recovered with (?:sequelae|lasting)"),
    ("Not recovered",
     r"not (?:yet )?(?:recovered|resolved)|unresolved|still (?:ongoing|present|there)"
     r"|(?:symptoms?|event|rash|reaction) (?:is |are )?(?:still )?ongoing|persist(?:s|ing|ent)?"),
    ("Recovering", r"\b(?:recovering|improving|resolving|getting better)\b"),
    ("Recovered", r"\b(?:fully recovered|recovered|resolved|subsided)\b"),
]
OUTCOME_LABEL_RE = re.compile(r"\boutcome\s*:\s*([^\n.;]+)", I)

REPORTER_LABEL_RE = re.compile(r"\b(?:reporter(?:\s+type)?|caller|reported by)\s*:\s*([^\n]+)", I)
REPORTER_RULES = [
    ("Consumer",
     r"\bconsumer\b|\bI (?:have been|was|am) (?:taking|on|given)\b|\bcaller is the patient\b"
     r"|\bmy (?:mother|father|husband|wife|son|daughter|sister|brother)\b"),
    ("Pharmacist", r"pharmacist"),
    ("Nurse", r"\bnurse\b"),
    ("Physician",
     r"\bDr\.?\s|physician|doctor|cardiologist|oncologist|rheumatologist|neurologist"
     r"|ha?ematologist|consultant|\bMD\b|\bGP\b"),
]
COUNTRY_LABEL_RE = re.compile(r"\bcountry\s*:\s*([A-Za-z ]+)", I)

KEY_FIELDS = (
    "patient_initials", "patient_age", "patient_sex", "reporter_type", "reporter_country",
    "suspect_drug", "dose_text", "event_pt", "onset_date", "outcome", "received_date",
)


# -------------------------------------------------------------- extractors ----
def _case_id(text: str) -> str | None:
    m = CASE_ID_RE.search(text)
    return m.group(0).upper() if m else None


def _received_date(text: str) -> date | None:
    for m in RECEIVED_LABEL_RE.finditer(text):
        value = m.group(1).strip()
        try:  # RFC 2822 email header, e.g. "Wed, 04 Nov 2026 10:15:00 +0530"
            return parsedate_to_datetime(value).date()
        except (TypeError, ValueError, IndexError):
            pass
        if d := _first_date(value):
            return d
    return None


def _onset_date(text: str) -> date | None:
    if m := ONSET_LABEL_RE.search(text):
        return parse_date(m.group(1))
    # Otherwise: first date in the first sentence that contains an onset cue word.
    for sentence in SENTENCE_SPLIT_RE.split(text):
        if ONSET_CUE_RE.search(sentence) and (d := _first_date(sentence)):
            return d
    return None


def _age(text: str) -> int | None:
    for rx in AGE_RES:
        if m := rx.search(text):
            age = int(m.group(1))
            if 0 <= age <= 120:
                return age
    return None


def _sex(text: str) -> str | None:
    if m := SEX_LABEL_RE.search(text):
        return m.group(1)[0].upper()
    if m := AGE_SEX_RE.search(text):
        return m.group(1)
    f, m_ = FEMALE_RE.search(text), MALE_RE.search(text)
    if f and (not m_ or f.start() < m_.start()):
        return "F"
    if m_:
        return "M"
    return None


def _initials(text: str) -> str | None:
    for rx in INITIALS_RES:
        if m := rx.search(text):
            letters = re.findall(r"[A-Z]", m.group(1))
            if len(letters) >= 2:
                return ".".join(letters) + "."
    return None


def _dose(text: str, product: str | None) -> str | None:
    if m := re.search(r"\bdose\s*:\s*([^\n]+)", text, I):
        if d := DOSE_RE.search(m.group(1)):
            return d.group(0).strip()
    if product:  # only trust a dose written close to a mention of the product
        names = [product, PRODUCTS[product]["generic"]]
        for mention in re.finditer(r"\b(?:%s)\b" % "|".join(map(re.escape, names)), text, I):
            if d := DOSE_RE.search(text[mention.start():mention.start() + 150]):
                return d.group(0).strip()
    return None


def _event(text: str) -> tuple[str | None, str | None]:
    best = None  # (tier, position, verbatim, preferred term)
    for pattern, pt, tier in EVENT_TERMS:
        for m in re.finditer(pattern, text, I):
            if _negated(text, m.start()):
                continue
            candidate = (tier, m.start(), m.group(0), pt)
            if best is None or candidate[:2] < best[:2]:
                best = candidate
            break
    return (best[2], best[3]) if best else (None, None)


def _seriousness(text: str) -> list[str]:
    return [name for name, pattern in SERIOUSNESS_RULES if _search_affirmed(pattern, text)]


def _outcome(text: str) -> str | None:
    source = text
    if m := OUTCOME_LABEL_RE.search(text):
        source = m.group(1)
    for name, pattern in OUTCOME_RULES:
        if re.search(pattern, source, I):
            return name
    return None


def _reporter(text: str) -> str | None:
    if m := REPORTER_LABEL_RE.search(text):
        label = m.group(1)
        for name, pattern in REPORTER_RULES[1:] + REPORTER_RULES[:1]:
            if re.search(pattern, label, I):
                return name
        return "Other"
    for name, pattern in REPORTER_RULES:
        if re.search(pattern, text, I):
            return name
    return None


def _country(text: str) -> str | None:
    if m := COUNTRY_LABEL_RE.search(text):
        return normalise_country(m.group(1))
    best = (None, len(text) + 1)
    for alias, country in COUNTRY_ALIASES.items():
        flags = 0 if len(alias) <= 3 else I  # "UK"/"USA" must be upper case
        token = alias.upper() if len(alias) <= 3 else alias
        if (m := re.search(rf"\b{re.escape(token)}\b", text, flags)) and m.start() < best[1]:
            best = (country, m.start())
    for city, country in CITY_TO_COUNTRY.items():
        if (m := re.search(rf"\b{re.escape(city)}\b", text, I)) and m.start() < best[1]:
            best = (country, m.start())
    return best[0]


def extract_rules(text: str) -> dict:
    """Extract an adverse-event record from free text. Missing fields are None."""
    report_type = "follow_up" if FOLLOW_UP_RE.search(text) else "initial"
    product, generic, _ = find_product(text)
    event_verbatim, event_pt = _event(text)
    criteria = _seriousness(text)

    if criteria:
        is_serious = True
    elif NON_SERIOUS_RE.search(text) or report_type == "initial":
        is_serious = False
    else:
        is_serious = None  # a follow-up that says nothing about seriousness changes nothing

    outcome = _outcome(text)
    if outcome is None and report_type == "initial":
        outcome = "Unknown"

    record = {
        "case_id": _case_id(text),
        "report_type": report_type,
        "received_date": _received_date(text),
        "reporter_type": _reporter(text),
        "reporter_country": _country(text),
        "patient_initials": _initials(text),
        "patient_age": _age(text),
        "patient_sex": _sex(text),
        "suspect_drug": product,
        "drug_generic": generic,
        "dose_text": _dose(text, product),
        "event_verbatim": event_verbatim,
        "event_pt": event_pt,
        "onset_date": _onset_date(text),
        "is_serious": is_serious,
        "seriousness_criteria": criteria,
        "outcome": outcome,
    }
    found = sum(
        1 for f in KEY_FIELDS if record.get(f) not in (None, "", [], "Unknown")
    )
    record["extraction_confidence"] = round(found / len(KEY_FIELDS), 2)
    return record
