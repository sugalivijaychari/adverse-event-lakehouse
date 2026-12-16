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
    # rules: regex + dictionaries only. claude: Anthropic API first, rules as fallback.
    # bedrock: Amazon Bedrock first, rules as fallback. auto: claude if a key is set, else bedrock.
    extractor: str = os.getenv("EXTRACTOR", "rules").lower()
    anthropic_api_key: str = os.getenv("ANTHROPIC_API_KEY", "")
    anthropic_model: str = os.getenv("ANTHROPIC_MODEL", "claude-opus-5-5")
    anthropic_effort: str = os.getenv("ANTHROPIC_EFFORT", "low")
    aws_region: str = os.getenv("AWS_REGION", "ap-south-1")
    bedrock_model_id: str = os.getenv(
        "BEDROCK_MODEL_ID", "in.anthropic.claude-haiku-4-5-20251001-v1:0"
    )
    # AI assistant (SQL tab "Ask" and the chat bubble). Needs ANTHROPIC_API_KEY.
    assistant_enabled: bool = os.getenv("ASSISTANT_ENABLED", "true").lower() != "false"
    assistant_effort: str = os.getenv("ASSISTANT_EFFORT", "low")
    assistant_session_limit: int = int(os.getenv("ASSISTANT_SESSION_LIMIT", "20"))  # per feature
    assistant_hourly_limit: int = int(os.getenv("ASSISTANT_HOURLY_LIMIT", "60"))    # per visitor
    assistant_daily_limit: int = int(os.getenv("ASSISTANT_DAILY_LIMIT", "300"))     # whole site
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

    @property
    def llm_provider(self) -> str | None:
        """Which LLM the extractor calls first, or None for rules only."""
        if self.extractor == "claude":
            return "anthropic"
        if self.extractor == "bedrock":
            return "bedrock"
        if self.extractor == "auto":
            return "anthropic" if self.anthropic_api_key else "bedrock"
        return None

    @property
    def llm_model(self) -> str | None:
        return {"anthropic": self.anthropic_model, "bedrock": self.bedrock_model_id}.get(self.llm_provider or "")


settings = Settings()
