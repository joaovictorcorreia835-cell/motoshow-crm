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

class PassagemCriar(BaseModel):
    cliente_id: int
    motocicleta_id: int | None = None
    faturamento: float | None = Field(default=None, ge=0)

class AgendamentoCriar(BaseModel):
    cliente_id: int
    data_hora: str
    tipo_servico: str = Field(min_length=3, max_length=80)
