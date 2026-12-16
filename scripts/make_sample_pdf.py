"""Generate samples/03_pdf_form_hemavance.pdf (a CIOMS-style suspect reaction form).

Run once:  python scripts/make_sample_pdf.py   (needs: pip install fpdf2)
"""
from datetime import datetime, timezone
from pathlib import Path

from fpdf import FPDF

OUT = Path(__file__).resolve().parents[1] / "samples" / "03_pdf_form_hemavance.pdf"

pdf = FPDF(format="A4")
pdf.set_creation_date(datetime(2026, 11, 6, tzinfo=timezone.utc))  # fixed date keeps bytes (and sha256) stable
pdf.add_page()
pdf.set_font("Helvetica", "B", 14)
pdf.cell(0, 10, "SUSPECT ADVERSE REACTION REPORT (CIOMS-style form)", new_x="LMARGIN", new_y="NEXT")
pdf.set_font("Helvetica", size=10)
lines = [
    "Intake ref: AE-2026-0144",
    "Report date: 2026-11-06",
    "Reporter: Pharmacist, Munich, Germany",
    "Report type: Initial",
    "",
    "1. PATIENT",
    "Patient initials: A.P.",
    "Age: 45",
    "Sex: F",
    "",
    "2. SUSPECT PRODUCT",
    "Product: Hemavance (rexolutide)",
    "Dose: 10 mg/kg every 2 weeks",
    "Route: IV",
    "",
    "3. REACTION",
    "Reaction description: Severe neutropenia (absolute neutrophil count 0.4 x10^9/L)",
    "detected on routine blood test.",
    "Onset date: 2026-11-01",
    "Seriousness: Medically important event",
    "Outcome: Recovered",
]
for line in lines:
    pdf.cell(0, 6, line, new_x="LMARGIN", new_y="NEXT")
pdf.output(str(OUT))
print(f"wrote {OUT}")
