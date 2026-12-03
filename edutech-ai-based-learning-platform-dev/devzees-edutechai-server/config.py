"""
EduTechAI — Application Configuration

Reads all settings from .env file. Every model name, API key, and provider URL
is configurable here so you can swap providers without touching code.
"""

import os
from enum import Enum
from pathlib import Path
from typing import Any

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def sync_streamlit_secrets() -> None:
    """
    Safely synchronize Streamlit secrets (from secrets.toml or Streamlit Cloud Secrets)
    into os.environ so Pydantic Settings and backend services can read them.

    Catches StreamlitSecretNotFoundError and other exceptions gracefully
    when no secrets file or cloud secrets are configured.
    """
    try:
        import streamlit as st
        secrets_obj = getattr(st, "secrets", None)
        if secrets_obj is None:
            return

        def _flatten_secrets(data: Any, prefix: str = "") -> None:
            if hasattr(data, "items"):
                for k, v in data.items():
                    key_str = str(k)
                    flat_key = f"{prefix}{key_str}"
                    if hasattr(v, "items"):
                        _flatten_secrets(v, prefix=f"{flat_key}_")
                    else:
                        val_str = str(v)
                        for candidate_key in (key_str, key_str.upper(), flat_key, flat_key.upper()):
                            if candidate_key not in os.environ:
                                os.environ[candidate_key] = val_str

        _flatten_secrets(secrets_obj)
    except Exception:
        # Streamlit not running, no secrets.toml found, or empty secrets on Streamlit Cloud
        pass


# Run safe secrets sync upon module import
sync_streamlit_secrets()


class LLMProvider(str, Enum):
    """Supported LLM inference providers."""

    GROQ = "groq"
    OLLAMA = "ollama"
    OPENAI_COMPATIBLE = "openai_compatible"
    GEMINI = "gemini"


class Settings(BaseSettings):
    """
    Central configuration — loaded from .env file.

    To switch LLM providers, just change the .env values:
        LLM_PROVIDER=ollama
        LLM_BASE_URL=http://localhost:11434/v1
        ORCHESTRATOR_MODEL=llama3.1:8b
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ─── LLM Provider ───────────────────────────────────────────
    llm_provider: LLMProvider = LLMProvider.GROQ
    llm_base_url: str | None = None
    groq_api_key: str = ""
    gemini_api_key: str = ""
    groq_fallback_model: str = Field(
        default="openai/gpt-oss-20b",
        description="Groq model to use when automatically falling back from Gemini",
    )
    llm_timeout: float = Field(default=120.0, description="Max timeout in seconds for LLM responses")
    llm_connect_timeout: float = Field(default=5.0, description="TCP/TLS connect timeout in seconds for LLM APIs")
    llm_read_timeout: float = Field(default=30.0, description="Read timeout in seconds for non-streaming LLM APIs")
    llm_stream_timeout: float = Field(default=30.0, description="Per-chunk stream read timeout in seconds")
    llm_overall_timeout: float = Field(default=60.0, description="Overall deadline in seconds for a single LLM call")
    gemini_fast_fail_timeout: float = Field(
        default=12.0,
        description="Fast-fail read timeout (seconds) for Gemini when Groq fallback is configured",
    )
    llm_circuit_breaker_cooldown: float = Field(
        default=60.0,
        description="Seconds before half-open recovery probe after transient 5xx/timeout failures",
    )
    llm_circuit_breaker_quota_cooldown: float = Field(
        default=300.0,
        description="Seconds before retrying primary provider after daily quota exhaustion",
    )

    # ─── Model Assignments (per agent) ──────────────────────────
    orchestrator_model: str = "llama-3.1-8b-instant"
    socratic_tutor_model: str = "llama-3.1-8b-instant"
    quiz_agent_model: str = "llama-3.1-8b-instant"

    # ─── YouTube ─────────────────────────────────────────────────
    youtube_api_key: str = ""
    youtube_max_results: int = 5
    youtube_daily_search_limit: int = 100
    free_youtube_limit: int = 1
    pro_youtube_limit: int = 3
    ultra_youtube_limit: int = 5

    # ─── Socratic Follow-up Limits ───────────────────────────────
    free_followup_limit: int = 1
    pro_followup_limit: int = 5

    # ─── Academic APIs ───────────────────────────────────────────
    openalex_email: str = ""
    semantic_scholar_api_key: str = ""
    openalex_api_url: str = "https://api.openalex.org/works"
    semantic_scholar_api_url: str = "https://api.semanticscholar.org/graph/v1/paper/search"
    arxiv_api_url: str = "https://export.arxiv.org/api/query"

    # ─── Database ────────────────────────────────────────────────
    database_url: str = "sqlite+aiosqlite:///./data/edutechai.db"
    database_schema: str = "edutechAI"
    auto_create_tables: bool = True

    # ─── Vector Store ────────────────────────────────────────────
    chroma_persist_dir: str = "./data/chroma_db"
    chroma_collection_name: str = "youtube_transcripts"

    # ─── Server ──────────────────────────────────────────────────
    host: str = "127.0.0.1"
    port: int = 8000
    debug: bool = True

    # ─── JWT Security & Auth ─────────────────────────────────────
    jwt_secret_key: str = "D5rTsC2QeoxN3LRGPcFR6KJX5Z/SXw/J8JINJ2Kh35c="
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60
    owner_email: str = Field(
        default="bhoyaraniket009@gmail.com",
        description="Authoritative owner account email granted full system and learning access override",
    )

    # ─── Rate Limiting ───────────────────────────────────────────
    groq_max_retries: int = Field(default=3, description="Max retries on Groq rate limit")
    groq_retry_delay: float = Field(default=1.0, description="Base delay between retries (seconds)")

    @field_validator("database_url")
    @classmethod
    def normalize_database_url(cls, v: str) -> str:
        """Ensure async driver (asyncpg) is used for PostgreSQL connections."""
        if v.startswith("postgres://"):
            return "postgresql+asyncpg://" + v[len("postgres://"):]
        if v.startswith("postgresql://"):
            return "postgresql+asyncpg://" + v[len("postgresql://"):]
        return v

    @field_validator("groq_api_key")
    @classmethod
    def validate_groq_key(cls, v: str, info) -> str:
        """Warn if Groq key is missing when provider is Groq."""
        # We don't raise here — key might be set later or provider might change
        return v

    @model_validator(mode="after")
    def validate_provider_keys(self) -> "Settings":
        """Validate required API keys for configured providers."""
        if self.llm_provider == LLMProvider.GEMINI and not (self.gemini_api_key and self.gemini_api_key.strip()):
            raise ValueError("GEMINI_API_KEY is required when LLM_PROVIDER is 'gemini'.")
        return self

    @property
    def data_dir(self) -> Path:
        """Ensure data directory exists and return its path."""
        path = Path("./data")
        path.mkdir(parents=True, exist_ok=True)
        return path

    def get_model_for_agent(self, agent_name: str) -> str:
        """Get the configured model name for a specific agent."""
        model_map = {
            "orchestrator": self.orchestrator_model,
            "socratic_tutor": self.socratic_tutor_model,
            "quiz_agent": self.quiz_agent_model,
        }
        return model_map.get(agent_name, self.orchestrator_model)


# ─── Singleton ───────────────────────────────────────────────────
_settings: Settings | None = None


def get_settings() -> Settings:
    """Get or create the global settings instance."""
    global _settings
    if _settings is None:
        sync_streamlit_secrets()
        _settings = Settings()
    return _settings
