from datetime import date, datetime
from sqlalchemy import Boolean, Date, DateTime, ForeignKey, String, Text, Float, Integer
from sqlalchemy.orm import Mapped, mapped_column
from app.core.database import Base


class Timestamped(Base):
    __abstract__ = True
    criado_em: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class Unidade(Timestamped):
    __tablename__ = "unidades"
    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    ativa: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

class Usuario(Timestamped):
    __tablename__ = "usuarios"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(180), unique=True, index=True)
    senha_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    perfil: Mapped[str] = mapped_column(String(40), default="CONSULTOR", nullable=False)
    unidade_id: Mapped[int | None] = mapped_column(ForeignKey("unidades.id"))
    ativo: Mapped[bool] = mapped_column(Boolean, default=True)


class Cliente(Timestamped):
    __tablename__ = "clientes"
    id: Mapped[int] = mapped_column(primary_key=True)
    codigo_origem: Mapped[str | None] = mapped_column(String(80), index=True)
    nome: Mapped[str] = mapped_column(String(180), nullable=False, index=True)
    telefone: Mapped[str | None] = mapped_column(String(20), index=True)
    # Segundo contato (telefone alternativo) para chamamento futuro.
    telefone2: Mapped[str | None] = mapped_column(String(20), index=True)
    email: Mapped[str | None] = mapped_column(String(180), index=True)
    cpf_cnpj: Mapped[str | None] = mapped_column(String(20), index=True)
    cidade: Mapped[str | None] = mapped_column(String(120))
    unidade_id: Mapped[int | None] = mapped_column(ForeignKey("unidades.id"))
    # WhatsApp: opt-in explícito, padrão desligado. Sem opt-in (ou com
    # opt-out registrado) o cliente nunca entra na fila de lembretes.
    whatsapp_opt_in: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    whatsapp_opt_out_em: Mapped[datetime | None] = mapped_column(DateTime)


class Motocicleta(Timestamped):
    __tablename__ = "motocicletas"
    id: Mapped[int] = mapped_column(primary_key=True)
    cliente_id: Mapped[int] = mapped_column(ForeignKey("clientes.id"), index=True)
    chassi: Mapped[str | None] = mapped_column(String(40), unique=True, index=True)
    modelo: Mapped[str | None] = mapped_column(String(120))
    placa: Mapped[str | None] = mapped_column(String(12), index=True)
    ano: Mapped[str | None] = mapped_column(String(10))
    data_compra: Mapped[date | None] = mapped_column(Date)
    km: Mapped[int | None] = mapped_column(Integer)

class Passagem(Timestamped):
    __tablename__ = "passagens"
    id: Mapped[int] = mapped_column(primary_key=True)
    cliente_id: Mapped[int] = mapped_column(ForeignKey("clientes.id"), index=True)
    motocicleta_id: Mapped[int | None] = mapped_column(ForeignKey("motocicletas.id"))
    origem: Mapped[str] = mapped_column(String(30), default="MANUAL")
    status: Mapped[str] = mapped_column(String(30), default="REALIZADA")
    faturamento: Mapped[float | None] = mapped_column(Float)
    data_passagem: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    km: Mapped[int | None] = mapped_column(Integer)
    tipo_servico: Mapped[str | None] = mapped_column(String(80))
    numero_os: Mapped[str | None] = mapped_column(String(30), unique=True, index=True)
    observacao: Mapped[str | None] = mapped_column(Text)


class Campanha(Timestamped):
    __tablename__ = "campanhas"
    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(140), nullable=False)
    objetivo: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="RASCUNHO", nullable=False, index=True)
    unidade_id: Mapped[int | None] = mapped_column(ForeignKey("unidades.id"))

class CampanhaContato(Timestamped):
    __tablename__ = "campanha_clientes"
    id: Mapped[int] = mapped_column(primary_key=True)
    campanha_id: Mapped[int] = mapped_column(ForeignKey("campanhas.id"), index=True)
    cliente_id: Mapped[int] = mapped_column(ForeignKey("clientes.id"), index=True)
    status: Mapped[str] = mapped_column(String(30), default="PENDENTE")

class Agendamento(Timestamped):
    __tablename__ = "agendamentos"
    id: Mapped[int] = mapped_column(primary_key=True)
    cliente_id: Mapped[int] = mapped_column(ForeignKey("clientes.id"), index=True)
    status: Mapped[str] = mapped_column(String(30), default="PENDENTE")
    data_hora: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    tipo_servico: Mapped[str] = mapped_column(String(80), nullable=False)

class Oportunidade(Timestamped):
    __tablename__ = "oportunidades"
    id: Mapped[int] = mapped_column(primary_key=True)
    cliente_id: Mapped[int] = mapped_column(ForeignKey("clientes.id"), index=True)
    etapa: Mapped[str] = mapped_column(String(40), default="IDENTIFICADO")
    valor_previsto: Mapped[float | None] = mapped_column(Float)

class Conversa(Timestamped):
    __tablename__ = "conversas"
    id: Mapped[int] = mapped_column(primary_key=True)
    cliente_id: Mapped[int] = mapped_column(ForeignKey("clientes.id"), index=True)
    status: Mapped[str] = mapped_column(String(30), default="ABERTA")
    responsavel_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))


class LogAuditoria(Timestamped):
    __tablename__ = "logs_auditoria"
    id: Mapped[int] = mapped_column(primary_key=True)
    acao: Mapped[str] = mapped_column(String(100), nullable=False)
    entidade: Mapped[str] = mapped_column(String(100), nullable=False)
    entidade_id: Mapped[str] = mapped_column(String(80), nullable=False)
    detalhe: Mapped[str | None] = mapped_column(Text)


class MensagemWhatsApp(Timestamped):
    """Fila/histórico de mensagens WhatsApp (lembrete de revisão etc.).

    status: RASCUNHO | AGENDADA | SIMULADA | ENVIADA | FALHA | ENTREGUE | LIDA
    SIMULADA = processada com envio real desligado/sem credenciais (nada saiu).
    `variaveis` guarda JSON (texto) com os parâmetros do template, na ordem
    nome/modelo/ultima_revisao/km/proxima_revisao.
    """
    __tablename__ = "mensagens_whatsapp"
    id: Mapped[int] = mapped_column(primary_key=True)
    cliente_id: Mapped[int] = mapped_column(ForeignKey("clientes.id"), index=True, nullable=False)
    campanha_id: Mapped[int | None] = mapped_column(ForeignKey("campanhas.id"), index=True)
    motocicleta_id: Mapped[int | None] = mapped_column(ForeignKey("motocicletas.id"), index=True)
    template: Mapped[str] = mapped_column(String(120), nullable=False)
    telefone_destino: Mapped[str] = mapped_column(String(20), nullable=False)
    variaveis: Mapped[str | None] = mapped_column(Text)
    mensagem_preview: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="RASCUNHO", nullable=False, index=True)
    agendada_para: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    enviada_em: Mapped[datetime | None] = mapped_column(DateTime)
    provider_message_id: Mapped[str | None] = mapped_column(String(120), index=True)
    erro: Mapped[str | None] = mapped_column(Text)

class LoteDisparoWhatsApp(Timestamped):
    __tablename__ = "lotes_disparo_whatsapp"
    idempotencia: Mapped[str] = mapped_column(String(36), primary_key=True)
    selecao: Mapped[str] = mapped_column(Text, nullable=False)
    resultado: Mapped[str] = mapped_column(Text, nullable=False)

class RespostaWhatsApp(Timestamped):
    """Resposta de cliente recebida pelo webhook do WhatsApp (Meta).

    Gravada a partir dos eventos `messages` do webhook POST
    /webhooks/whatsapp (ver app/services/respostas_whatsapp.py).
    `provider_message_id` é o wamid da resposta, UNIQUE: a Meta reenvia
    eventos e a gravação é idempotente (wamid repetido não duplica).
    `tipo`: text | button | interactive | outro (texto vazio nos tipos
    sem texto, ex.: imagem/áudio). `opt_out` marca a resposta "SAIR":
    ao salvá-la, o cliente vinculado teve whatsapp_opt_in=False e
    whatsapp_opt_out_em preenchidos (mesma convenção do endpoint manual
    POST /clientes/{id}/whatsapp-optout), com LogAuditoria WHATSAPP_OPTOUT.
    """
    __tablename__ = "respostas_whatsapp"
    id: Mapped[int] = mapped_column(primary_key=True)
    cliente_id: Mapped[int | None] = mapped_column(ForeignKey("clientes.id"), index=True)
    mensagem_whatsapp_id: Mapped[int | None] = mapped_column(ForeignKey("mensagens_whatsapp.id"), index=True)
    telefone: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    texto: Mapped[str] = mapped_column(Text, default="", nullable=False)
    tipo: Mapped[str] = mapped_column(String(30), default="outro", nullable=False)
    provider_message_id: Mapped[str] = mapped_column(String(120), unique=True, index=True, nullable=False)
    recebida_em: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    opt_out: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
