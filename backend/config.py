"""Central configuration loaded from environment variables via pydantic-settings."""

from __future__ import annotations

import os
import tempfile
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_LOCAL_DATA_DIR = "backend/data"
RENDER_PERSISTENT_DATA_DIR = "/var/data"
DEFAULT_DEV_SESSION_SECRET = "dev-change-me-in-production"


def _is_temp_path(path: Path) -> bool:
    """Return True if ``path`` resolves inside an OS temporary directory."""
    resolved = path.resolve()
    temp_roots = [Path(tempfile.gettempdir()).resolve(), Path("/tmp").resolve()]
    if Path("/var/tmp").exists():
        temp_roots.append(Path("/var/tmp").resolve())
    return any(resolved == root or root in resolved.parents for root in temp_roots)


class Settings(BaseSettings):
    """Typed application settings for AgriVeda backend."""

    model_config = SettingsConfigDict(
        env_file=(str(PROJECT_ROOT / ".env"), ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Runtime environment
    environment: Literal["development", "test", "production"] = "development"
    allow_ephemeral_demo: bool = False

    # Storage paths
    data_dir: str = DEFAULT_LOCAL_DATA_DIR
    sqlite_path: str | None = None
    chroma_path: str | None = None
    chroma_collection_name: str = "agriveda_knowledge"
    chroma_collection_version: str = "v1"

    # Server & CORS
    host: str = "0.0.0.0"
    port: int = Field(default=8000, ge=1, le=65535)
    allowed_origins: list[str] | str = Field(
        default="http://localhost:8000,http://127.0.0.1:8000"
    )
    serve_static_frontend: bool = True

    # Security & sessions
    session_secret: SecretStr = SecretStr(DEFAULT_DEV_SESSION_SECRET)
    session_cookie_name: str = "agriveda_session"
    session_ttl_seconds: int = Field(default=2592000, ge=300)
    max_request_bytes: int = Field(default=6 * 1024 * 1024, ge=1024)
    max_upload_mb: int = Field(default=5, ge=1, le=20)
    rate_limit_requests: int = Field(default=60, ge=1)
    rate_limit_session_requests: int = Field(default=60, ge=1)
    rate_limit_global_requests: int = Field(default=600, ge=10)
    rate_limit_window_seconds: int = Field(default=60, ge=1)
    rate_limit_max_buckets: int = Field(default=5000, ge=50)
    trust_proxy_headers: bool = False
    data_retention_chat_days: int = Field(default=30, ge=1, le=365)
    data_retention_scan_days: int = Field(default=30, ge=1, le=365)

    # Provider secrets (SecretStr prevents accidental repr/log leaks)
    gemini_api_key: SecretStr = SecretStr("")
    groq_api_key: SecretStr = SecretStr("")

    # AI model IDs & flags (never hardcoded in services/routes)
    gemini_flash_lite_model: str = "gemini-3.5-flash-lite"
    gemini_vision_model: str = "gemini-3.5-flash-lite"
    gemini_embed_model: str = "gemini-embedding-2"
    gemini_embed_fallback_model: str = "gemini-embedding-001"
    gemini_embed_dim: int = Field(default=768, ge=128, le=3072)
    groq_fallback_model: str = "openai/gpt-oss-20b"
    whisper_turbo_model: str = "whisper-large-v3-turbo"
    whisper_accuracy_model: str = "whisper-large-v3"
    enable_flashrank: bool = False

    # Voice STT & Edge TTS Configuration
    stt_vocab_prompt: str = (
        "crop, soil, irrigation, spray, fertiliser, disease, tomato, paddy, chilli, cotton, maize, groundnut"
    )
    stt_min_audio_bytes: int = Field(default=1000, ge=100, le=100000)
    stt_max_duration_seconds: float = Field(default=35.0, gt=1.0, le=120.0)
    tts_voice_en: str = "en-IN-PrabhatNeural"
    tts_voice_te: str = "te-IN-MohanNeural"
    tts_voice_hi: str = "hi-IN-MadhurNeural"
    tts_allowed_voices: list[str] | str = (
        "en-IN-PrabhatNeural,te-IN-MohanNeural,hi-IN-MadhurNeural"
    )
    tts_max_chars: int = Field(default=2500, ge=100, le=10000)
    tts_timeout_seconds: float = Field(default=12.0, gt=0.0)
    tts_max_concurrency: int = Field(default=4, ge=1, le=20)
    tts_stream_chunk_bytes: int = Field(default=16384, ge=1024, le=65536)

    # AI Router, Safety & Chat/Scan Constraints
    ai_max_retries: int = Field(default=1, ge=0, le=3)
    ai_retry_max_wait_seconds: float = Field(default=2.0, ge=0.0, le=10.0)
    ai_circuit_failure_threshold: int = Field(default=3, ge=1, le=20)
    ai_circuit_cooldown_seconds: int = Field(default=60, ge=5, le=600)
    llm_max_concurrency: int = Field(default=6, ge=1, le=32)
    scan_max_concurrency: int = Field(default=3, ge=1, le=16)
    stt_max_concurrency: int = Field(default=4, ge=1, le=16)
    request_dedup_ttl_seconds: float = Field(default=2.5, ge=0.0, le=30.0)
    chat_history_limit: int = Field(default=6, ge=0, le=20)
    chat_max_message_chars: int = Field(default=200, ge=10, le=1000)
    chat_max_headline_words: int = Field(default=4, ge=1, le=12)
    chat_max_answer_words: int = Field(default=45, ge=10, le=120)
    scan_max_image_dim: int = Field(default=1024, ge=128, le=2048)
    scan_min_image_dim: int = Field(default=16, ge=1, le=256)
    max_image_pixels: int = Field(default=25_000_000, ge=1_000_000)

    # RAG & Knowledge Base
    knowledge_dir: str = "knowledge"
    reconstruct_chroma_on_empty: bool = True
    rag_chunk_tokens: int = Field(default=400, ge=100, le=2000)
    rag_chunk_overlap_tokens: int = Field(default=60, ge=0, le=400)
    rag_dense_top_k: int = Field(default=10, ge=1, le=50)
    rag_bm25_top_k: int = Field(default=10, ge=1, le=50)
    rag_final_top_k: int = Field(default=4, ge=1, le=10)
    rag_rrf_k: int = Field(default=60, ge=1, le=200)
    rag_min_semantic_similarity: float = Field(default=0.55, ge=0.0, le=1.0)
    rag_min_bm25_score: float = Field(default=0.8, ge=0.0)

    # Network timeouts & External Providers
    request_timeout_seconds: float = Field(default=15.0, gt=0.0)
    scan_timeout_seconds: float = Field(default=20.0, gt=0.0)
    open_meteo_timeout_seconds: float = Field(default=8.0, gt=0.0)
    open_meteo_base_url: str = "https://api.open-meteo.com/v1/forecast"
    open_meteo_api_key: SecretStr = SecretStr("")
    nominatim_base_url: str = "https://nominatim.openstreetmap.org/reverse"
    nominatim_user_agent: str = "AgriVeda/1.0 (https://agriveda.local)"

    # Weather, Geocode & Suggestion Caching
    default_timezone: str = "Asia/Kolkata"
    default_fallback_city: str = "Vijayawada"
    default_fallback_lat: float = 16.5062
    default_fallback_lon: float = 80.6480
    weather_cache_ttl_seconds: int = Field(default=900, ge=60)
    geocode_cache_ttl_seconds: int = Field(default=86400, ge=300)
    suggestion_cache_ttl_seconds: int = Field(default=900, ge=60)

    @field_validator("allowed_origins", "tts_allowed_voices", mode="before")
    @classmethod
    def _parse_allowed_origins(cls, value: object) -> list[str]:
        if isinstance(value, str):
            items = [item.strip() for item in value.split(",") if item.strip()]
            return items
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        raise ValueError("Comma-separated string or list expected")

    @model_validator(mode="after")
    def _validate_policy(self) -> Settings:
        if any(origin == "*" for origin in self.allowed_origins):
            raise ValueError("Wildcard CORS origin '*' is not permitted; use exact origins")
        if self.environment == "production" and not self.allow_ephemeral_demo:
            if self.session_secret.get_secret_value() == DEFAULT_DEV_SESSION_SECRET:
                raise ValueError(
                    "SESSION_SECRET must be changed from the development default in production"
                )
        return self

    @property
    def resolved_data_dir(self) -> Path:
        raw = Path(self.data_dir)
        return raw if raw.is_absolute() else (PROJECT_ROOT / raw).resolve()

    @property
    def resolved_sqlite_path(self) -> Path:
        if self.sqlite_path:
            raw = Path(self.sqlite_path)
            return raw if raw.is_absolute() else (PROJECT_ROOT / raw).resolve()
        return (self.resolved_data_dir / "agriveda.db").resolve()

    @property
    def resolved_chroma_path(self) -> Path:
        if self.chroma_path:
            raw = Path(self.chroma_path)
            return raw if raw.is_absolute() else (PROJECT_ROOT / raw).resolve()
        return (self.resolved_data_dir / "chroma").resolve()

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    def validate_and_prepare_storage(self) -> None:
        """Ensure persistent storage rules are respected before opening DBs.

        In production without ``allow_ephemeral_demo``, refuse relative paths,
        OS temp directories, or unmounted target roots rather than silently
        falling back to ephemeral disk.
        """
        data_raw = Path(self.data_dir)
        sqlite_path = self.resolved_sqlite_path
        chroma_path = self.resolved_chroma_path

        if sqlite_path == chroma_path or sqlite_path.parent == chroma_path:
            raise RuntimeError("SQLITE_PATH and CHROMA_PATH must remain separated")

        if self.environment == "production" and not self.allow_ephemeral_demo:
            if not data_raw.is_absolute():
                raise RuntimeError(
                    "Production mode requires an absolute persistent DATA_DIR "
                    f"(e.g. {RENDER_PERSISTENT_DATA_DIR}); refusing local path '{self.data_dir}'"
                )
            for label, target in (
                ("DATA_DIR", self.resolved_data_dir),
                ("SQLITE_PATH", sqlite_path),
                ("CHROMA_PATH", chroma_path),
            ):
                if _is_temp_path(target):
                    raise RuntimeError(
                        f"Production mode refuses ephemeral temp path for {label}: {target}"
                    )
            if not self.resolved_data_dir.exists():
                raise RuntimeError(
                    f"Persistent storage root does not exist in production: {self.resolved_data_dir}. "
                    "Attach persistent disk or set ALLOW_EPHEMERAL_DEMO=true for demo mode."
                )

        # Create directories cleanly; never overwrite existing DB or Chroma files.
        sqlite_path.parent.mkdir(parents=True, exist_ok=True)
        chroma_path.mkdir(parents=True, exist_ok=True)

        if not os.access(sqlite_path.parent, os.W_OK):
            raise RuntimeError(f"SQLite directory is not writable: {sqlite_path.parent}")
        if not os.access(chroma_path, os.W_OK):
            raise RuntimeError(f"ChromaDB directory is not writable: {chroma_path}")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings singleton."""
    return Settings()
