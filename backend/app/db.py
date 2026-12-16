"""PostgreSQL connection pool and schema bootstrap."""
from pathlib import Path

from psycopg import sql
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from .config import settings

# autocommit=True: every write path opens an explicit `with conn.transaction():`
# block, so transaction boundaries are visible in the code (Bronze commits on its
# own; Silver + Gold commit together, atomically).
pool = ConnectionPool(
    settings.database_url,
    min_size=1,
    max_size=10,
    kwargs={"autocommit": True, "row_factory": dict_row},
    open=False,
)

SCHEMAS = ("bronze", "silver", "gold", "ops")


def init_db() -> None:
    """Open the pool, create/upgrade all tables, and set up the read-only analyst role."""
    pool.open(wait=True, timeout=60)
    ddl = (Path(__file__).parent / "schema.sql").read_text(encoding="utf-8")
    with pool.connection() as conn:
        with conn.transaction():
            # Serialise concurrent startups (e.g. two uvicorn workers) while running DDL.
            conn.execute("SELECT pg_advisory_xact_lock(424242)")
            conn.execute(ddl)
            _ensure_analyst_role(conn)


def _ensure_analyst_role(conn) -> None:
    conn.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'analyst') THEN
                CREATE ROLE analyst LOGIN;
            END IF;
        END $$;
        """
    )
    conn.execute(
        sql.SQL("ALTER ROLE analyst WITH LOGIN PASSWORD {}").format(
            sql.Literal(settings.analyst_password)
        )
    )
    # Defence in depth for the public SQL console: read-only by default + short timeout.
    conn.execute("ALTER ROLE analyst SET default_transaction_read_only = on")
    conn.execute("ALTER ROLE analyst SET statement_timeout = '3s'")
    schemas = sql.SQL(", ").join(sql.Identifier(s) for s in SCHEMAS)
    conn.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO analyst").format(schemas))
    conn.execute(sql.SQL("GRANT SELECT ON ALL TABLES IN SCHEMA {} TO analyst").format(schemas))
    # raw_bytes can be large; the analyst does not need it.
    conn.execute("REVOKE SELECT ON bronze.raw_documents FROM analyst")
    # Visitors' questions are not for the public SQL console.
    conn.execute("REVOKE SELECT ON ops.assistant_log FROM analyst")
    conn.execute(
        """
        GRANT SELECT (doc_id, file_name, content_type, source_channel, sha256,
                      size_bytes, raw_text, ingested_at)
        ON bronze.raw_documents TO analyst
        """
    )
