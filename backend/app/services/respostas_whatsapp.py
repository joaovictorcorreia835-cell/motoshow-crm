"""Respostas de clientes recebidas pelo webhook do WhatsApp (Meta).

O webhook POST /webhooks/whatsapp entrega, além dos status das
mensagens enviadas, os eventos `messages` (o que o cliente mandou de
volta). Este serviço transforma cada evento numa linha de
RespostaWhatsApp, exibida no painel "Respostas dos clientes" da página
Campanhas (GET /whatsapp/respostas).

Regras (não mudar sem atualizar os testes):
- Idempotência: o identificador é o wamid da resposta
  (`provider_message_id`, UNIQUE). A Meta reenvia eventos; wamid já
  gravado devolve a linha existente, sem duplicar e sem repetir efeitos
  (ex.: opt-out).
- Vínculo com o cliente: pelo telefone de origem normalizado
  (`normalizar_telefone_br`), comparando primeiro com o `telefone2`
  dos clientes e só depois com o `telefone` principal — mesma
  prioridade de `escolher_telefone` (no chamamento, o número real do
  cliente é o segundo contato). Sem correspondência, a resposta é
  salva com cliente_id=None (não é descartada).
- Vínculo com a mensagem respondida: `context.id` do evento é o wamid
  da mensagem original -> MensagemWhatsApp.provider_message_id. Sem
  context (ou wamid desconhecido), vincula à ÚLTIMA mensagem
  efetivamente enviada (ENVIADA/ENTREGUE/LIDA) daquele cliente — ou,
  sem cliente resolvido, daquele telefone de destino.
- Texto por tipo de evento: text -> text.body; button -> button.text
  (fallback button.payload); interactive -> button_reply.title ou
  list_reply.title. Tipos sem texto (image, audio, sticker, location,
  reaction etc.) salvam texto="" e tipo="outro". O campo `tipo` guarda
  text | button | interactive | outro.
- Opt-out: texto que, sem nenhum espaço e em maiúsculas, é exatamente
  "SAIR" marca a resposta com opt_out=True e, havendo cliente
  vinculado, desliga o opt-in dele (whatsapp_opt_in=False e
  whatsapp_opt_out_em preenchidos, com LogAuditoria WHATSAPP_OPTOUT —
  mesma convenção do endpoint manual de opt-out). "Quero sair" NÃO é
  opt-out: só a palavra exata.
- Telefone gravado: o número de origem normalizado (DDI 55 + DDD +
  número); se a normalização falhar, os dígitos como vieram da Meta.

Nenhuma função faz commit (quem chama decide — o webhook comita no
fim do lote); `salvar_resposta` usa SAVEPOINT por resposta para um
evento ruim/duplicado não derrubar os demais do mesmo webhook.
"""
from __future__ import annotations

import logging
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.base import Cliente, LogAuditoria, MensagemWhatsApp, RespostaWhatsApp
from app.services.whatsapp import normalizar_telefone_br

logger = logging.getLogger(__name__)

STATUS_ENVIADAS = ("ENVIADA", "ENTREGUE", "LIDA")
_TIPOS_COM_TEXTO = ("text", "button", "interactive")


# ------------------------------------------------------------------ texto
def extrair_texto(recebida: dict) -> tuple[str, str]:
    """(tipo, texto) de um item de `messages` do webhook da Meta."""
    bruto = str(recebida.get("type") or "").lower()
    tipo = bruto if bruto in _TIPOS_COM_TEXTO else "outro"
    texto = ""
    if bruto == "text":
        texto = str((recebida.get("text") or {}).get("body") or "")
    elif bruto == "button":
        botao = recebida.get("button") or {}
        texto = str(botao.get("text") or botao.get("payload") or "")
    elif bruto == "interactive":
        interativo = recebida.get("interactive") or {}
        resposta = interativo.get("button_reply") or interativo.get("list_reply") or {}
        texto = str(resposta.get("title") or "")
    return tipo, texto


def _eh_opt_out(texto: str) -> bool:
    """Só a palavra exata "SAIR" (sem espaços, caixa alta) é opt-out."""
    return "".join((texto or "").split()).upper() == "SAIR"


def _converter_timestamp(valor) -> datetime | None:
    """Timestamp da Meta (epoch em segundos, texto) -> datetime UTC."""
    try:
        return datetime.utcfromtimestamp(int(valor))
    except (TypeError, ValueError, OverflowError, OSError):
        return None


# ---------------------------------------------------------------- vínculo
def resolver_cliente(db: Session, telefone_normalizado: str | None) -> Cliente | None:
    """Cliente dono do telefone: telefone2 de todos primeiro (regra do
    chamamento), depois o telefone principal."""
    if not telefone_normalizado:
        return None
    clientes = db.scalars(
        select(Cliente).where(
            Cliente.telefone.is_not(None) | Cliente.telefone2.is_not(None))
    ).all()
    for cliente in clientes:
        if normalizar_telefone_br(getattr(cliente, "telefone2", None)) == telefone_normalizado:
            return cliente
    for cliente in clientes:
        if normalizar_telefone_br(cliente.telefone) == telefone_normalizado:
            return cliente
    return None


def _mensagem_vinculada(db: Session, recebida: dict, cliente: Cliente | None,
                        telefone_normalizado: str | None) -> MensagemWhatsApp | None:
    contexto = recebida.get("context") or {}
    wamid_original = contexto.get("id")
    if wamid_original:
        mensagem = db.scalar(select(MensagemWhatsApp).where(
            MensagemWhatsApp.provider_message_id == str(wamid_original)))
        if mensagem is not None:
            return mensagem
    consulta = select(MensagemWhatsApp).where(
        MensagemWhatsApp.status.in_(STATUS_ENVIADAS))
    if cliente is not None:
        consulta = consulta.where(MensagemWhatsApp.cliente_id == cliente.id)
    elif telefone_normalizado:
        consulta = consulta.where(
            MensagemWhatsApp.telefone_destino == telefone_normalizado)
    else:
        return None
    return db.scalar(consulta.order_by(
        MensagemWhatsApp.enviada_em.desc(), MensagemWhatsApp.id.desc()))


# ------------------------------------------------------------------ salvar
def salvar_resposta(db: Session, recebida: dict) -> RespostaWhatsApp | None:
    """Grava uma resposta do webhook (idempotente por wamid).

    Devolve a RespostaWhatsApp (nova ou já existente) ou None quando o
    evento não tem `id` (sem wamid não há como deduplicar). Não comita.
    """
    wamid = recebida.get("id")
    if not wamid:
        logger.info("Webhook WhatsApp: mensagem recebida sem id, ignorada")
        return None
    wamid = str(wamid)
    existente = db.scalar(select(RespostaWhatsApp).where(
        RespostaWhatsApp.provider_message_id == wamid))
    if existente is not None:
        return existente

    telefone_bruto = str(recebida.get("from") or "")
    telefone_normalizado = normalizar_telefone_br(telefone_bruto)
    telefone = telefone_normalizado or "".join(
        c for c in telefone_bruto if c.isdigit()) or telefone_bruto
    recebida_em = _converter_timestamp(recebida.get("timestamp"))
    tipo, texto = extrair_texto(recebida)
    cliente = resolver_cliente(db, telefone_normalizado)
    mensagem = _mensagem_vinculada(db, recebida, cliente, telefone_normalizado)
    opt_out = _eh_opt_out(texto)

    resposta = RespostaWhatsApp(
        cliente_id=cliente.id if cliente else None,
        mensagem_whatsapp_id=mensagem.id if mensagem else None,
        telefone=telefone,
        texto=texto,
        tipo=tipo,
        provider_message_id=wamid,
        recebida_em=recebida_em,
        opt_out=opt_out,
    )
    db.add(resposta)
    try:
        with db.begin_nested():
            if opt_out and cliente is not None:
                cliente.whatsapp_opt_in = False
                cliente.whatsapp_opt_out_em = recebida_em or datetime.utcnow()
                db.add(LogAuditoria(
                    acao="WHATSAPP_OPTOUT", entidade="cliente",
                    entidade_id=str(cliente.id),
                    detalhe="Opt-out via resposta SAIR no WhatsApp"))
            db.flush()
    except IntegrityError:
        # Corrida de reenvio: outra gravação do mesmo wamid venceu.
        logger.info("Webhook WhatsApp: resposta duplicada ignorada wamid=%s", wamid)
        return db.scalar(select(RespostaWhatsApp).where(
            RespostaWhatsApp.provider_message_id == wamid))
    if opt_out and cliente is not None:
        logger.info("Webhook WhatsApp: opt-out via SAIR cliente=%s", cliente.id)
    return resposta


# ------------------------------------------------------------------ listar
def _resposta_dict(resposta: RespostaWhatsApp, cliente_nome: str | None) -> dict:
    return {
        "id": resposta.id,
        "cliente_id": resposta.cliente_id,
        "cliente_nome": cliente_nome,
        "telefone": resposta.telefone,
        "texto": resposta.texto,
        "tipo": resposta.tipo,
        "recebida_em": resposta.recebida_em.isoformat() if resposta.recebida_em else None,
        "mensagem_whatsapp_id": resposta.mensagem_whatsapp_id,
        "opt_out": bool(resposta.opt_out),
    }


def listar_respostas(db: Session, limite: int = 100) -> list[dict]:
    """Respostas da mais nova para a mais antiga (por recebida_em, com
    criado_em de desempate/fallback), no formato da rota
    GET /whatsapp/respostas."""
    limite = max(1, min(int(limite or 100), 500))
    respostas = db.scalars(
        select(RespostaWhatsApp)
        .order_by(func.coalesce(RespostaWhatsApp.recebida_em,
                                RespostaWhatsApp.criado_em).desc(),
                  RespostaWhatsApp.id.desc())
        .limit(limite)
    ).all()
    nomes: dict[int, str] = {}
    ids = {r.cliente_id for r in respostas if r.cliente_id}
    if ids:
        nomes = {c.id: c.nome for c in db.scalars(
            select(Cliente).where(Cliente.id.in_(ids))).all()}
    return [_resposta_dict(r, nomes.get(r.cliente_id) if r.cliente_id else None)
            for r in respostas]
