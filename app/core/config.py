from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

_DEFAULT_PIXEL_MODEL_DIR = str(Path(__file__).resolve().parent.parent / "models" / "mini_pixel_art")


class Settings(BaseSettings):
    """Application runtime configuration loaded from environment variables."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    MODEL_NAME: str = Field(default="gemini-2.5-flash")
    DISCORD_TOKEN: str = Field(default="")
    GEMINI_API_KEY: str = Field(default="")
    CHANNEL_ID: int | None = Field(default=None)
    DISCORD_WEBHOOK_URL: str | None = Field(default=None)
    PIXEL_MODEL_DIR: str = Field(default=_DEFAULT_PIXEL_MODEL_DIR)
    PIXEL_MODEL_VARIANT: str = Field(default="m-p1")
    PIXEL_MAX_QUEUE: int = Field(default=3, ge=1)
    PIXEL_IDLE_UNLOAD_SECONDS: float = Field(default=120.0, ge=0.0)
    PIXEL_INFERENCE_TIMEOUT_SECONDS: float = Field(default=25.0, gt=0.0)


# Create a singleton instance for backward compatibility
Config = Settings()
