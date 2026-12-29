"""Métricas de retorno do chamamento (app/services/metricas_retorno.py).

Padrão: fixtures com SQLite em memória (engine própria por teste, sem
tocar no banco da aplicação) para as funções puras do serviço, com datas
fixas — envio/retorno precisam de datas controladas que a API não
permite forjar. A rota é coberta com TestClient, como nos demais
testes, só na estrutura da resposta (o banco do app é compartilhado).
"""
from datetime import datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base
from app.models import base as _modelos  # noqa: F401  (registra as tabelas)
from app.models.base import Cliente, MensagemWhatsApp, Passagem
from app.services import metricas_retorno

AGORA = datetime(2026, 12, 15, 12, 0, 0)


@pytest.fixture()
def db():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False},
        poolclass=StaticPool)
    Base.metadata.create_all(engine)
    sessao = sessionmaker(bind=engine)()
    yield sessao
    sessao.close()
    engine.dispose()


def cliente(db, nome, telefone="(94) 98877-1000", opt_in=False, opt_out=False):
    item = Cliente(
        nome=nome, telefone=telefone, whatsapp_opt_in=opt_in,
        whatsapp_opt_out_em=datetime(2026, 9, 1) if opt_out else None)
    db.add(item)
    db.flush()
    return item


def passagem(db, cliente_id, quando):
    item = Passagem(cliente_id=cliente_id, data_passagem=quando,
                    tipo_servico="1REV", km=1000)
    db.add(item)
    db.flush()
    return item


def mensagem(db, cliente_id, status, enviada_em=None):
    item = MensagemWhatsApp(
        cliente_id=cliente_id, template="lembrete_revisao",
        telefone_destino="5594988771000", status=status,
        enviada_em=enviada_em)
    db.add(item)
    db.flush()
    return item


# ---------------------------------------------------------- pós-envio
def test_retorno_apos_envio_dentro_e_fora_da_janela(db):
    envio = datetime(2026, 10, 1, 10, 0, 0)
    a = cliente(db, "A")
    mensagem(db, a.id, "ENVIADA", enviada_em=envio)
    passagem(db, a.id, envio + timedelta(days=30))          # dentro (60d)

    b = cliente(db, "B")
    mensagem(db, b.id, "ENTREGUE", enviada_em=envio)
    passagem(db, b.id, envio - timedelta(days=10))          # antes: não conta
    passagem(db, b.id, envio + timedelta(days=75))          # fora da janela

    c = cliente(db, "C")
    mensagem(db, c.id, "SIMULADA")                          # simulada não é envio
    passagem(db, c.id, envio + timedelta(days=5))

    d = cliente(db, "D")
    mensagem(db, d.id, "LIDA", enviada_em=datetime(2026, 11, 1, 9, 0, 0))
    passagem(db, d.id, datetime(2026, 11, 2, 9, 0, 0))      # dentro

    resultado = metricas_retorno.retorno_apos_envio(db, janela_dias=60, agora=AGORA)
    assert resultado["enviadas"] == 3
    assert resultado["retornaram"] == 2
    assert resultado["taxa"] == round(2 / 3, 4)

    curto = metricas_retorno.retorno_apos_envio(db, janela_dias=10, agora=AGORA)
    assert curto["enviadas"] == 3 and curto["retornaram"] == 1


def test_retorno_apos_envio_sem_envios_taxa_none(db):
    resultado = metricas_retorno.retorno_apos_envio(db, agora=AGORA)
    assert resultado == {"enviadas": 0, "retornaram": 0, "taxa": None,
                         "janela_dias": 60}


# ---------------------------------------------------------- série mensal
def test_serie_mensal_retorno_linha_de_base(db):
    a = cliente(db, "A")
    passagem(db, a.id, datetime(2026, 5, 20))
    passagem(db, a.id, datetime(2026, 12, 10))              # retorna em dezembro
    b = cliente(db, "B")
    passagem(db, b.id, datetime(2026, 5, 20))               # elegível, não retorna
    c = cliente(db, "C")
    passagem(db, c.id, datetime(2026, 11, 1))               # recente: fora da janela

    serie = metricas_retorno.serie_mensal_retorno(db, meses=12, agora=AGORA)
    assert len(serie) == 12
    assert serie[-1]["mes"] == "2026-12"
    dezembro = serie[-1]
    assert dezembro["elegiveis"] == 2
    assert dezembro["retornaram"] == 1
    assert dezembro["taxa"] == 0.5
    novembro = serie[-2]
    assert novembro["mes"] == "2026-11"
    assert novembro["elegiveis"] == 2
    assert novembro["retornaram"] == 0
    assert novembro["taxa"] == 0.0


# ---------------------------------------------------------- comparativo
def test_comparativo_com_vs_sem_lembrete(db):
    t0 = datetime(2026, 10, 1, 10, 0, 0)
    antiga = datetime(2026, 4, 4)  # 180 dias antes de t0: dentro da janela

    com = cliente(db, "Com", telefone="(94) 98877-2001", opt_in=True)
    passagem(db, com.id, antiga)
    mensagem(db, com.id, "ENVIADA", enviada_em=t0)
    passagem(db, com.id, t0 + timedelta(days=20))           # retornou

    sem1 = cliente(db, "Sem1", telefone="(94) 98877-2002", opt_in=False)
    passagem(db, sem1.id, antiga)
    passagem(db, sem1.id, t0 + timedelta(days=30))          # retornou sem lembrete

    sem2 = cliente(db, "Sem2", telefone="(94) 98877-2003", opt_in=False)
    passagem(db, sem2.id, antiga)                           # não retornou

    fora_optout = cliente(db, "OptOut", telefone="(94) 98877-2004", opt_out=True)
    passagem(db, fora_optout.id, antiga)                    # excluído: opt-out

    fora_fone = cliente(db, "SemFone", telefone="123", opt_in=False)
    passagem(db, fora_fone.id, antiga)                      # excluído: sem telefone válido

    resultado = metricas_retorno.comparativo(db, janela_dias=60, agora=AGORA)
    assert resultado["com_lembrete"] == {"n": 1, "retornaram": 1, "taxa": 1.0}
    assert resultado["sem_lembrete"] == {"n": 2, "retornaram": 1, "taxa": 0.5}
    assert resultado["referencia"] == t0.isoformat()


def test_comparativo_sem_nenhum_envio(db):
    recente = cliente(db, "Elegivel", telefone="(94) 98877-3001", opt_in=False)
    passagem(db, recente.id, AGORA - timedelta(days=200))   # na janela hoje

    resultado = metricas_retorno.comparativo(db, janela_dias=60, agora=AGORA)
    assert resultado["com_lembrete"] == {"n": 0, "retornaram": 0, "taxa": None}
    assert resultado["sem_lembrete"]["n"] == 1
    assert resultado["sem_lembrete"]["taxa"] is None
    assert resultado["referencia"] is None


# ---------------------------------------------------------- resumo + rota
def test_resumo_metricas_estrutura(db):
    envio = datetime(2026, 10, 1, 10, 0, 0)
    a = cliente(db, "A", opt_in=True)
    passagem(db, a.id, datetime(2026, 5, 20))
    mensagem(db, a.id, "ENVIADA", enviada_em=envio)
    mensagem(db, a.id, "AGENDADA")
    passagem(db, a.id, envio + timedelta(days=15))

    resumo = metricas_retorno.resumo_metricas(db, janela_dias=60, meses=12, agora=AGORA)
    assert resumo["janela_dias"] == 60
    assert resumo["funil"]["enfileiradas"] == 2
    assert resumo["funil"]["enviadas"] == 1
    assert resumo["funil"]["entregues"] == 0
    assert resumo["funil"]["retornaram"] == 1
    assert resumo["funil"]["taxa_retorno"] == 1.0
    assert len(resumo["serie_mensal"]) == 12
    assert set(resumo["comparativo"]) == {"com_lembrete", "sem_lembrete",
                                          "janela_dias", "referencia"}


def test_rota_metricas_estrutura_e_validacao():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as client:
        resposta = client.get("/api/v1/whatsapp/metricas")
        assert resposta.status_code == 200, resposta.text
        dados = resposta.json()
        assert dados["janela_dias"] == 60
        assert set(dados["funil"]) == {"elegiveis", "enfileiradas", "enviadas",
                                       "entregues", "retornaram", "taxa_retorno"}
        assert len(dados["serie_mensal"]) == 12
        for item in dados["serie_mensal"]:
            assert set(item) == {"mes", "elegiveis", "retornaram", "taxa"}
        assert set(dados["comparativo"]["com_lembrete"]) == {"n", "retornaram", "taxa"}
        assert set(dados["comparativo"]["sem_lembrete"]) == {"n", "retornaram", "taxa"}
        assert client.get("/api/v1/whatsapp/metricas?janela_dias=0").status_code == 422
        assert client.get("/api/v1/whatsapp/metricas?meses=25").status_code == 422
