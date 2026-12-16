"""Bronze: land the raw document exactly once (content-hash idempotency).

Bronze is append-only and immutable. Because the original bytes are kept, Silver
and Gold can always be rebuilt from here (see run.replay_all).
"""
import hashlib

from ..parsing import detect_channel, extract_text


def land(conn, file_name: str, data: bytes, source_channel: str | None = None) -> dict:
    sha256 = hashlib.sha256(data).hexdigest()

    # Fast path: identical bytes already landed -> no parsing, no new row.
    existing = conn.execute(
        "SELECT doc_id FROM bronze.raw_documents WHERE sha256 = %s", (sha256,)
    ).fetchone()
    if existing:
        return {"doc_id": existing["doc_id"], "duplicate": True, "sha256": sha256}

    text, content_type = extract_text(file_name, data)
    text = text.replace("\x00", "")  # PostgreSQL TEXT cannot store NUL bytes
    channel = source_channel or detect_channel(file_name, text)

    # ON CONFLICT makes the insert itself idempotent, even if two uploads race.
    row = conn.execute(
        """
        INSERT INTO bronze.raw_documents
            (file_name, content_type, source_channel, sha256, size_bytes, raw_bytes, raw_text)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (sha256) DO NOTHING
        RETURNING doc_id, ingested_at
        """,
        (file_name, content_type, channel, sha256, len(data), data, text),
    ).fetchone()
    if row is None:  # lost the race: another request landed the same bytes first
        existing = conn.execute(
            "SELECT doc_id FROM bronze.raw_documents WHERE sha256 = %s", (sha256,)
        ).fetchone()
        return {"doc_id": existing["doc_id"], "duplicate": True, "sha256": sha256}

    return {
        "doc_id": row["doc_id"],
        "duplicate": False,
        "sha256": sha256,
        "raw_text": text,
        "ingested_at": row["ingested_at"],
        "channel": channel,
        "size_bytes": len(data),
    }
