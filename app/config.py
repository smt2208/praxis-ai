"""
app/config.py

Centralized application configuration loaded from environment variables and .env.
Structured into logical domains: Server, Database, AI Providers, RAG, Auth, Email & Observability.
"""
from functools import lru_cache

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# Global Model Identifiers (kept as module-level defaults for backwards compatibility;
# prefer reading Settings.default_model / Settings.fast_model via get_settings()).
DEFAULT_MODEL: str = "gpt-5.4-mini-2026-03-17"  # Primary multi-agent reasoning model
FAST_MODEL: str = "gpt-5.4-nano"                # Lightweight evaluator / quality gate model
EMBEDDING_MODEL: str = "text-embedding-3-small"
SPARSE_MODEL: str = "Qdrant/bm25"


class Settings(BaseSettings):
    # ── Server & Runtime ──────────────────────────────────────────────────────
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    api_reload: bool = False
    app_base_url: str = "https://praxisapp.online"
    cors_origins: str = "*"
    max_context_chars: int = Field(default=120_000, ge=1_000)

    # ── Rate Limits (slowapi format, e.g. "7/minute") ────────────────────────
    rate_limit_chat: str = "7/minute"
    rate_limit_login: str = "10/minute"
    rate_limit_register: str = "5/minute"
    rate_limit_forgot_password: str = "5/minute"

    # ── Security & Authentication (JWT) ───────────────────────────────────────
    secret_key: str
    algorithm: str = "HS256"
    access_token_expire_minutes: int = Field(default=30, ge=1)
    refresh_token_expire_days: int = Field(default=7, ge=1)

    # ── PostgreSQL Database (AWS RDS) ─────────────────────────────────────────
    postgres_user: str
    postgres_password: str
    postgres_host: str
    postgres_port: int = 5432
    postgres_db: str

    # ── Vector Database (Qdrant) ──────────────────────────────────────────────
    qdrant_url: str
    qdrant_api_key: str = ""
    qdrant_collection_name: str = "collection"

    # ── AI & Agent Providers ──────────────────────────────────────────────────
    openai_api_key: str
    default_model: str = DEFAULT_MODEL
    fast_model: str = FAST_MODEL
    embedding_model: str = EMBEDDING_MODEL
    sparse_model: str = SPARSE_MODEL
    llama_cloud_api_key: str = ""
    mem0_collection_name: str = "praxis_memories"

    # ── RAG, Ingestion & Agent Limits ─────────────────────────────────────────
    rag_top_k: int = Field(default=10, ge=1, le=50)
    rag_chunk_size: int = Field(default=800, ge=100)
    rag_chunk_overlap: int = Field(default=100, ge=0)
    max_upload_bytes: int = Field(default=20 * 1024 * 1024, ge=1024)
    max_download_bytes: int = Field(default=50 * 1024 * 1024, ge=1024)
    max_images_per_message: int = Field(default=5, ge=1, le=10)
    max_research_iterations: int = Field(default=3, ge=1, le=10)

    # ── Web Search Providers (LangGraph Web Search Subgraph) ──────────────────
    firecrawl_api_key: str = ""
    tavily_api_key: str = ""
    exa_api_key: str = ""

    # ── Email Service (Resend) ────────────────────────────────────────────────
    resend_api_key: str = ""
    resend_from_email: str = "onboarding@praxisapp.online"
    resend_from_name: str = "Praxis"

    # ── AWS S3 (Image Persistence) ───────────────────────────────────────────
    aws_access_key_id: str = ""
    aws_secret_access_key: str = ""
    aws_s3_bucket: str = Field(
        default="",
        validation_alias=AliasChoices("AWS_S3_BUCKET", "S3_BUCKET_NAME"),
    )
    aws_s3_region: str = Field(
        default="ap-south-1",
        validation_alias=AliasChoices("AWS_S3_REGION", "AWS_REGION_NAME"),
    )

    # ── Observability & Tracing (LangSmith) ────────────────────────────────────
    langchain_tracing_v2: str = "false"
    langchain_api_key: str = ""
    langchain_project: str = "praxis-ai"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def cors_origins_list(self) -> list[str]:
        """Parse comma-separated CORS_ORIGINS into a normalized list."""
        origins = [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]
        return origins or ["*"]


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]

