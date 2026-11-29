from pydantic_settings import BaseSettings
from typing import Optional
from pydantic import Field

class Settings(BaseSettings):
    database_url:str
    gemini_api_key: str | None = None
    gemini_summary_enabled: bool = False
    gemini_timeout_ms: int = Field(default=3_000, gt=0)
    
    jwt_secret_key: str
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60

    class Config:
        env_file = ".env"

settings = Settings()