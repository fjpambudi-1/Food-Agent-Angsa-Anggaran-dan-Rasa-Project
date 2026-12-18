"""Konfigurasi aplikasi Food Agent Angsa dari environment variables."""

from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = "postgresql://postgres:postgres@localhost:5432/food_agent_angsa"

    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_embedding_model: str = "gemini-embedding-001"
    gemini_embedding_dim: int = 768

    midtrans_server_key: str = ""
    midtrans_client_key: str = ""
    midtrans_is_production: bool = False

    telegram_bot_token: str = ""
    telegram_chat_id: str = ""

    n8n_webhook_url: str = ""

    @property
    def midtrans_snap_url(self) -> str:
        if self.midtrans_is_production:
            return "https://app.midtrans.com/snap/v1/transactions"
        return "https://app.sandbox.midtrans.com/snap/v1/transactions"

    @property
    def midtrans_api_base_url(self) -> str:
        if self.midtrans_is_production:
            return "https://api.midtrans.com/v2"
        return "https://api.sandbox.midtrans.com/v2"

    @property
    def midtrans_snap_js_url(self) -> str:
        if self.midtrans_is_production:
            return "https://app.midtrans.com/snap/snap.js"
        return "https://app.sandbox.midtrans.com/snap/snap.js"


@lru_cache
def get_settings() -> Settings:
    return Settings()
