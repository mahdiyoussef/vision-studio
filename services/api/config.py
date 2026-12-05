import os
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    API_PORT: int = 8000
    API_HOST: str = "127.0.0.1"
    DATABASE_URL: str = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///./vision_studio.db")
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173,app://."
    PROJECT_NAME: str = "Vision Studio API"
    VERSION: str = "1.0.0"
    STAC_CATALOG_URL: str = "https://earth-search.aws.element84.com/v1"
    STAC_ASSET_HOSTS: str = "sentinel-cogs.s3.us-west-2.amazonaws.com,sentinel-cogs.s3.amazonaws.com"

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]


settings = Settings()
