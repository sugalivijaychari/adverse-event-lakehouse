"""Runtime settings, read once from environment variables (12-factor style)."""
import os
from dataclasses import dataclass, field
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    database_url: str = os.getenv(
        "DATABASE_URL", "postgresql://aelake:aelake-local@localhost:5432/aelake"
    )
    # Separate low-privilege login used only by the read-only SQL console.
    analyst_password: str = os.getenv("ANALYST_PASSWORD", "analyst-local")
    analyst_database_url: str = os.getenv(
        "ANALYST_DATABASE_URL", "postgresql://analyst:analyst-local@localhost:5432/aelake"
    )
    extractor: str = os.getenv("EXTRACTOR", "rules").lower()  # rules | auto | bedrock
    aws_region: str = os.getenv("AWS_REGION", "ap-south-1")
    bedrock_model_id: str = os.getenv(
        "BEDROCK_MODEL_ID", "in.anthropic.claude-haiku-4-5-20251001-v1:0"
    )
    admin_token: str = os.getenv("ADMIN_TOKEN", "")
    # Optional: push Gold changes to Databricks via the SQL Statement Execution API.
    databricks_host: str = os.getenv("DATABRICKS_HOST", "")
    databricks_token: str = os.getenv("DATABRICKS_TOKEN", "")
    databricks_warehouse_id: str = os.getenv("DATABRICKS_WAREHOUSE_ID", "")
    databricks_schema: str = os.getenv("DATABRICKS_SCHEMA", "workspace.ae_lakehouse")
    samples_dir: Path = field(
        default_factory=lambda: Path(os.getenv("SAMPLES_DIR", str(_REPO_ROOT / "samples")))
    )
    max_upload_bytes: int = 5 * 1024 * 1024


settings = Settings()
