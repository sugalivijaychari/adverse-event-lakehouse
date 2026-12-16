"""Rule-based extraction against every sample document (no database needed).

Run from backend/:  python -m pytest -q
"""
from datetime import date
from pathlib import Path

import pytest

from app.extraction.rules import extract_rules, parse_date
from app.parsing import extract_text
from app.validation import validate

SAMPLES = Path(__file__).resolve().parents[2] / "samples"


def record(name: str) -> dict:
    text, _ = extract_text(name, (SAMPLES / name).read_bytes())
    return extract_rules(text)


EXPECTED = {
    "01_email_initial_cardiolix.eml": dict(
        case_id="AE-2026-0142", report_type="initial", received_date=date(2026, 11, 4),
        reporter_type="Physician", reporter_country="India", patient_initials="R.K.",
        patient_age=67, patient_sex="M", suspect_drug="Cardiolix", dose_text="5 mg twice daily",
        event_pt="Gastrointestinal haemorrhage", onset_date=date(2026, 11, 2),
        is_serious=True, seriousness_criteria=["Hospitalization"], outcome="Recovering"),
    "02_call_center_initial_oncovira.txt": dict(
        case_id="AE-2026-0143", report_type="initial", received_date=date(2026, 10, 30),
        reporter_type="Nurse", reporter_country="India", patient_initials="S.M.",
        patient_age=58, patient_sex="F", suspect_drug="Oncovira", dose_text="200 mg every 3 weeks",
        event_pt="Diarrhoea", onset_date=date(2026, 10, 27), is_serious=False,
        seriousness_criteria=[], outcome="Not recovered"),
    "03_pdf_form_hemavance.pdf": dict(
        case_id="AE-2026-0144", report_type="initial", received_date=date(2026, 11, 6),
        reporter_type="Pharmacist", reporter_country="Germany", patient_initials="A.P.",
        patient_age=45, patient_sex="F", suspect_drug="Hemavance", event_pt="Neutropenia",
        onset_date=date(2026, 11, 1), is_serious=True,
        seriousness_criteria=["Medically important"], outcome="Recovered"),
    "04_portal_message_neurexa.txt": dict(
        case_id=None, report_type="initial", received_date=date(2026, 11, 12),
        reporter_type="Consumer", reporter_country="India", patient_age=34, patient_sex="F",
        suspect_drug="Neurexa", dose_text="50 mg once daily", event_pt="Dizziness",
        onset_date=date(2026, 11, 8), is_serious=False, outcome="Not recovered"),
    "05_call_center_resent_oncovira.txt": dict(
        case_id="AE-2026-0143", report_type="initial", patient_initials="S.M.", patient_age=58,
        patient_sex="F", suspect_drug="Oncovira", event_pt="Diarrhoea",
        onset_date=date(2026, 10, 27), is_serious=False, outcome="Not recovered"),
    "06_email_followup_cardiolix.eml": dict(
        case_id="AE-2026-0142", report_type="follow_up", received_date=date(2026, 11, 16),
        suspect_drug="Cardiolix", dose_text=None, event_pt=None, onset_date=None,
        is_serious=True, seriousness_criteria=["Life-threatening"], outcome="Recovered"),
    "07_call_center_followup_oncovira.txt": dict(
        case_id="AE-2026-0143", report_type="follow_up", received_date=date(2026, 11, 18),
        is_serious=True, seriousness_criteria=["Hospitalization"], outcome="Recovering",
        dose_text=None),
    "08_email_missing_product.eml": dict(
        report_type="initial", reporter_type="Consumer", patient_age=72, patient_sex="F",
        suspect_drug=None, event_pt="Rash"),
    "09_fax_followup_before_initial_immunora.txt": dict(
        case_id="AE-2026-0199", report_type="follow_up", received_date=date(2026, 11, 21),
        reporter_type="Physician", event_pt="Pneumonia",
        seriousness_criteria=["Life-threatening", "Hospitalization"], outcome="Not recovered"),
    "10_email_initial_immunora.eml": dict(
        case_id="AE-2026-0199", report_type="initial", received_date=date(2026, 11, 18),
        reporter_type="Physician", patient_initials="L.D.", patient_age=61, patient_sex="F",
        suspect_drug="Immunora", event_pt="Pneumonia", onset_date=date(2026, 11, 15),
        is_serious=True, seriousness_criteria=["Hospitalization"], outcome="Not recovered"),
}


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_sample_extraction(name):
    rec = record(name)
    mismatches = {k: (rec.get(k), v) for k, v in EXPECTED[name].items() if rec.get(k) != v}
    assert not mismatches, f"{name}: (got, expected) {mismatches}"


def test_missing_product_is_quarantined():
    rec = record("08_email_missing_product.eml")
    reasons = validate(rec, case_exists=False)
    assert any("suspect product" in r for r in reasons)


def test_orphan_follow_up_is_quarantined():
    rec = record("09_fax_followup_before_initial_immunora.txt")
    assert any("Late-arriving" in r for r in validate(rec, case_exists=False))
    assert validate(rec, case_exists=True) == []


def test_dates_are_day_first():
    assert parse_date("03/11/2026") == date(2026, 11, 3)
    assert parse_date("2026-11-03") == date(2026, 11, 3)
    assert parse_date("3 Nov 2026") == date(2026, 11, 3)


def test_negation_is_respected():
    rec = extract_rules("Patient: A.B., 40 yo male on Cardiolix 5 mg daily. Developed a rash on "
                        "01/11/2026. He was not hospitalised. Reporter: Physician")
    assert rec["seriousness_criteria"] == [] and rec["is_serious"] is False
