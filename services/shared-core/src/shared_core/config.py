# omniscribe-studio/services/shared-core/src/shared_core/config.py
import os
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# Prevent slow startup timeouts trying to download remote LiteLLM pricing maps
os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # App Version
    APP_VERSION: str = "0.3.0"

    # Project Paths
    DATA_DIR: Path = Path("./data")
    SQLITE_FALLBACK_PATH: Path = Path("./data/trait_engine/traits.db")
    TRAIT_JSONL_LOG_PATH: Path = Path("./data/trait_engine/trait_evolution_log.jsonl")

    # PostgreSQL (Optional Docker enterprise mode)
    POSTGRES_USER: str = "daoforge"
    POSTGRES_PASSWORD: str = "daoforge_secret_2026"
    POSTGRES_HOST: str = "localhost"
    POSTGRES_PORT: int = 5432
    POSTGRES_DB: str = "omniscribe_db"

    # Neo4j (Optional Docker enterprise mode)
    NEO4J_URI: str = "bolt://localhost:7687"
    NEO4J_USER: str = "neo4j"
    NEO4J_PASSWORD: str = "daoforge_graph_2026"

    # Qdrant Vector DB (Optional Docker enterprise mode)
    QDRANT_HOST: str = "localhost"
    QDRANT_PORT: int = 6333
    VECTOR_COLLECTION_NAME: str = "omniscribe_lore_chunks"
    EMBEDDING_DIM: int = 1024
    EMBEDDING_MODEL: str = "bge-m3"

    # Redis Bus (Optional Docker enterprise mode)
    REDIS_URL: str = "redis://localhost:6379/0"

    # Optional Web Extraction Services (User-supplied endpoints; no anti-bot bypass)
    FLARESOLVERR_URL: str = "http://localhost:8191/v1"
    FIRECRAWL_API_URL: str = ""
    FIRECRAWL_API_KEY: str = ""
    MAX_CRAWL_TRIALS: int = 3
    CRAWL_TIMEOUT_SECONDS: float = 25.0

    # Optional HuggingFace token (loaded from .env / environment only, never hardcoded)
    HF_TOKEN: str = ""

    # Targeted Local / LAN LLM Engine (Ollama OpenAI-compatible endpoint)
    # Defaults intentionally use targeted novel-writing & translation models, not general chat LLMs.
    LLM_BASE_URL: str = "http://localhost:11434/v1"
    LLM_API_KEY: str = "ollama"
    LLM_TIMEOUT_SECONDS: float = 180.0
    DEFAULT_PROSE_MODEL: str = "openai/HammerAI/wayfarer:12b-q4_K_M"
    UNCENSORED_MODEL: str = "openai/HammerAI/rocinante-v1.1:12b-q4_K_M"
    TRANSLATION_MODEL: str = "openai/translategemma:4b"
    TRANSLATION_UNCENSORED_MODEL: str = "openai/huihui_ai/hy-mt1.5-abliterated"
    FAST_TAGGER_MODEL: str = "openai/HammerAI/wayfarer:12b-q4_K_M"

    @property
    def ollama_native_url(self) -> str:
        base = self.LLM_BASE_URL.rstrip("/")
        return base[:-3] if base.endswith("/v1") else base

    @staticmethod
    def raw_model_name(model_id: str) -> str:
        return model_id[7:] if model_id.startswith("openai/") else model_id

    @property
    def postgres_dsn(self) -> str:
        return (
            f"postgresql+asyncpg://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
            f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )

    @property
    def sqlite_dsn(self) -> str:
        self.SQLITE_FALLBACK_PATH.parent.mkdir(parents=True, exist_ok=True)
        return f"sqlite+aiosqlite:///{self.SQLITE_FALLBACK_PATH}"


settings = Settings()
