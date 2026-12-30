from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuração por variáveis de ambiente (nomes em maiúsculas).

    WhatsApp nasce DESLIGADO e sem credenciais: nenhum envio real acontece
    até WHATSAPP_ENABLED=true, WHATSAPP_ACCESS_TOKEN e
    WHATSAPP_PHONE_NUMBER_ID estarem definidos, CRM_DISPAROS_ATIVOS=true
    e WHATSAPP_MODO_SIMULACAO=false; fora isso, o serviço só simula.
    Tokens nunca devem ser expostos em endpoints/logs.
    """

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", populate_by_name=True)
    app_env: str = "development"
    database_url: str = "sqlite:///./motoshow_crm.db"
    secret_key: str = "development-only"
    crm_disparos_ativos: bool = False
    # Uma das flags do envio real: precisa estar false (junto das demais
    # condições) para a Meta ser chamada; true força a simulação.
    whatsapp_modo_simulacao: bool = True
    ia_respostas_automaticas: bool = False

    # --- WhatsApp Cloud API (Meta) ---
    whatsapp_enabled: bool = False
    whatsapp_access_token: str | None = None
    whatsapp_phone_number_id: str | None = None
    whatsapp_business_account_id: str | None = None
    whatsapp_template_lembrete: str = "chamamentoposvenda"
    whatsapp_template_language: str = "pt_BR"
    whatsapp_verify_token: str | None = None
    # Opcional, recomendado: valida X-Hub-Signature-256 do webhook.
    whatsapp_app_secret: str | None = None
    whatsapp_api_version: str = "v21.0"
    # Janela padrão de elegibilidade do lembrete de revisão (dias desde a
    # última passagem): >= dias_min e < dias_max.
    whatsapp_lembrete_dias_min: int = 150
    whatsapp_lembrete_dias_max: int = 400


@lru_cache
def settings() -> Settings:
    return Settings()
