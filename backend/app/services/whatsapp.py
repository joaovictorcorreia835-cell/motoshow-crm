"""WhatsApp Cloud API (Meta) — lembrete de revisão, desligado por padrão.

Segurança/disparo real: `enviar()` só chama a Meta se TODAS as condições
forem verdadeiras ao mesmo tempo:
  1. WHATSAPP_ENABLED=true
  2. WHATSAPP_ACCESS_TOKEN e WHATSAPP_PHONE_NUMBER_ID presentes
  3. CRM_DISPAROS_ATIVOS=true
  4. WHATSAPP_MODO_SIMULACAO=false
Sem qualquer uma delas a mensagem é marcada SIMULADA e nada sai da máquina.
Além disso, no momento do envio o cliente precisa continuar com opt-in,
sem opt-out e com telefone BR válido; caso contrário vira FALHA.
Única exceção, explícita e auditável: o lote de disparo selecionado com
`ignorar_opt_in=true` (decisão do dono da loja para a base própria) —
as mensagens desse lote carregam o marcador "sem_opt_in" nas variáveis,
o opt-in do cliente NÃO é alterado, o lote gera LogAuditoria
WHATSAPP_DISPARO_SEM_OPT_IN e o opt-out continua bloqueando sempre.

httpx consta no requirements.txt, mas é importado tardiamente (com fallback
para urllib) para o modo simulado funcionar mesmo sem a dependência.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, settings
from app.models.base import Cliente, MensagemWhatsApp, Motocicleta, Passagem

logger = logging.getLogger(__name__)

STATUS_VALIDOS = {"RASCUNHO", "AGENDADA", "SIMULADA", "ENVIADA", "FALHA", "ENTREGUE", "LIDA"}
# Ordem dos parâmetros do template aprovado na Meta ({{1}}..{{2}}).
ORDEM_VARIAVEIS = ("nome", "modelo")

TEMPLATE_LEMBRETE_TEXTO = (
    "Olá, {nome}. Este é um lembrete da MOTOSHOW Yamaha: a revisão da sua "
    "{modelo} está próxima do prazo previsto no plano de manutenção.\n"
    "Manter as revisões em dia preserva a garantia do motor da sua moto.\n"
    "Você pode agendar a revisão pelo aplicativo BLU CLUB YAMAHA:\n"
    "1️⃣ Abra o aplicativo e cadastre sua moto na aba Minha Garagem\n"
    "2️⃣ Escolha a data e confirme o agendamento\n"
    "Se preferir, fale com nossa equipe pelo WhatsApp:\n"
    "📱 Vitória: (94) 98159-0001\n"
    "📱 Yasmin: (94) 98103-0022\n"
    "🏍️ MOTOSHOW YAMAHA"
)


# ---------------------------------------------------------------- telefone
def normalizar_telefone_br(telefone: str | None) -> str | None:
    """Normaliza para DDI 55 + DDD + número (só dígitos) ou None se inválido.

    Aceita '(94) 99999-0000', '+55 94 99999-0000', '005594999990000' etc.
    Exige DDD válido (11-99), assinante de 8 ou 9 dígitos (9 dígitos
    começando com 9) e rejeita números repetidos (ex.: 999999999).
    """
    digitos = re.sub(r"\D", "", telefone or "")
    if digitos.startswith("00"):
        digitos = digitos[2:]
    if digitos.startswith("55") and len(digitos) in (12, 13):
        nacional = digitos[2:]
    elif len(digitos) in (10, 11):
        nacional = digitos
    else:
        return None
    ddd, assinante = nacional[:2], nacional[2:]
    if not (11 <= int(ddd) <= 99) or ddd[1] == "0":
        return None
    if len(assinante) == 9 and not assinante.startswith("9"):
        return None
    if len(assinante) == 8 and assinante[0] in "01":
        return None
    if len(set(assinante)) == 1:
        return None
    return "55" + nacional


def escolher_telefone(cliente: Cliente) -> tuple[str | None, str | None, str | None]:
    """(destino, origem, alternativo) normalizados.

    Regra do chamamento: o número real do cliente é o SEGUNDO contato.
    Destino = telefone2 válido; se inválido/ausente, usa o telefone
    principal. Alternativo é o outro número válido distinto do destino,
    quando existir.
    """
    principal = normalizar_telefone_br(cliente.telefone)
    segundo = normalizar_telefone_br(getattr(cliente, "telefone2", None))
    if segundo:
        return segundo, "telefone2", (principal if principal != segundo else None)
    if principal:
        return principal, "principal", None
    return None, None, None


# ---------------------------------------------------------------- template
def proxima_revisao(tipo_servico: str | None) -> str:
    """'1REV'->'2REV', '2ª revisão'->'3REV' etc.; sem número, genérico."""
    texto = (tipo_servico or "").upper()
    numero = None
    m = re.search(r"(\d+)\s*(?:ª|º|A)?\s*(?:REV|REVIS)", texto) or re.search(r"(?:REV|REVIS\w*)\s*(\d+)", texto)
    if m:
        numero = int(m.group(1))
    if numero is None or numero < 1:
        return "próxima revisão"
    if numero >= 12:
        return "revisão periódica"
    return f"{numero + 1}REV"


def _rotulo_revisao(tipo_servico: str | None) -> str:
    texto = (tipo_servico or "").strip()
    return texto if texto else "última"


def montar_variaveis(cliente: Cliente, moto: Motocicleta | None, passagem: Passagem | None) -> dict[str, str]:
    km = None
    if passagem is not None and passagem.km:
        km = passagem.km
    elif moto is not None and moto.km:
        km = moto.km
    primeiro_nome = (cliente.nome or "").strip().split(" ")[0] or "cliente"
    return {
        "nome": primeiro_nome,
        "modelo": (moto.modelo if moto and moto.modelo else "motocicleta"),
        "ultima_revisao": _rotulo_revisao(passagem.tipo_servico if passagem else None),
        "km": f"{km:,}".replace(",", ".") if km else "-",
        "proxima_revisao": proxima_revisao(passagem.tipo_servico if passagem else None),
    }


def renderizar_lembrete(variaveis: dict[str, str]) -> str:
    """Preview em texto do template de lembrete de revisão."""
    valores = {chave: str(variaveis.get(chave) or "-") for chave in ORDEM_VARIAVEIS}
    return TEMPLATE_LEMBRETE_TEXTO.format(**valores)


# ------------------------------------------------------------- elegibilidade
def listar_elegiveis(
    db: Session,
    dias_min: int = 150,
    dias_max: int = 400,
    limite: int = 100,
    cliente_ids: list[int] | None = None,
    agora: datetime | None = None,
    apenas_preview: bool = False,
    selecao: set[tuple[int, int | None]] | None = None,
    ignorar_opt_in: bool = False,
) -> list[dict]:
    """Clientes elegíveis ao lembrete, com preview da mensagem.

    Regra: última passagem por cliente/moto há >= dias_min e < dias_max dias
    (padrão 150..400), telefone BR válido (telefone2 primeiro — é o número
    real do cliente no chamamento —; principal só se o telefone2 for
    inválido/ausente), whatsapp_opt_in=True e sem opt-out.
    Ordena do mais atrasado para o menos atrasado.

    apenas_preview=True (só para a tela de preview, nada é enviado nem
    enfileirado a partir daqui sem opt-in): também mostra quem ainda não tem
    opt-in mas tem telefone2 válido, marcado com opt_in=False e
    pode_enviar=False, para o chamamento futuro considerar o 2º contato.
    criar_fila/enviar continuam exigindo opt-in.

    ignorar_opt_in=True (só o disparo selecionado explícito): ignora
    SOMENTE a exigência de opt-in. Telefone válido, janela de dias e
    opt-out (whatsapp_opt_out_em preenchido) continuam obrigatórios —
    quem pediu pra sair nunca entra. Os itens de quem não tem opt-in
    saem marcados com sem_opt_in=True e pode_enviar=True; o opt-in do
    cliente NÃO é alterado em nenhum momento.
    """
    agora = agora or datetime.utcnow()
    limite = max(1, min(int(limite or 100), 500))
    consulta = select(Cliente).where(Cliente.whatsapp_opt_out_em.is_(None))
    if not apenas_preview and not ignorar_opt_in:
        consulta = consulta.where(Cliente.whatsapp_opt_in.is_(True))
    if cliente_ids:
        consulta = consulta.where(Cliente.id.in_(cliente_ids))
    clientes = {c.id: c for c in db.scalars(consulta).all()}
    if not clientes:
        return []

    # Última passagem por (cliente, moto).
    passagens = db.scalars(
        select(Passagem)
        .where(Passagem.cliente_id.in_(clientes.keys()))
        .order_by(Passagem.cliente_id)
    ).all()
    ultimas: dict[tuple[int, int | None], Passagem] = {}
    for p in passagens:
        chave = (p.cliente_id, p.motocicleta_id)
        atual = ultimas.get(chave)
        data_p = p.data_passagem or p.criado_em
        if atual is None or data_p > (atual.data_passagem or atual.criado_em):
            ultimas[chave] = p

    motos = {m.id: m for m in db.scalars(
        select(Motocicleta).where(Motocicleta.cliente_id.in_(clientes.keys()))
    ).all()}

    itens: list[dict] = []
    for (cliente_id, moto_id), passagem in ultimas.items():
        cliente = clientes[cliente_id]
        telefone, telefone_origem, telefone_alternativo = escolher_telefone(cliente)
        if not telefone:
            continue
        if not cliente.whatsapp_opt_in and not ignorar_opt_in:
            # Sem opt-in só aparece no preview e apenas via segundo contato.
            if not apenas_preview or telefone_origem != "telefone2":
                continue
        data_ultima = passagem.data_passagem or passagem.criado_em
        dias = (agora - data_ultima).days
        if not (dias_min <= dias < dias_max):
            continue
        moto = motos.get(moto_id) if moto_id else None
        if selecao is not None:
            # Não adivinhar a moto de uma passagem sem chassi/vínculo.
            if (cliente_id, moto.id if moto else None) not in selecao:
                continue
        variaveis = montar_variaveis(cliente, moto, passagem)
        itens.append({
            "cliente_id": cliente.id,
            "nome": cliente.nome,
            "telefone_destino": telefone,
            "telefone_origem": telefone_origem,
            "telefone_alternativo": telefone_alternativo,
            "telefone_principal": cliente.telefone,
            "telefone2": getattr(cliente, "telefone2", None),
            "opt_in": bool(cliente.whatsapp_opt_in),
            "sem_opt_in": not cliente.whatsapp_opt_in,
            "pode_enviar": bool(cliente.whatsapp_opt_in) or ignorar_opt_in,
            "motocicleta_id": moto.id if moto else None,
            "modelo": variaveis["modelo"],
            "ultima_passagem": data_ultima.isoformat(),
            "dias_desde_ultima_passagem": dias,
            "ultima_revisao": variaveis["ultima_revisao"],
            "km": passagem.km if passagem.km else (moto.km if moto else None),
            "proxima_revisao": variaveis["proxima_revisao"],
            "variaveis": variaveis,
            "mensagem_preview": renderizar_lembrete(variaveis),
        })
    itens.sort(key=lambda i: i["dias_desde_ultima_passagem"], reverse=True)
    return itens[:limite]


# -------------------------------------------------------------------- fila
def criar_fila(
    db: Session,
    elegiveis: list[dict],
    status: str = "AGENDADA",
    agendada_para: datetime | None = None,
    campanha_id: int | None = None,
    template: str | None = None,
    permitir_sem_opt_in: bool = False,
) -> tuple[list[MensagemWhatsApp], int]:
    """Cria mensagens na fila, pulando quem já tem RASCUNHO/AGENDADA pendente
    para o mesmo template. Não faz commit (quem chama decide).

    permitir_sem_opt_in=True (só o lote explícito com ignorar_opt_in):
    itens sem opt-in entram na fila e a mensagem nasce com o marcador
    "sem_opt_in": true dentro do JSON de variáveis — é esse marcador que
    autoriza enviar()/processar_fila() a não re-bloquearem a mensagem.
    O opt-in do cliente não é tocado. Sem o parâmetro, item sem opt-in
    continua sendo pulado (comportamento de sempre)."""
    if status not in {"RASCUNHO", "AGENDADA"}:
        raise ValueError("status inicial deve ser RASCUNHO ou AGENDADA")
    template = template or settings().whatsapp_template_lembrete
    if status == "AGENDADA" and agendada_para is None:
        agendada_para = datetime.utcnow()
    pendentes = {
        (m.cliente_id, m.template)
        for m in db.scalars(select(MensagemWhatsApp).where(
            MensagemWhatsApp.status.in_(("RASCUNHO", "AGENDADA")),
            MensagemWhatsApp.cliente_id.in_([e["cliente_id"] for e in elegiveis] or [0]),
        )).all()
    }
    criadas: list[MensagemWhatsApp] = []
    ignoradas = 0
    for item in elegiveis:
        if item.get("opt_in") is False and not permitir_sem_opt_in:
            # Preview sem opt-in (via telefone2) nunca vira fila/envio.
            ignoradas += 1
            continue
        if (item["cliente_id"], template) in pendentes:
            ignoradas += 1
            continue
        variaveis = dict(item["variaveis"])
        if permitir_sem_opt_in and item.get("sem_opt_in"):
            # Marcador de origem do lote, sem migration: viaja no JSON de
            # variáveis (as chaves do template são só nome/modelo; a chave
            # extra é ignorada no payload da Meta e fica auditável na fila).
            variaveis["sem_opt_in"] = True
        mensagem = MensagemWhatsApp(
            cliente_id=item["cliente_id"],
            campanha_id=campanha_id,
            motocicleta_id=item.get("motocicleta_id"),
            template=template,
            telefone_destino=item["telefone_destino"],
            variaveis=json.dumps(variaveis, ensure_ascii=False),
            mensagem_preview=item["mensagem_preview"],
            status=status,
            agendada_para=agendada_para if status == "AGENDADA" else None,
        )
        db.add(mensagem)
        criadas.append(mensagem)
        pendentes.add((item["cliente_id"], template))
    db.flush()
    return criadas, ignoradas


# ------------------------------------------------------------------- envio
def motivos_bloqueio(cfg: Settings | None = None) -> list[str]:
    cfg = cfg or settings()
    motivos = []
    if cfg.whatsapp_modo_simulacao:
        motivos.append("WHATSAPP_MODO_SIMULACAO ligado")
    if not cfg.whatsapp_enabled:
        motivos.append("WHATSAPP_ENABLED desligado")
    if not cfg.whatsapp_access_token:
        motivos.append("WHATSAPP_ACCESS_TOKEN ausente")
    if not cfg.whatsapp_phone_number_id:
        motivos.append("WHATSAPP_PHONE_NUMBER_ID ausente")
    if not cfg.crm_disparos_ativos:
        motivos.append("CRM_DISPAROS_ATIVOS desligado")
    return motivos


def pode_enviar_real(cfg: Settings | None = None) -> bool:
    return not motivos_bloqueio(cfg)


def _payload_template(cfg: Settings, mensagem: MensagemWhatsApp) -> dict:
    try:
        variaveis = json.loads(mensagem.variaveis or "{}")
    except (ValueError, TypeError):
        variaveis = {}
    parametros = [
        {"type": "text", "text": str(variaveis.get(chave) or "-")}
        for chave in ORDEM_VARIAVEIS
    ]
    return {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": mensagem.telefone_destino,
        "type": "template",
        "template": {
            "name": mensagem.template,
            "language": {"code": cfg.whatsapp_template_language},
            "components": [{"type": "body", "parameters": parametros}],
        },
    }


def _chamar_meta(cfg: Settings, mensagem: MensagemWhatsApp) -> str:
    """POST na Cloud API; devolve o provider_message_id. Só é chamado com
    pode_enviar_real() verdadeiro. Token vai só no header, nunca em log/erro."""
    url = (
        f"https://graph.facebook.com/{cfg.whatsapp_api_version}/"
        f"{cfg.whatsapp_phone_number_id}/messages"
    )
    payload = _payload_template(cfg, mensagem)
    headers = {
        "Authorization": f"Bearer {cfg.whatsapp_access_token}",
        "Content-Type": "application/json",
    }
    try:
        import httpx  # requirements.txt; import tardio p/ modo simulado
    except ImportError:
        httpx = None
    if httpx is not None:
        resposta = httpx.post(url, json=payload, headers=headers, timeout=15.0)
        if resposta.status_code >= 400:
            raise RuntimeError(f"Meta HTTP {resposta.status_code}: {resposta.text[:300]}")
        dados = resposta.json()
    else:
        import urllib.request
        requisicao = urllib.request.Request(
            url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST"
        )
        try:
            with urllib.request.urlopen(requisicao, timeout=15) as resp:  # noqa: S310 (URL fixa da Meta)
                dados = json.loads(resp.read().decode("utf-8"))
        except Exception as exc:  # HTTPError/URLError sem vazar header/token
            corpo = ""
            if hasattr(exc, "read"):
                try:
                    corpo = exc.read().decode("utf-8", "ignore")[:300]
                except Exception:
                    corpo = ""
            raise RuntimeError(f"Meta erro: {exc} {corpo}".strip()) from None
    mensagens = dados.get("messages") or []
    if not mensagens or not mensagens[0].get("id"):
        raise RuntimeError(f"Meta sem message id: {str(dados)[:300]}")
    return str(mensagens[0]["id"])


def mensagem_sem_opt_in(mensagem: MensagemWhatsApp) -> bool:
    """True se a mensagem nasceu do lote explícito ignorar_opt_in
    (marcador "sem_opt_in" gravado por criar_fila no JSON de variáveis)."""
    try:
        return bool(json.loads(mensagem.variaveis or "{}").get("sem_opt_in"))
    except (ValueError, TypeError):
        return False


def enviar(db: Session, mensagem: MensagemWhatsApp, cfg: Settings | None = None) -> MensagemWhatsApp:
    """Processa uma mensagem da fila. Sem condições de envio real -> SIMULADA.

    Revalida opt-in/opt-out/telefone na hora. Não faz commit.
    Opt-out (whatsapp_opt_out_em) bloqueia SEMPRE, inclusive mensagens
    do lote sem opt-in. Sem opt-in, só passa a mensagem que carrega o
    marcador do lote explícito (mensagem_sem_opt_in) — é o que impede
    processar_fila de re-bloquear esse lote.
    """
    cfg = cfg or settings()
    cliente = db.get(Cliente, mensagem.cliente_id)
    if cliente is None or cliente.whatsapp_opt_out_em is not None:
        mensagem.status = "FALHA"
        mensagem.erro = "Cliente inexistente ou com opt-out registrado"
        db.flush()
        return mensagem
    if not cliente.whatsapp_opt_in and not mensagem_sem_opt_in(mensagem):
        mensagem.status = "FALHA"
        mensagem.erro = "Cliente sem opt-in"
        db.flush()
        return mensagem
    telefone = normalizar_telefone_br(mensagem.telefone_destino) or escolher_telefone(cliente)[0]
    if not telefone:
        mensagem.status = "FALHA"
        mensagem.erro = "Telefone de destino inválido"
        db.flush()
        return mensagem
    mensagem.telefone_destino = telefone

    if not pode_enviar_real(cfg):
        mensagem.status = "SIMULADA"
        mensagem.enviada_em = None
        mensagem.provider_message_id = None
        mensagem.erro = None
        logger.info("WhatsApp SIMULADO mensagem=%s cliente=%s motivos=%s",
                    mensagem.id, mensagem.cliente_id, "; ".join(motivos_bloqueio(cfg)))
        db.flush()
        return mensagem

    try:
        mensagem.provider_message_id = _chamar_meta(cfg, mensagem)
        mensagem.status = "ENVIADA"
        mensagem.enviada_em = datetime.utcnow()
        mensagem.erro = None
    except Exception as exc:  # erro da Meta/rede vira FALHA, sem derrubar a fila
        mensagem.status = "FALHA"
        mensagem.erro = str(exc)[:500]
        logger.warning("WhatsApp FALHA mensagem=%s cliente=%s erro=%s",
                       mensagem.id, mensagem.cliente_id, mensagem.erro)
    db.flush()
    return mensagem


def processar_fila(db: Session, limite: int = 100, agora: datetime | None = None,
                   cfg: Settings | None = None) -> dict:
    """Processa AGENDADA vencidas (simula ou envia conforme a configuração)."""
    agora = agora or datetime.utcnow()
    limite = max(1, min(int(limite or 100), 500))
    mensagens = db.scalars(
        select(MensagemWhatsApp)
        .where(
            MensagemWhatsApp.status == "AGENDADA",
            (MensagemWhatsApp.agendada_para.is_(None)) | (MensagemWhatsApp.agendada_para <= agora),
        )
        .order_by(MensagemWhatsApp.agendada_para, MensagemWhatsApp.id)
        .limit(limite)
    ).all()
    resumo = {"processadas": 0, "simuladas": 0, "enviadas": 0, "falhas": 0,
              "modo_simulacao": not pode_enviar_real(cfg), "ids": []}
    for mensagem in mensagens:
        enviar(db, mensagem, cfg=cfg)
        resumo["processadas"] += 1
        resumo["ids"].append(mensagem.id)
        if mensagem.status == "SIMULADA":
            resumo["simuladas"] += 1
        elif mensagem.status == "ENVIADA":
            resumo["enviadas"] += 1
        elif mensagem.status == "FALHA":
            resumo["falhas"] += 1
    db.commit()
    return resumo
