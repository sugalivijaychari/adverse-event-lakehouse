"""Turn uploaded bytes (email, PDF, text, JSON) into plain text for extraction."""
import email
import io
import json
import re
from email import policy

from pypdf import PdfReader


def extract_text(file_name: str, data: bytes) -> tuple[str, str]:
    """Return (text, content_type) for a raw document."""
    name = file_name.lower()
    if name.endswith(".eml"):
        return _email_text(data), "message/rfc822"
    if name.endswith(".pdf"):
        reader = PdfReader(io.BytesIO(data))
        text = "\n".join((page.extract_text() or "") for page in reader.pages)
        return text.strip(), "application/pdf"
    if name.endswith(".json"):
        try:
            return json.dumps(json.loads(data), indent=2, ensure_ascii=False), "application/json"
        except ValueError:
            pass
    return data.decode("utf-8", errors="replace").strip(), "text/plain"


def _email_text(data: bytes) -> str:
    msg = email.message_from_bytes(data, policy=policy.default)
    body_part = msg.get_body(preferencelist=("plain", "html"))
    body = body_part.get_content() if body_part is not None else ""
    if body_part is not None and body_part.get_content_type() == "text/html":
        body = re.sub(r"<[^>]+>", " ", body)  # crude HTML strip; good enough for intake mail
    headers = "\n".join(
        f"{h}: {msg[h]}" for h in ("From", "To", "Date", "Subject") if msg[h] is not None
    )
    return f"{headers}\n\n{body.strip()}"


def detect_channel(file_name: str, text: str) -> str:
    """Best-effort guess of where a document came from (stored in Bronze metadata)."""
    name = file_name.lower()
    lowered = text[:2000].lower()
    if name.endswith(".eml"):
        return "email"
    if name.endswith(".pdf"):
        return "pdf_form"
    if name.endswith(".json"):
        return "api"
    if "call centre" in lowered or "call center" in lowered or "call log" in lowered:
        return "call_center"
    if "portal" in lowered:
        return "patient_portal"
    if "fax" in lowered:
        return "fax"
    return "other"
