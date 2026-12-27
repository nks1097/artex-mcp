"""Configuration settings for Artex MCP."""

from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class ArtexSettings(BaseSettings):
    """Runtime settings loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    container: str = Field(default="artex", alias="ARTEX_CONTAINER")
    db_container: str = Field(default="artex_db", alias="ARTEX_DB_CONTAINER")
    api_url: str = Field(default="http://127.0.0.1:10000", alias="ARTEX_API_URL")
    api_username: str = Field(default="", alias="ARTEX_API_USERNAME")
    api_password: str = Field(default="", alias="ARTEX_API_PASSWORD")
    auto_unpause: bool = Field(default=False, alias="ARTEX_AUTO_UNPAUSE")
    default_timeout: int = Field(default=3600, alias="ARTEX_DEFAULT_TIMEOUT", ge=1, le=7200)
    max_timeout: int = Field(default=3600, alias="ARTEX_MAX_TIMEOUT", ge=10, le=7200)
    http_timeout: int = Field(default=3600, alias="ARTEX_HTTP_TIMEOUT", ge=1, le=7200)
    db_timeout: int = Field(default=3600, alias="ARTEX_DB_TIMEOUT", ge=1, le=7200)
    preview_lines: int = Field(default=60, alias="ARTEX_PREVIEW_LINES", ge=5, le=500)
    preview_chars: int = Field(default=4000, alias="ARTEX_PREVIEW_CHARS", ge=500, le=50000)
    output_dir: Path = Field(default=Path("outputs"), alias="ARTEX_OUTPUT_DIR")

    def resolved_output_dir(self) -> Path:
        """Return the absolute output directory path, creating it if needed."""
        path = self.output_dir if self.output_dir.is_absolute() else Path.cwd() / self.output_dir
        path.mkdir(parents=True, exist_ok=True)
        return path.resolve()
