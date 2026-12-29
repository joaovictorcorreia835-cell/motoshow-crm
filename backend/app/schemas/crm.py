from uuid import UUID
from datetime import date, datetime
from pydantic import BaseModel, Field

class UsuarioCriar(BaseModel):
    email: str = Field(min_length=5, max_length=180)
    senha: str = Field(min_length=10, max_length=128)
    perfil: str = 'CONSULTOR'
    unidade_id: int | None = None

class Login(BaseModel):
    email: str
    senha: str


class UnidadeCriar(BaseModel):
    nome: str = Field(min_length=2, max_length=120)


class ClienteCriar(BaseModel):
    nome: str = Field(min_length=2, max_length=180)
    codigo_origem: str | None = Field(default=None, max_length=80)
    telefone: str | None = Field(default=None, max_length=20)
    telefone2: str | None = Field(default=None, max_length=20)
    email: str | None = Field(default=None, max_length=180)
    cpf_cnpj: str | None = Field(default=None, max_length=20)
    cidade: str | None = Field(default=None, max_length=120)
    unidade_id: int | None = None


class CampanhaCriar(BaseModel):
    nome: str = Field(min_length=3, max_length=140)
    objetivo: str = Field(min_length=3, max_length=80)
    unidade_id: int | None = None

class MotocicletaCriar(BaseModel):
    cliente_id: int
    chassi: str | None = Field(default=None, max_length=40)
    modelo: str | None = Field(default=None, max_length=120)
    placa: str | None = Field(default=None, max_length=12)
    ano: str | None = Field(default=None, max_length=10)
    data_compra: date | None = None
    km: int | None = Field(default=None, ge=0)

class PassagemCriar(BaseModel):
    cliente_id: int
    motocicleta_id: int | None = None
    faturamento: float | None = Field(default=None, ge=0)
    data_passagem: datetime | None = None
    km: int | None = Field(default=None, ge=0)
    tipo_servico: str | None = Field(default=None, max_length=80)
    numero_os: str | None = Field(default=None, max_length=30)
    observacao: str | None = None

class AgendamentoCriar(BaseModel):
    cliente_id: int
    data_hora: str
    tipo_servico: str = Field(min_length=3, max_length=80)


class ImportacaoCliente(BaseModel):
    nome: str = Field(min_length=2, max_length=180)
    codigo_origem: str | None = Field(default=None, max_length=80)
    telefone: str | None = Field(default=None, max_length=20)
    telefone2: str | None = Field(default=None, max_length=20)
    email: str | None = Field(default=None, max_length=180)
    cpf_cnpj: str | None = Field(default=None, max_length=20)
    cidade: str | None = Field(default=None, max_length=120)
    unidade_id: int | None = None

class ImportacaoMotocicleta(BaseModel):
    cliente_cpf_cnpj: str | None = None
    cliente_codigo_origem: str | None = None
    chassi: str | None = Field(default=None, max_length=40)
    modelo: str | None = Field(default=None, max_length=120)
    placa: str | None = Field(default=None, max_length=12)
    ano: str | None = Field(default=None, max_length=10)
    data_compra: date | None = None
    km: int | None = Field(default=None, ge=0)

class ImportacaoPassagem(BaseModel):
    cliente_cpf_cnpj: str | None = None
    cliente_codigo_origem: str | None = None
    chassi: str | None = Field(default=None, max_length=40)
    data_passagem: datetime | None = None
    km: int | None = Field(default=None, ge=0)
    tipo_servico: str | None = Field(default=None, max_length=80)
    numero_os: str | None = Field(default=None, max_length=30)
    observacao: str | None = None
    origem: str = 'SANCES'
    status: str = 'REALIZADA'
    faturamento: float | None = Field(default=None, ge=0)

class ImportacaoLote(BaseModel):
    clientes: list[ImportacaoCliente] = []
    motocicletas: list[ImportacaoMotocicleta] = []
    passagens: list[ImportacaoPassagem] = []


# --- WhatsApp (lembrete de revisão) ---
# Nenhum schema carrega token/segredo; status expõe apenas booleanos.

class WhatsAppPreviewRequest(BaseModel):
    dias_min: int = Field(default=150, ge=0, le=3650)
    dias_max: int = Field(default=400, ge=1, le=3650)
    limite: int = Field(default=100, ge=1, le=500)
    cliente_ids: list[int] | None = None
    # False (padrão): só gera previews, sem gravar nada.
    # True: grava os previews como RASCUNHO na fila.
    gravar_rascunho: bool = False
    campanha_id: int | None = None


class WhatsAppLembretesCriar(BaseModel):
    # Sem cliente_ids: usa todos os elegíveis na janela de dias.
    # Com cliente_ids: restringe aos informados (opt-in continua exigido).
    cliente_ids: list[int] | None = None
    dias_min: int = Field(default=150, ge=0, le=3650)
    dias_max: int = Field(default=400, ge=1, le=3650)
    limite: int = Field(default=100, ge=1, le=500)
    status: str = Field(default="AGENDADA", pattern="^(RASCUNHO|AGENDADA)$")
    agendada_para: datetime | None = None
    campanha_id: int | None = None


class WhatsAppProcessarRequest(BaseModel):
    limite: int = Field(default=100, ge=1, le=500)


class WhatsAppOptInRequest(BaseModel):
    # Opcional: atualiza o telefone ao registrar o consentimento.
    telefone: str | None = Field(default=None, max_length=20)
    telefone2: str | None = Field(default=None, max_length=20)


class WhatsAppOptOutRequest(BaseModel):
    motivo: str | None = Field(default=None, max_length=200)

class WhatsAppContatoSelecionado(BaseModel):
    cliente_id: int = Field(gt=0)
    motocicleta_id: int | None = Field(default=None, gt=0)


class WhatsAppDisparoSelecionados(BaseModel):
    idempotencia: UUID
    contatos: list[WhatsAppContatoSelecionado] = Field(min_length=1, max_length=100)
    dias_min: int = Field(default=150, ge=0, le=3650)
    dias_max: int = Field(default=400, ge=1, le=3650)
    # False (padrão): comportamento normal, opt-in obrigatório.
    # True: lote explícito e auditável que ignora SOMENTE a exigência de
    # opt-in (decisão do dono da loja para a base própria). Telefone válido,
    # janela de dias, duplicidade e — principalmente — opt-out continuam
    # bloqueando. NÃO marca opt-in em ninguém; as mensagens do lote levam o
    # marcador "sem_opt_in" nas variáveis e o lote gera LogAuditoria
    # WHATSAPP_DISPARO_SEM_OPT_IN.
    ignorar_opt_in: bool = False
