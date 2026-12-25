from pathlib import Path

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Local runs read .env from the project root. Compose injects the same settings.
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env", extra="ignore"
    )
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_user: str = "praxis"
    postgres_password: str = Field(min_length=1)
    postgres_db: str = "praxis_v2"
    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: str = ""
    # Keep the environment variable names already in use on EC2.
    app_url: str = Field(
        "http://localhost:8080",
        validation_alias=AliasChoices("app_url", "app_base_url"),
    )
    secret_key: str = Field(min_length=32)
    resend_api_key: str = ""
    resend_from_email: str = ""
    access_minutes: int = Field(
        30,
        gt=0,
        validation_alias=AliasChoices("access_minutes", "access_token_expire_minutes"),
    )
    refresh_days: int = Field(
        7,
        gt=0,
        validation_alias=AliasChoices("refresh_days", "refresh_token_expire_days"),
    )
    openai_api_key: str = ""
    default_model: str = "gpt-5.4-mini"
    fast_model: str = "gpt-5.4-nano"
    history_limit: int = Field(30, ge=2, le=100)
    chat_timeout: int = Field(150, ge=10)
    max_images: int = Field(5, ge=1, le=10)
    llama_cloud_api_key: str = ""
    embedding_model: str = "text-embedding-3-small"
    rag_top_k: int = Field(10, ge=1, le=50)
    max_context_chars: int = Field(60000, ge=1000)
    documents_collection: str = "praxis_v2_documents"
    aws_s3_bucket: str = ""
    aws_s3_region: str = "ap-south-1"
    tavily_api_key: str = ""
    firecrawl_api_key: str = ""
    exa_api_key: str = ""
    memory_collection: str = "praxis_v2_memories"
    max_rounds: int = Field(3, ge=1, le=5)
    max_tasks: int = Field(8, ge=1, le=16)
    max_parallel: int = Field(4, ge=1, le=4)
    specialist_timeout: int = Field(45, gt=0)
