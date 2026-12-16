"""Pipeline orchestration: Bronze -> Silver -> Gold for one document, and full replay.

Transaction design (the reliability story):
1. Bronze commits on its own. Once a document has landed it is never lost, even if
   a later stage fails — it can always be reprocessed.
2. Silver + Gold (and their audit events) commit in ONE transaction: a document is
   either fully applied or not at all — never half-loaded.
"""
from __future__ import annotations

import time
from datetime import date

from ..db import pool
from ..extraction.rules import KEY_FIELDS
from . import bronze, gold, silver


def _ms(start: float) -> int:
    return int((time.perf_counter() - start) * 1000)


def _stage(stage: str, status: str, message: str, duration_ms: int = 0) -> dict:
    return {"stage": stage, "status": status, "message": message, "duration_ms": duration_ms}


def _log(conn, doc_id: int | None, s: dict) -> None:
    conn.execute(
        "INSERT INTO ops.pipeline_events (doc_id, stage, status, message, duration_ms) "
        "VALUES (%s, %s, %s, %s, %s)",
        (doc_id, s["stage"], s["status"], s["message"], s["duration_ms"]),
    )


def run_document(file_name: str, data: bytes, source_channel: str | None = None) -> dict:
    result = {"doc_id": None, "file_name": file_name, "duplicate": False, "status": "error",
              "case_id": None, "case_version": None, "stages": []}
    with pool.connection() as conn:
        t0 = time.perf_counter()
        with conn.transaction():
            landed = bronze.land(conn, file_name, data, source_channel)
        doc_id = result["doc_id"] = landed["doc_id"]

        if landed["duplicate"]:
            s = _stage("bronze", "duplicate",
                       f"Duplicate blocked: identical bytes already landed as doc #{doc_id} "
                       f"(sha256 {landed['sha256'][:12]}…)", _ms(t0))
            _log(conn, doc_id, s)
            result["stages"] = [s,
                                _stage("silver", "skipped", "Not reprocessed: content already in Bronze"),
                                _stage("gold", "skipped", "Not reprocessed: content already in Bronze")]
            result.update(duplicate=True, status="duplicate")
            return result

        s = _stage("bronze", "ok",
                   f"Landed {landed['size_bytes'] / 1024:.1f} KB as doc #{doc_id} via "
                   f"{landed['channel']} · sha256 {landed['sha256'][:12]}…", _ms(t0))
        _log(conn, doc_id, s)
        result["stages"].append(s)
        record, method, notes = silver.build_record(doc_id, landed["raw_text"], landed["ingested_at"])
        result.update(process(conn, doc_id, record, method, notes, result["stages"]))
    return result


def process(conn, doc_id: int, record: dict, method: str, notes: list[str],
            stages: list[dict], context: str = "") -> dict:
    """Silver + Gold for one extracted record, in a single transaction."""
    out: dict = {"case_id": record.get("case_id")}
    new_stages: list[dict] = []
    t0 = time.perf_counter()
    try:
        with conn.transaction():
            reasons = silver.store(conn, doc_id, record, method)
            if reasons:
                new_stages.append(_stage("silver", "quarantined",
                                         context + "Quarantined: " + "; ".join(reasons), _ms(t0)))
                new_stages.append(_stage("gold", "skipped", "Not loaded: record failed Silver validation"))
                out["status"] = "quarantined"
            else:
                found = sum(1 for f in KEY_FIELDS if record.get(f) not in (None, "", [], "Unknown"))
                msg = (f"{context}Extracted {found}/{len(KEY_FIELDS)} key fields via {method} "
                       f"({record['report_type'].replace('_', '-')} report); passed validation")
                if notes:
                    msg += " · " + "; ".join(notes)
                new_stages.append(_stage("silver", "ok", msg, _ms(t0)))

                t1 = time.perf_counter()
                g = gold.apply(conn, record, doc_id)
                case_id = record["case_id"]
                if g["status"] == "created":
                    msg, status = f"Case {case_id} created as v1", "ok"
                elif g["status"] == "updated":
                    msg, status = (f"Case {case_id} updated to v{g['version']} · changed: "
                                   + ", ".join(g["changed_fields"])), "ok"
                else:
                    msg, status = (f"No change for case {case_id}: business-attribute hash "
                                   f"matches current v{g['version']}"), "no_change"
                if g["is_late"]:
                    msg += " · late-arriving report (older than latest received): gaps filled only"
                new_stages.append(_stage("gold", status, context + msg, _ms(t1)))
                out.update(status="loaded" if status == "ok" else "no_change", case_version=g["version"])

            for s in new_stages:  # audit events commit atomically with the data they describe
                _log(conn, doc_id, s)
        stages.extend(new_stages)
    except Exception as exc:  # the transaction rolled back; record the failure separately
        s = _stage("silver" if not new_stages else "gold", "error",
                   f"{context}{type(exc).__name__}: {exc}", _ms(t0))
        _log(conn, doc_id, s)
        stages.append(s)
        out["status"] = "error"
    return out


def replay_all() -> dict:
    """Rebuild Silver and Gold from Bronze — deterministic and idempotent.

    Records are applied initial reports first, then in received-date order (like
    SEQUENCE BY), so late-arriving follow-ups that were quarantined now find their case.
    """
    t0 = time.perf_counter()
    counts = {"replayed": 0, "loaded": 0, "quarantined": 0, "no_change": 0, "error": 0}
    with pool.connection() as conn:
        docs = conn.execute(
            "SELECT doc_id, raw_text, ingested_at FROM bronze.raw_documents ORDER BY doc_id"
        ).fetchall()
        prepared = []
        for d in docs:  # extract first, so the tables are empty only briefly
            record, method, notes = silver.build_record(d["doc_id"], d["raw_text"], d["ingested_at"])
            prepared.append((d["doc_id"], record, method, notes))
        prepared.sort(key=lambda p: (p[1]["report_type"] != "initial",
                                     p[1].get("received_date") or date.max, p[0]))

        with conn.transaction():
            conn.execute(
                "TRUNCATE gold.ae_case, gold.ae_case_history, gold.dim_product, "
                "silver.ae_reports, silver.quarantine RESTART IDENTITY"
            )
        for doc_id, record, method, notes in prepared:
            out = process(conn, doc_id, record, method, notes, [], context="[replay] ")
            counts["replayed"] += 1
            counts[out["status"]] += 1

        summary = (f"Replayed {counts['replayed']} Bronze documents: {counts['loaded']} loaded, "
                   f"{counts['no_change']} no change, {counts['quarantined']} quarantined, "
                   f"{counts['error']} errors")
        _log(conn, None, _stage("replay", "ok", summary, _ms(t0)))
    return counts
