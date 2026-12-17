from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    app_env: str = "development"
    database_url: str = "sqlite:///./motoshow_crm.db"
    secret_key: str = "development-only"
    crm_disparos_ativos: bool = False
    whatsapp_modo_simulacao: bool = True
    ia_respostas_automaticas: bool = False


@lru_cache
def settings() -> Settings:
    return Settings()
