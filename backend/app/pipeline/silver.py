"""Silver: extract -> standardise -> validate -> store, or quarantine with reasons."""
from __future__ import annotations

from datetime import date, datetime

from psycopg import sql
from psycopg.types.json import Jsonb

from ..extraction import extract
from ..validation import validate

RECORD_FIELDS = [
    "case_id", "report_type", "received_date", "reporter_type", "reporter_country",
    "patient_initials", "patient_age", "patient_sex", "suspect_drug", "drug_generic",
    "dose_text", "event_verbatim", "event_pt", "onset_date", "is_serious",
    "seriousness_criteria", "outcome",
]
_COLS = ["doc_id", *RECORD_FIELDS, "extraction_method", "extraction_confidence"]

_UPSERT = sql.SQL(
    "INSERT INTO silver.ae_reports ({cols}) VALUES ({vals}) "
    "ON CONFLICT (doc_id) DO UPDATE SET {updates}, processed_at = now()"
).format(
    cols=sql.SQL(", ").join(map(sql.Identifier, _COLS)),
    vals=sql.SQL(", ").join(sql.Placeholder(c) for c in _COLS),
    updates=sql.SQL(", ").join(
        sql.SQL("{c} = EXCLUDED.{c}").format(c=sql.Identifier(c)) for c in _COLS if c != "doc_id"
    ),
)


def build_record(doc_id: int, raw_text: str, ingested_at: datetime) -> tuple[dict, str, list[str]]:
    """Run extraction and fill the two fields the pipeline can derive itself."""
    record, method, notes = extract(raw_text)
    if not record.get("received_date"):
        # In pharmacovigilance "day 0" is when the company received the report.
        record["received_date"] = ingested_at.date()
    if not record.get("case_id") and record["report_type"] == "initial":
        # Deterministic (derived from doc_id), so a replay assigns the same id again.
        record["case_id"] = f"AE-{record['received_date'].year}-{9000 + doc_id:04d}"
        notes.append(f"no case reference in document, assigned {record['case_id']}")
    return record, method, notes


def store(conn, doc_id: int, record: dict, method: str) -> list[str]:
    """Upsert the record into Silver, or into quarantine if it fails validation."""
    case_exists = bool(record.get("case_id")) and conn.execute(
        "SELECT 1 FROM gold.ae_case WHERE case_id = %s", (record["case_id"],)
    ).fetchone() is not None
    reasons = validate(record, case_exists)

    if reasons:
        conn.execute(
            """
            INSERT INTO silver.quarantine (doc_id, reasons, extracted)
            VALUES (%s, %s, %s)
            ON CONFLICT (doc_id) DO UPDATE
               SET reasons = EXCLUDED.reasons, extracted = EXCLUDED.extracted, quarantined_at = now()
            """,
            (doc_id, reasons, Jsonb(to_jsonable({**record, "extraction_method": method}))),
        )
        conn.execute("DELETE FROM silver.ae_reports WHERE doc_id = %s", (doc_id,))
        return reasons

    params = {c: record.get(c) for c in RECORD_FIELDS}
    params.update(doc_id=doc_id, extraction_method=method,
                  extraction_confidence=record.get("extraction_confidence"))
    conn.execute(_UPSERT, params)
    conn.execute("DELETE FROM silver.quarantine WHERE doc_id = %s", (doc_id,))
    return []


def to_jsonable(record: dict) -> dict:
    return {k: (v.isoformat() if isinstance(v, (date, datetime)) else v) for k, v in record.items()}
