"""Settings for UniDesk, read from environment variables and the local .env file."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Every value can be overridden in .env, e.g. QDRANT_URL=http://localhost:6333."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://unidesk:unidesk@localhost:5433/unidesk"
    qdrant_url: str = "http://localhost:6333"

    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.8-flash"
    gemini_extraction_model: str = "gemini-3.5-flash-lite"

    embedding_model: str = "BAAI/bge-small-en-v1.5"
    models_dir: Path = Path("data/models")  # downloaded embedding models
    data_dir: Path = Path("data/cbit")


settings = Settings()
