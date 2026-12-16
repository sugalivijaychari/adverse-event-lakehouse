"""Generate demo-inbox/: fresh documents for a live demo, never ingested by the samples.

Drag them onto the Ingest page's upload area in order (11 -> 17). After using one, move it
to demo-inbox/used/ so the folder always shows what is still unused. Run this again to get
a clean set back. The folder is git-ignored; this script is the source of truth.

Usage:  python scripts/make_demo_inbox.py [output_dir]      (needs: pip install fpdf2)
"""
import sys
from datetime import datetime, timezone
from pathlib import Path

from fpdf import FPDF

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "demo-inbox"

EMAIL_11 = """\
From: Dr. James Whitfield <j.whitfield@stmarys-neuro.example>
To: drug.safety@pharma.example
Date: Fri, 04 Dec 2026 16:40:00 +0000
Subject: Adverse event report - Ref AE-2026-0210 - seizure on Neurexa
MIME-Version: 1.0
Content-Type: text/plain; charset="utf-8"

Dear Drug Safety team,

I am a consultant neurologist in London, UK, reporting a suspected adverse reaction (intake ref AE-2026-0210).

Patient initials: J.T., a 29-year-old man, started Neurexa (dexanoprine) 100 mg twice daily for generalised anxiety on 15 November 2026.
On 2 December 2026 he developed a generalised tonic-clonic seizure at home and was admitted to hospital for observation. CT head was normal.
Neurexa was stopped on admission. He remains in hospital and is improving.

Regards,
Dr. James Whitfield
Consultant Neurologist
"""

CALL_12 = """\
MEDICAL INFORMATION CALL CENTRE - CALL LOG
Call date: 14/12/2026 10:20
Agent: CC-142
Intake ref: AE-2026-0210
Report type: Follow-up
Caller: Hospital pharmacist, London, UK

Notes:
Follow-up report for case AE-2026-0210 (pt J.T.).
EEG showed no epileptiform activity; neurology considers the seizure drug-induced. No further seizures after Neurexa was withdrawn.
Discharged home on 07/12/2026 and has fully recovered.
"""

PDF_13 = [
    ("B", "SUSPECT ADVERSE REACTION REPORT (CIOMS-style form)"),
    ("", "Intake ref: AE-2026-0211"),
    ("", "Report date: 2026-12-09"),
    ("", "Reporter: Nurse, Boston, United States"),
    ("", "Report type: Initial"),
    ("", ""),
    ("", "1. PATIENT"),
    ("", "Patient initials: L.M."),
    ("", "Age: 52"),
    ("", "Sex: F"),
    ("", ""),
    ("", "2. SUSPECT PRODUCT"),
    ("", "Product: Immunora (selumacept)"),
    ("", "Dose: 125 mg subcutaneously weekly"),
    ("", "Route: SC"),
    ("", ""),
    ("", "3. REACTION"),
    ("", "Reaction description: Anaphylactic reaction (throat swelling, low blood pressure)"),
    ("", "within 20 minutes of the third injection. Treated with adrenaline in clinic."),
    ("", "Onset date: 2026-12-07"),
    ("", "Seriousness: Life-threatening"),
    ("", "Outcome: Recovered"),
]

PORTAL_14 = """\
PATIENT SUPPORT PORTAL - SECURE MESSAGE
Submitted: 2026-12-11 21:15
Channel: patient portal

Hi, my father has been taking Cardiolix 5 mg twice daily since October for his heart rhythm. He is 71 years old and lives with us in Mumbai.
Since 6 December 2026 he has had frequent nosebleeds and some bruising on his arms. He has not been to hospital, and the nosebleeds are getting better since his doctor checked his blood.
Should we be worried?
"""

EMAIL_15 = """\
From: Retail Pharmacy Desk <pharmacy.desk@citychemist.example>
To: drug.safety@pharma.example
Date: Thu, 10 Dec 2026 12:30:00 +0530
Subject: Possible side effect - Oncovira
MIME-Version: 1.0
Content-Type: text/plain; charset="utf-8"

Hello,

A customer collecting a prescription today told our pharmacist that someone in their family on Oncovira has been coughing and was diagnosed with pneumonitis last week.
They did not want to share any details about who the patient is.
We are passing this on as required.

Thanks,
Pharmacy desk, Kolkata
"""

FAX_16 = """\
AFFILIATE SAFETY DESK - FAX TRANSCRIPTION
Received: 08/12/2026
Intake ref: AE-2026-0212
Reporter: Physician (haematologist), Delhi, India

Patient initials: V.S., 63 yo male on Hemavance (rexolutide) 10 mg/kg every 2 weeks for anaemia.
Onset date: 2026-12-28
Platelet count dropped to 40 x10^9/L on a routine blood test; thrombocytopenia considered related to Hemavance. Next infusion delayed.
Outcome: not yet recovered.
"""

FAX_17 = """\
AFFILIATE SAFETY DESK - FAX TRANSCRIPTION
Received: 10/12/2026
Intake ref: AE-2026-0212
Reporter: Physician (haematologist), Delhi, India
Note: corrected re-send. The onset date on the earlier fax was a transcription error.

Patient initials: V.S., 63 yo male on Hemavance (rexolutide) 10 mg/kg every 2 weeks for anaemia.
Onset date: 2026-11-28
Platelet count dropped to 40 x10^9/L on a routine blood test; thrombocytopenia considered related to Hemavance. Next infusion delayed.
Outcome: not yet recovered.
"""

README = """\
# Demo inbox: fresh documents (not ingested yet)

These files are NOT in the app's sample list, so they are new to the pipeline.
Drag each one onto the upload area on the Ingest page, in this order.
After using a file, move it into `used/`. Whatever is left here is still unused.
To get a clean set back: `python scripts/make_demo_inbox.py`

| File | What happens | Talking point |
|---|---|---|
| 11_email_initial_neurexa_seizure.eml | New case AE-2026-0210 v1, SERIOUS (hospitalisation) | Regulatory clock starts: day 0 = 4 Dec, due 19 Dec |
| 12_call_center_followup_neurexa.txt | Same case -> v2, outcome Recovering -> Recovered | CDC + SCD Type 2: v1 kept with valid_to; seriousness stays sticky |
| 13_pdf_form_immunora_anaphylaxis.pdf | New case AE-2026-0211, life-threatening | Semi-structured PDF: labelled fields parsed from the PDF text |
| 14_portal_message_cardiolix_nosebleeds.txt | New case AE-2026-90xx, non-serious | No case reference: system assigns a deterministic id; consumer reporter |
| 15_email_no_identifiable_patient.eml | QUARANTINE: no identifiable patient | ICH E2D minimum criteria; rejected, not dropped; reason recorded |
| 16_fax_onset_date_typo_hemavance.txt | QUARANTINE: two reasons (onset in the future, onset after received) | Data-quality rules; one document can fail several rules |
| 17_fax_corrected_resend_hemavance.txt | New case AE-2026-0212 v1 | Fix at the source: the corrected re-send passes; the bad one stays in quarantine for audit |
| (drag 11 again) | "Duplicate": nothing new in Bronze, Silver or Gold | Idempotency: sha256 content hash |

Then: Dashboard (December bars, regulatory clock), Cases (AE-2026-0210 history),
Quarantine (15 and 16 with reasons), SQL (`SELECT * FROM gold.v_regulatory_clock`).
"""


def write_pdf(path: Path) -> None:
    pdf = FPDF(format="A4")
    pdf.set_creation_date(datetime(2026, 12, 9, tzinfo=timezone.utc))  # fixed date keeps the sha256 stable
    pdf.add_page()
    for style, line in PDF_13:
        pdf.set_font("Helvetica", style, 14 if style else 10)
        pdf.cell(0, 10 if style else 6, line, new_x="LMARGIN", new_y="NEXT")
    pdf.output(str(path))


def main() -> None:
    (OUT / "used").mkdir(parents=True, exist_ok=True)
    files = {
        "11_email_initial_neurexa_seizure.eml": EMAIL_11,
        "12_call_center_followup_neurexa.txt": CALL_12,
        "14_portal_message_cardiolix_nosebleeds.txt": PORTAL_14,
        "15_email_no_identifiable_patient.eml": EMAIL_15,
        "16_fax_onset_date_typo_hemavance.txt": FAX_16,
        "17_fax_corrected_resend_hemavance.txt": FAX_17,
        "README.md": README,
    }
    for name, text in files.items():
        (OUT / name).write_bytes(text.encode("utf-8"))  # bytes: LF line endings on every OS
    write_pdf(OUT / "13_pdf_form_immunora_anaphylaxis.pdf")
    print(f"wrote {len(files) + 1} files to {OUT}")


if __name__ == "__main__":
    main()
