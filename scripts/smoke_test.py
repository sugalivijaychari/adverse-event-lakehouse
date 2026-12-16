"""End-to-end smoke test: runs the whole demo script against a live API.

Usage:
    python scripts/smoke_test.py http://localhost:8000 --reset-token <ADMIN_TOKEN>
    python scripts/smoke_test.py http://<ec2-public-ip> --reset-token <ADMIN_TOKEN>

Standard library only. --reset-token wipes ALL layers first so expectations hold.
"""
import argparse
import json
import sys
import urllib.error
import urllib.request

STEPS = [  # (sample, expected status, expected case_id, expected version)
    ("01_email_initial_cardiolix.eml", "loaded", "AE-2026-0142", 1),
    ("02_call_center_initial_oncovira.txt", "loaded", "AE-2026-0143", 1),
    ("03_pdf_form_hemavance.pdf", "loaded", "AE-2026-0144", 1),
    ("04_portal_message_neurexa.txt", "loaded", "AE-2026-9004", 1),
    ("01_email_initial_cardiolix.eml", "duplicate", None, None),
    ("05_call_center_resent_oncovira.txt", "no_change", "AE-2026-0143", 1),
    ("06_email_followup_cardiolix.eml", "loaded", "AE-2026-0142", 2),
    ("07_call_center_followup_oncovira.txt", "loaded", "AE-2026-0143", 2),
    ("08_email_missing_product.eml", "quarantined", None, None),
    ("09_fax_followup_before_initial_immunora.txt", "quarantined", "AE-2026-0199", None),
    ("10_email_initial_immunora.eml", "loaded", "AE-2026-0199", 1),
]


def call(base, method, path, body=None, headers=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method,
                                 headers={"Content-Type": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("base", nargs="?", default="http://localhost:8000")
    ap.add_argument("--reset-token")
    args = ap.parse_args()
    base, failures = args.base.rstrip("/"), []

    def check(label, ok, detail=""):
        print(f"  {'PASS' if ok else 'FAIL'}  {label}" + (f"  -> {detail}" if not ok and detail else ""))
        if not ok:
            failures.append(label)

    print("health:", call(base, "GET", "/api/health"))
    if args.reset_token:
        call(base, "POST", "/api/admin/reset", {}, {"X-Admin-Token": args.reset_token})
        print("reset: all layers wiped")

    for sample, status, case_id, version in STEPS:
        r = call(base, "POST", f"/api/samples/{sample}/ingest", {})
        ok = (r["status"] == status and (case_id is None or r["case_id"] == case_id)
              and (version is None or r["case_version"] == version))
        check(f"{sample:48s} {status}", ok, json.dumps({k: r[k] for k in ("status", "case_id", "case_version")})
              + " | " + " | ".join(s["message"] for s in r["stages"]))

    rep = call(base, "POST", "/api/pipeline/replay", {})
    check("replay: 10 docs, 8 loaded, 1 no_change, 1 quarantined",
          rep == {"replayed": 10, "loaded": 8, "quarantined": 1, "no_change": 1, "error": 0}, rep)

    c = call(base, "GET", "/api/cases/AE-2026-0199")
    check("late follow-up healed by replay: AE-2026-0199 is v2",
          c["current"]["version"] == 2 and "Life-threatening" in c["current"]["seriousness_criteria"],
          c["current"])
    c = call(base, "GET", "/api/cases/AE-2026-0143")
    check("CDC: AE-2026-0143 became serious in v2, v1 kept as history",
          c["current"]["is_serious"] and len(c["history"]) == 2 and not c["history"][0]["is_serious"])

    m = call(base, "GET", "/api/metrics")
    check("metrics: 5 cases, 4 serious, 1 quarantined",
          (m["kpis"]["cases"], m["kpis"]["serious_cases"], m["kpis"]["quarantined"]) == (5, 4, 1), m["kpis"])

    for ex in call(base, "GET", "/api/sql/examples"):
        r = call(base, "POST", "/api/sql", {"query": ex["query"]})
        check(f"SQL example: {ex['title']}", r["row_count"] >= 0)
    try:
        call(base, "POST", "/api/sql", {"query": "DELETE FROM gold.ae_case"})
        check("SQL console rejects writes", False)
    except urllib.error.HTTPError as e:
        check("SQL console rejects writes", e.code == 400)

    ch = call(base, "GET", "/api/changes")
    check("CDC feed returns versions", ch["count"] >= 7, ch["count"])

    print(f"\n{'ALL PASSED' if not failures else f'{len(failures)} FAILED'}")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
