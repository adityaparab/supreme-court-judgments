"""Project settings, overridable via environment variables (prefix SCJ_) or .env."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SCJ_", env_file=".env", extra="ignore")

    corpus_dir: Path = Path("/home/adi/playground/Datasets/supreme_court_judgments")
    data_dir: Path = Path("data")

    # Local OpenAI-compatible endpoint on the GB10 (ollama/vLLM). See ADR-0003 for
    # the fallback rule when local serving is unavailable.
    llm_local_base_url: str = "http://localhost:11434/v1"
    llm_local_model: str = ""

    # Frontier API fallback / generation endpoint.
    llm_api_base_url: str = "https://api.anthropic.com/v1/"
    llm_api_key: str = ""
    llm_api_model: str = "claude-sonnet-5"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "scj.db"


def get_settings() -> Settings:
    return Settings()
