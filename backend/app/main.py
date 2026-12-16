"""FastAPI application: ingestion endpoints + read API for the React UI."""
from __future__ import annotations

import json
import logging
import time
from typing import Literal
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import PurePath

from fastapi import FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from . import assistant, databricks_sync, read_api, sql_console
from .assistant import usage as assistant_usage
from .config import settings
from .db import init_db, pool
from .extraction.llm import breaker
from .parsing import extract_text
from .pipeline.run import replay_all, run_document

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield
    pool.close()


app = FastAPI(
    title="Adverse Event Intake Lakehouse API",
    description="Unstructured adverse-event reports -> Bronze -> Silver -> Gold (PostgreSQL).",
    version="1.0.0",
    lifespan=lifespan,
    # Under /api so the docs work through nginx and CloudFront, which only forward /api/*.
    docs_url="/api/docs",
    redoc_url=None,
    openapi_url="/api/openapi.json",
)


# ------------------------------------------------------------------ health ----
@app.get("/api/health")
def health():
    try:
        with pool.connection() as conn:
            conn.execute("SELECT 1")
        db_ok = True
    except Exception:
        db_ok = False
    return {"status": "ok" if db_ok else "degraded", "db": db_ok,
            "extractor": settings.extractor, "llm_provider": settings.llm_provider,
            "llm_model": settings.llm_model, "llm_circuit": breaker.state(),
            "assistant": assistant.enabled()}


# --------------------------------------------------------------- ingestion ----
@app.post("/api/documents")
def upload_document(file: UploadFile = File(...), source_channel: str | None = Form(None)):
    data = file.file.read(settings.max_upload_bytes + 1)
    if not data:
        raise HTTPException(400, "Empty file")
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(413, "File larger than 5 MB")
    name = PurePath(file.filename or "upload.txt").name[:200]
    return run_document(name, data, source_channel)


def _manifest() -> list[dict]:
    path = settings.samples_dir / "manifest.json"
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


@app.get("/api/samples")
def list_samples():
    out = []
    for item in _manifest():
        f = settings.samples_dir / item["name"]
        if f.exists():
            out.append({**item, "size_bytes": f.stat().st_size})
    return out


def _sample_path(name: str):
    if name not in {item["name"] for item in _manifest()}:  # allow-list: no path traversal
        raise HTTPException(404, "Unknown sample")
    return settings.samples_dir / name


@app.post("/api/samples/{name}/ingest")
def ingest_sample(name: str):
    return run_document(name, _sample_path(name).read_bytes())


@app.get("/api/samples/{name}/preview")
def preview_sample(name: str):
    """A sample as the source system sends it (raw file) and the text the pipeline will extract from it."""
    data = _sample_path(name).read_bytes()
    text, content_type = extract_text(name, data)
    binary = content_type == "application/pdf"
    return {"name": name, "content_type": content_type, "size_bytes": len(data),
            "raw": None if binary else data.decode("utf-8", errors="replace"),
            "extracted_text": text}


@app.get("/api/samples/{name}/file")
def sample_file(name: str):
    """The original sample file, shown inline (PDF in the browser's viewer, everything else as plain text)."""
    path = _sample_path(name)
    media = "application/pdf" if path.suffix.lower() == ".pdf" else "text/plain; charset=utf-8"
    return Response(path.read_bytes(), media_type=media, headers={
        "Content-Disposition": f'inline; filename="{name}"', "X-Content-Type-Options": "nosniff"})


@app.post("/api/pipeline/replay")
def replay():
    return replay_all()


@app.post("/api/admin/reset")
def reset_everything(x_admin_token: str | None = Header(None)):
    if not settings.admin_token or x_admin_token != settings.admin_token:
        raise HTTPException(403, "Admin token required")
    with pool.connection() as conn:
        conn.execute(
            "TRUNCATE gold.ae_case, gold.ae_case_history, gold.dim_product, silver.ae_reports, "
            "silver.quarantine, bronze.raw_documents, ops.pipeline_events RESTART IDENTITY"
        )
    databricks_sync.reset_watermark()
    return {"status": "reset"}


# ------------------------------------------------------------------- reads ----
@app.get("/api/documents")
def documents():
    return read_api.list_documents()


@app.get("/api/documents/{doc_id}")
def document(doc_id: int):
    doc = read_api.get_document(doc_id)
    if doc is None:
        raise HTTPException(404, "Document not found")
    return doc


@app.get("/api/cases")
def cases():
    return read_api.list_cases()


@app.get("/api/cases/{case_id}")
def case(case_id: str):
    found = read_api.get_case(case_id)
    if found is None:
        raise HTTPException(404, "Case not found")
    return found


@app.get("/api/quarantine")
def quarantine():
    return read_api.list_quarantine()


@app.get("/api/metrics")
def metrics():
    return read_api.metrics()


@app.get("/api/changes")
def changes(since: datetime | None = None):
    """CDC feed for downstream consumers (e.g. a Databricks job polling with a watermark)."""
    return read_api.changes_since(since)


# --------------------------------------------------------------------- SQL ----
class SqlRequest(BaseModel):
    query: str


@app.get("/api/sql/examples")
def sql_examples():
    return sql_console.EXAMPLES


@app.post("/api/sql")
def run_sql(req: SqlRequest):
    try:
        return sql_console.run_query(req.query)
    except sql_console.QueryError as exc:
        raise HTTPException(400, str(exc)) from exc


# ---------------------------------------------------------------- assistant ----
class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1, max_length=20)


def _session(x_session_id: str | None) -> str:
    if not assistant_usage.valid_session(x_session_id):
        raise HTTPException(400, "Missing or invalid X-Session-Id header")
    return x_session_id


@app.get("/api/assistant/usage")
def assistant_usage_left(x_session_id: str | None = Header(None)):
    """Questions this browser session has left, per feature."""
    session = _session(x_session_id)
    left = {f: assistant_usage.remaining(f, session) for f in assistant_usage.FEATURES}
    return {"enabled": assistant.enabled(), "limit": settings.assistant_session_limit,
            "remaining": left, "model": settings.anthropic_model}


def _answer(feature: str, question: str, call, request: Request, session: str) -> dict:
    if not assistant.enabled():
        raise HTTPException(503, "The AI assistant is not configured on this server")
    client = assistant_usage.client_hash(request.headers.get("x-forwarded-for"),
                                         request.client.host if request.client else None)
    try:
        log_id, left = assistant_usage.reserve(feature, session, client, question)
    except assistant_usage.LimitReached as exc:
        raise HTTPException(429, str(exc)) from exc
    t0 = time.monotonic()
    out = None
    try:
        out = call()
        return {**{k: v for k, v in out.items() if k != "usage"},
                "queries": [{"query": q["query"], "error": q.get("error")} for q in out["queries"]],
                "remaining": left, "limit": settings.assistant_session_limit,
                "latency_ms": int((time.monotonic() - t0) * 1000)}
    except assistant.AssistantError as exc:
        raise HTTPException(502, str(exc)) from exc
    except Exception as exc:  # Anthropic API errors, timeouts
        logging.getLogger(__name__).warning("assistant failed: %s", exc)
        raise HTTPException(502, "Claude could not answer right now. Please try again.") from exc
    finally:
        assistant_usage.finish(
            log_id, ok=out is not None, answer=out["answer"] if out else None,
            queries=[q["query"] for q in out["queries"]] if out else [],
            usage=out["usage"] if out else None, latency_ms=int((time.monotonic() - t0) * 1000))


@app.post("/api/assistant/sql")
def assistant_sql(req: AskRequest, request: Request, x_session_id: str | None = Header(None)):
    """Plain-English question -> Claude writes and runs read-only SQL -> answer + result table."""
    session = _session(x_session_id)
    return _answer("sql", req.question, lambda: assistant.ask_sql(req.question), request, session)


@app.post("/api/assistant/chat")
def assistant_chat(req: ChatRequest, request: Request, x_session_id: str | None = Header(None)):
    """Project assistant: answers questions about this project, with live data via SQL."""
    session = _session(x_session_id)
    if req.messages[-1].role != "user":
        raise HTTPException(400, "The last message must be the user's question")
    history = [m.model_dump() for m in req.messages]
    return _answer("chat", req.messages[-1].content, lambda: assistant.chat(history), request, session)


# -------------------------------------------------------------- Databricks ----
@app.get("/api/databricks/status")
def databricks_status():
    return databricks_sync.status()


@app.post("/api/databricks/sync")
def databricks_push(full_refresh: bool = False):
    """Push Gold changes since the last watermark into a Delta table (MERGE)."""
    try:
        return databricks_sync.sync(full_refresh=full_refresh)
    except databricks_sync.DatabricksError as exc:
        raise HTTPException(409 if "wait" in str(exc) or "already" in str(exc) else 502, str(exc)) from exc
