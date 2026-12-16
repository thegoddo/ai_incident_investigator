from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Read from environment variables or `.env`. Defaults match docker-compose.yml."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    kafka_bootstrap: str = "127.0.0.1:19092"
    redis_url: str = "redis://127.0.0.1:16379/0"
    database_url: str = "postgresql+asyncpg://incidents:incidents@127.0.0.1:15432/incidents"
    otlp_endpoint: str | None = "http://127.0.0.1:14318/v1/traces"
    topic_prefix: str = ""

    # Off for a public demo that only takes uploaded files and has no Kafka, Redis or workers.
    live: bool = True
    # Off where strangers can reach the app, so they cannot replace or delete the owner's key.
    allow_key_changes: bool = True

    window_seconds: int = 10
    # How long to wait after an incident last spread before investigating it.
    settle_seconds: float = 15

    # The agent uses Claude if its key is set, otherwise Gemini. Without any key, incidents
    # get the statistical report instead.
    anthropic_api_key: SecretStr | None = None
    anthropic_model: str = "claude-opus-5-5"
    gemini_api_key: SecretStr | None = None
    gemini_model: str = "gemini-3.8-flash"
