"""Métricas de RETORNO do chamamento via WhatsApp (MOTOSHOW Parauapebas).

Objetivo: medir se os clientes chamados pelo WhatsApp estão voltando à
oficina, e comparar a evolução mês a mês com a linha de base histórica
(retorno espontâneo de quem estava na mesma janela de chamamento).

Definições (não mudar sem atualizar os testes e a tela):
- Data de uma passagem: `data_passagem` ou, se nula, `criado_em` (mesma
  convenção de `listar_elegiveis` em whatsapp.py).
- Mensagem EFETIVAMENTE ENVIADA: status ENVIADA, ENTREGUE ou LIDA.
  ENTREGUE/LIDA são progressões do webhook sobre uma mensagem ENVIADA;
  SIMULADA nunca conta (nada saiu da máquina) e FALHA/RASCUNHO/AGENDADA
  também não. Momento do envio: `enviada_em` (gravado no envio real),
  com fallback para `atualizado_em` e depois `criado_em`.
- Mensagem ENTREGUE: status ENTREGUE ou LIDA.
- Retorno após envio: existe Passagem do MESMO cliente com data
  posterior ao envio e até `janela_dias` depois (envio < data <= envio +
  janela). A contagem de `retorno_apos_envio` é POR MENSAGEM (um cliente
  com 2 envios conta 2 vezes), como pede o funil de disparos.
- Janela de chamamento (série mensal e comparativo): última passagem há
  >= dias_min e < dias_max dias (padrão 150/400, igual ao whatsapp.py),
  avaliada na data de referência de cada mês/coorte.
- Taxa: retornaram/total arredondado a 4 casas; None quando total é 0
  (sem base para medir, diferente de 0% de retorno).
- Envios recentes têm janela de observação incompleta (a janela ainda
  está correndo): a taxa deles tende a subir com o tempo.

Nenhuma função faz commit nem altera dados: só leitura.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.base import Cliente, MensagemWhatsApp, Passagem
from app.services import whatsapp as whatsapp_service

STATUS_ENVIADAS = ("ENVIADA", "ENTREGUE", "LIDA")
STATUS_ENTREGUES = ("ENTREGUE", "LIDA")
STATUS_FILA = ("RASCUNHO", "AGENDADA")


def _data_passagem(passagem: Passagem) -> datetime:
    return passagem.data_passagem or passagem.criado_em


def _momento_envio(mensagem: MensagemWhatsApp) -> datetime | None:
    return mensagem.enviada_em or mensagem.atualizado_em or mensagem.criado_em


def _taxa(retornaram: int, total: int) -> float | None:
    if not total:
        return None
    return round(retornaram / total, 4)


def _passagens_por_cliente(db: Session) -> dict[int, list[datetime]]:
    """cliente_id -> datas de passagem ordenadas (todas as passagens)."""
    por_cliente: dict[int, list[datetime]] = {}
    for passagem in db.scalars(select(Passagem)).all():
        por_cliente.setdefault(passagem.cliente_id, []).append(_data_passagem(passagem))
    for datas in por_cliente.values():
        datas.sort()
    return por_cliente


def _retornou_entre(datas: list[datetime], inicio: datetime, fim: datetime) -> bool:
    """True se há passagem em (inicio, fim] — posterior a `inicio`."""
    return any(inicio < data <= fim for data in datas)


def _ultima_antes(datas: list[datetime], referencia: datetime) -> datetime | None:
    anterior = None
    for data in datas:
        if data >= referencia:
            break
        anterior = data
    return anterior


def _na_janela_chamamento(ultima: datetime | None, referencia: datetime,
                          dias_min: int, dias_max: int) -> bool:
    if ultima is None:
        return False
    dias = (referencia - ultima).days
    return dias_min <= dias < dias_max


# ------------------------------------------------------------ pós-envio
def retorno_apos_envio(db: Session, janela_dias: int = 60,
                       agora: datetime | None = None) -> dict:
    """Retorno por mensagem enviada: quantas mensagens efetivamente
    enviadas foram seguidas de nova passagem do cliente em até
    `janela_dias` dias após o envio."""
    passagens = _passagens_por_cliente(db)
    mensagens = db.scalars(
        select(MensagemWhatsApp).where(MensagemWhatsApp.status.in_(STATUS_ENVIADAS))
    ).all()
    enviadas = 0
    retornaram = 0
    for mensagem in mensagens:
        envio = _momento_envio(mensagem)
        if envio is None:
            continue
        enviadas += 1
        limite = envio + timedelta(days=janela_dias)
        if _retornou_entre(passagens.get(mensagem.cliente_id, []), envio, limite):
            retornaram += 1
    return {
        "enviadas": enviadas,
        "retornaram": retornaram,
        "taxa": _taxa(retornaram, enviadas),
        "janela_dias": janela_dias,
    }


# ------------------------------------------------------------ série mensal
def _inicio_mes(ano: int, mes: int) -> datetime:
    return datetime(ano, mes, 1)


def _somar_meses(inicio: datetime, quantidade: int) -> datetime:
    total = (inicio.year * 12 + (inicio.month - 1)) + quantidade
    return datetime(total // 12, total % 12 + 1, 1)


def serie_mensal_retorno(db: Session, meses: int = 12, dias_min: int = 150,
                         dias_max: int = 400, agora: datetime | None = None) -> list[dict]:
    """Linha de base histórica, independente de disparo: para cada mês,
    clientes cuja última passagem ANTES do mês estava na janela de
    chamamento (dias_min..dias_max dias sem retornar, avaliado no dia 1º
    do mês) e quantos deles tiveram nova passagem dentro daquele mês.

    Contagem por CLIENTE (não por moto). Meses em ordem crescente,
    terminando no mês corrente (parcial)."""
    agora = agora or datetime.utcnow()
    meses = max(1, min(int(meses or 12), 24))
    passagens = _passagens_por_cliente(db)
    primeiro = _somar_meses(_inicio_mes(agora.year, agora.month), -(meses - 1))
    serie: list[dict] = []
    for indice in range(meses):
        inicio = _somar_meses(primeiro, indice)
        fim = _somar_meses(inicio, 1)
        elegiveis = 0
        retornaram = 0
        for datas in passagens.values():
            ultima = _ultima_antes(datas, inicio)
            if not _na_janela_chamamento(ultima, inicio, dias_min, dias_max):
                continue
            elegiveis += 1
            if any(inicio <= data < fim for data in datas):
                retornaram += 1
        serie.append({
            "mes": f"{inicio.year:04d}-{inicio.month:02d}",
            "elegiveis": elegiveis,
            "retornaram": retornaram,
            "taxa": _taxa(retornaram, elegiveis),
        })
    return serie


# ------------------------------------------------------------ comparativo
def comparativo(db: Session, janela_dias: int = 60, dias_min: int = 150,
                dias_max: int = 400, agora: datetime | None = None) -> dict:
    """Quem recebeu lembrete vs. quem era elegível e não recebeu.

    - com_lembrete: clientes distintos com >= 1 mensagem efetivamente
      enviada; o retorno é medido a partir do PRIMEIRO envio de cada
      cliente, na janela de `janela_dias` dias.
    - sem_lembrete: clientes que NUNCA receberam mensagem enviada, sem
      opt-out, com telefone BR válido (regra do chamamento, via
      `whatsapp.escolher_telefone`) e cuja última passagem antes da data
      de referência estava na janela de chamamento. A referência é o
      momento do PRIMEIRO envio feito pelo CRM (mesmo ponto de partida
      do grupo com lembrete); o retorno é medido nos `janela_dias`
      seguintes à referência.
    - Sem nenhum envio registrado, não há referência comum: o grupo
      com_lembrete vem vazio e o sem_lembrete lista os elegíveis na
      janela avaliados em `agora`, com taxa None (janela ainda não
      observável).
    """
    agora = agora or datetime.utcnow()
    passagens = _passagens_por_cliente(db)
    mensagens = db.scalars(
        select(MensagemWhatsApp).where(MensagemWhatsApp.status.in_(STATUS_ENVIADAS))
    ).all()

    primeiro_envio_por_cliente: dict[int, datetime] = {}
    for mensagem in mensagens:
        envio = _momento_envio(mensagem)
        if envio is None:
            continue
        atual = primeiro_envio_por_cliente.get(mensagem.cliente_id)
        if atual is None or envio < atual:
            primeiro_envio_por_cliente[mensagem.cliente_id] = envio

    com_retornaram = 0
    for cliente_id, envio in primeiro_envio_por_cliente.items():
        limite = envio + timedelta(days=janela_dias)
        if _retornou_entre(passagens.get(cliente_id, []), envio, limite):
            com_retornaram += 1
    com_lembrete = {
        "n": len(primeiro_envio_por_cliente),
        "retornaram": com_retornaram,
        "taxa": _taxa(com_retornaram, len(primeiro_envio_por_cliente)),
    }

    if primeiro_envio_por_cliente:
        referencia: datetime | None = min(primeiro_envio_por_cliente.values())
        medir_retorno = True
    else:
        referencia = agora
        medir_retorno = False

    receberam = set(primeiro_envio_por_cliente)
    clientes = db.scalars(
        select(Cliente).where(Cliente.whatsapp_opt_out_em.is_(None))
    ).all()
    sem_n = 0
    sem_retornaram = 0
    limite_sem = referencia + timedelta(days=janela_dias)
    for cliente in clientes:
        if cliente.id in receberam:
            continue
        if whatsapp_service.escolher_telefone(cliente)[0] is None:
            continue
        datas = passagens.get(cliente.id, [])
        ultima = _ultima_antes(datas, referencia)
        if not _na_janela_chamamento(ultima, referencia, dias_min, dias_max):
            continue
        sem_n += 1
        if medir_retorno and _retornou_entre(datas, referencia, limite_sem):
            sem_retornaram += 1
    sem_lembrete = {
        "n": sem_n,
        "retornaram": sem_retornaram,
        "taxa": _taxa(sem_retornaram, sem_n) if medir_retorno else None,
    }
    return {
        "com_lembrete": com_lembrete,
        "sem_lembrete": sem_lembrete,
        "janela_dias": janela_dias,
        "referencia": referencia.isoformat() if medir_retorno else None,
    }


# ------------------------------------------------------------ resumo (rota)
def resumo_metricas(db: Session, janela_dias: int = 60, meses: int = 12,
                    dias_min: int = 150, dias_max: int = 400,
                    agora: datetime | None = None) -> dict:
    """Tudo que a tela "Resultados do chamamento" precisa, numa chamada.

    Funil:
    - elegiveis: itens (cliente/moto) elegíveis AGORA, pela mesma regra
      de `whatsapp.listar_elegiveis` (limite máximo de 500 do serviço).
    - enfileiradas: total de mensagens já criadas na fila (qualquer
      status, incluindo FALHA e SIMULADA).
    - enviadas/entregues: mensagens por faixa de status (ver constantes).
    - retornaram/taxa_retorno: de `retorno_apos_envio` (por mensagem).
    """
    agora = agora or datetime.utcnow()
    elegiveis = whatsapp_service.listar_elegiveis(
        db, dias_min=dias_min, dias_max=dias_max, limite=500, agora=agora)
    todas = db.scalars(select(MensagemWhatsApp.status)).all()
    retorno = retorno_apos_envio(db, janela_dias=janela_dias, agora=agora)
    funil = {
        "elegiveis": len(elegiveis),
        "enfileiradas": len(todas),
        "enviadas": sum(1 for s in todas if s in STATUS_ENVIADAS),
        "entregues": sum(1 for s in todas if s in STATUS_ENTREGUES),
        "retornaram": retorno["retornaram"],
        "taxa_retorno": retorno["taxa"],
    }
    return {
        "janela_dias": janela_dias,
        "funil": funil,
        "serie_mensal": serie_mensal_retorno(
            db, meses=meses, dias_min=dias_min, dias_max=dias_max, agora=agora),
        "comparativo": comparativo(
            db, janela_dias=janela_dias, dias_min=dias_min, dias_max=dias_max,
            agora=agora),
    }
