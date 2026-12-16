"""Silver-layer data-quality rules. A record that fails any rule goes to quarantine."""
from __future__ import annotations

from datetime import date


def validate(record: dict, case_exists: bool, today: date | None = None) -> list[str]:
    """Return a list of human-readable failure reasons (empty list = valid)."""
    today = today or date.today()
    reasons: list[str] = []

    if record["report_type"] == "initial":
        # ICH E2D: a valid individual case safety report needs all four of these.
        if not (record.get("patient_initials") or record.get("patient_age") is not None
                or record.get("patient_sex") in ("M", "F")):
            reasons.append("ICH E2D minimum criteria: no identifiable patient (initials, age or sex)")
        if not record.get("reporter_type"):
            reasons.append("ICH E2D minimum criteria: no identifiable reporter")
        if not record.get("suspect_drug"):
            reasons.append("ICH E2D minimum criteria: no suspect product found in the product master")
        if not record.get("event_pt"):
            reasons.append("ICH E2D minimum criteria: no adverse event term recognised")
    else:
        if not record.get("case_id"):
            reasons.append("Follow-up report without a case reference")
        elif not case_exists:
            reasons.append(
                f"Late-arriving follow-up: case {record['case_id']} not found in Gold yet "
                "(replay from Bronze once the initial report has landed)"
            )

    onset, received = record.get("onset_date"), record.get("received_date")
    if onset and onset > today:
        reasons.append(f"Onset date {onset} is in the future")
    if onset and received and onset > received:
        reasons.append(f"Onset date {onset} is after the report was received ({received})")
    if received and received > today:
        reasons.append(f"Received date {received} is in the future")
    return reasons
