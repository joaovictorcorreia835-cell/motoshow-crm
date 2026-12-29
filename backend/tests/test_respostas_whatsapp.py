"""Respostas de clientes do WhatsApp (app/services/respostas_whatsapp.py).

Padrão: o webhook e a rota GET são exercitados via TestClient com
`dependency_overrides` apontando o get_db para um SQLite em memória
isolado (engine própria por teste, sem tocar no banco da aplicação) —
assim dá para postar payloads da Meta e conferir o que foi gravado.
A extração de texto por tipo é testada direto no serviço.
"""
from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import Settings
from app.core.database import Base, get_db
from app.main import app
from app.models import base as _modelos  # noqa: F401  (registra as tabelas)
from app.models.base import Cliente, MensagemWhatsApp, RespostaWhatsApp
from app.services import respostas_whatsapp as respostas_service

EPOCH = 1767009600  # timestamp fixo das respostas de teste
RECEBIDA_EM = datetime.utcfromtimestamp(EPOCH)


@pytest.fixture()
def ambiente(monkeypatch):
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False},
        poolclass=StaticPool)
    Base.metadata.create_all(engine)
    SessionTest = sessionmaker(bind=engine)

    def _get_db():
        db = SessionTest()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _get_db
    # Webhook dos testes sem app_secret (assinatura não é exigida).
    monkeypatch.setattr("app.api.routes.settings",
                        lambda: Settings(whatsapp_app_secret=None))
    with TestClient(app) as client:
        yield client, SessionTest
    app.dependency_overrides.clear()
    engine.dispose()


# ------------------------------------------------------------------ seeds
def seed_cliente(SessionTest, nome="Maria", telefone="(94) 91111-2222",
                 telefone2="(94) 98877-1000", opt_in=True):
    db = SessionTest()
    cliente = Cliente(nome=nome, telefone=telefone, telefone2=telefone2,
                      whatsapp_opt_in=opt_in)
    db.add(cliente)
    db.commit()
    db.refresh(cliente)
    cliente_id = cliente.id
    db.close()
    return cliente_id


def seed_mensagem(SessionTest, cliente_id, wamid="wamid.enviada.1",
                  status="ENVIADA", enviada_em=None):
    db = SessionTest()
    mensagem = MensagemWhatsApp(
        cliente_id=cliente_id, template="lembrete_revisao",
        telefone_destino="5594988771000", status=status,
        provider_message_id=wamid,
        enviada_em=enviada_em or datetime(2026, 12, 20, 10, 0, 0))
    db.add(mensagem)
    db.commit()
    db.refresh(mensagem)
    mensagem_id = mensagem.id
    db.close()
    return mensagem_id


def todas_respostas(SessionTest):
    db = SessionTest()
    itens = db.scalars(select(RespostaWhatsApp)).all()
    db.expunge_all()
    db.close()
    return itens


# ---------------------------------------------------------------- payload
def payload(mensagens=None, statuses=None):
    valor = {"messaging_product": "whatsapp",
             "metadata": {"display_phone_number": "15553523092",
                          "phone_number_id": "1447725371768557"}}
    if mensagens is not None:
        valor["messages"] = mensagens
    if statuses is not None:
        valor["statuses"] = statuses
    return {"object": "whatsapp_business_account",
            "entry": [{"id": "1", "changes": [{"field": "messages", "value": valor}]}]}


def msg_texto(de="5594988771000", wamid="wamid.resposta.1",
              texto="Quero agendar minha revisão", contexto_id=None,
              timestamp=str(EPOCH)):
    item = {"from": de, "id": wamid, "timestamp": timestamp,
            "type": "text", "text": {"body": texto}}
    if contexto_id:
        item["context"] = {"from": "15553523092", "id": contexto_id}
    return item


def post_webhook(client, corpo):
    resposta = client.post("/api/v1/webhooks/whatsapp", json=corpo)
    assert resposta.status_code == 200, resposta.text
    return resposta.json()


# ----------------------------------------------------------------- webhook
def test_webhook_salva_resposta_e_vincula_pelo_telefone2(ambiente):
    client, SessionTest = ambiente
    # O número que responde é o telefone2; o principal é outro.
    cliente_id = seed_cliente(SessionTest)
    mensagem_id = seed_mensagem(SessionTest, cliente_id)

    corpo = post_webhook(client, payload(mensagens=[
        msg_texto(contexto_id="wamid.enviada.1")]))
    assert corpo["recebidas"] == 1
    assert corpo["respostas_salvas"] == 1

    respostas = todas_respostas(SessionTest)
    assert len(respostas) == 1
    salva = respostas[0]
    assert salva.cliente_id == cliente_id
    assert salva.mensagem_whatsapp_id == mensagem_id
    assert salva.telefone == "5594988771000"
    assert salva.texto == "Quero agendar minha revisão"
    assert salva.tipo == "text"
    assert salva.provider_message_id == "wamid.resposta.1"
    assert salva.recebida_em == RECEBIDA_EM
    assert salva.opt_out is False

    dados = client.get("/api/v1/whatsapp/respostas").json()
    assert dados["total"] == 1
    item = dados["itens"][0]
    assert item["cliente_id"] == cliente_id
    assert item["cliente_nome"] == "Maria"
    assert item["texto"] == "Quero agendar minha revisão"
    assert item["opt_out"] is False


def test_webhook_idempotente_mesmo_wamid(ambiente):
    client, SessionTest = ambiente
    seed_cliente(SessionTest)
    corpo = payload(mensagens=[msg_texto()])

    post_webhook(client, corpo)
    post_webhook(client, corpo)  # reenvio da Meta: não duplica

    assert len(todas_respostas(SessionTest)) == 1
    assert client.get("/api/v1/whatsapp/respostas").json()["total"] == 1


def test_webhook_sair_desliga_opt_in(ambiente):
    client, SessionTest = ambiente
    cliente_id = seed_cliente(SessionTest, opt_in=True)

    post_webhook(client, payload(mensagens=[msg_texto(texto="SAIR")]))

    db = SessionTest()
    cliente = db.get(Cliente, cliente_id)
    assert cliente.whatsapp_opt_in is False
    assert cliente.whatsapp_opt_out_em == RECEBIDA_EM
    db.close()

    salva = todas_respostas(SessionTest)[0]
    assert salva.opt_out is True
    item = client.get("/api/v1/whatsapp/respostas").json()["itens"][0]
    assert item["opt_out"] is True


def test_webhook_resposta_sem_cliente_salva_sem_vinculo(ambiente):
    client, SessionTest = ambiente

    post_webhook(client, payload(mensagens=[
        msg_texto(de="5594900000000", wamid="wamid.desconhecida")]))

    respostas = todas_respostas(SessionTest)
    assert len(respostas) == 1
    assert respostas[0].cliente_id is None
    assert respostas[0].mensagem_whatsapp_id is None

    item = client.get("/api/v1/whatsapp/respostas").json()["itens"][0]
    assert item["cliente_id"] is None
    assert item["cliente_nome"] is None


def test_webhook_vinculo_sem_contexto_usa_ultima_enviada(ambiente):
    client, SessionTest = ambiente
    cliente_id = seed_cliente(SessionTest)
    seed_mensagem(SessionTest, cliente_id, wamid="wamid.enviada.antiga",
                  enviada_em=datetime(2026, 12, 10, 10, 0, 0))
    recente_id = seed_mensagem(
        SessionTest, cliente_id, wamid="wamid.enviada.recente",
        enviada_em=datetime(2026, 12, 22, 10, 0, 0))

    post_webhook(client, payload(mensagens=[msg_texto()]))  # sem context

    assert todas_respostas(SessionTest)[0].mensagem_whatsapp_id == recente_id


def test_webhook_statuses_continuam_atualizando(ambiente):
    client, SessionTest = ambiente
    cliente_id = seed_cliente(SessionTest)
    mensagem_id = seed_mensagem(SessionTest, cliente_id)

    post_webhook(client, payload(statuses=[
        {"id": "wamid.enviada.1", "status": "read",
         "timestamp": str(EPOCH), "recipient_id": "5594988771000"}]))

    db = SessionTest()
    assert db.get(MensagemWhatsApp, mensagem_id).status == "LIDA"
    db.close()
    assert todas_respostas(SessionTest) == []


# -------------------------------------------------------------------- rota
def test_rota_respostas_estrutura_ordem_e_limite(ambiente):
    client, SessionTest = ambiente
    vazio = client.get("/api/v1/whatsapp/respostas")
    assert vazio.status_code == 200
    assert vazio.json() == {"total": 0, "itens": []}

    db = SessionTest()
    for indice in range(3):
        salva = respostas_service.salvar_resposta(db, msg_texto(
            wamid=f"wamid.rota.{indice}",
            timestamp=str(EPOCH + indice * 3600)))
        assert salva is not None
    db.commit()
    db.close()

    dados = client.get("/api/v1/whatsapp/respostas").json()
    assert dados["total"] == 3
    # Da mais nova para a mais antiga.
    assert [i["id"] for i in dados["itens"]] == sorted(
        (i["id"] for i in dados["itens"]), reverse=True)
    esperado = {"id", "cliente_id", "cliente_nome", "telefone", "texto",
                "tipo", "recebida_em", "mensagem_whatsapp_id", "opt_out"}
    for item in dados["itens"]:
        assert set(item) == esperado

    limitado = client.get("/api/v1/whatsapp/respostas?limite=2").json()
    assert limitado["total"] == 2
    assert len(limitado["itens"]) == 2


# ----------------------------------------------------------------- serviço
def test_extrair_texto_por_tipo():
    tipo, texto = respostas_service.extrair_texto(
        {"type": "text", "text": {"body": "Oi"}})
    assert (tipo, texto) == ("text", "Oi")

    tipo, texto = respostas_service.extrair_texto(
        {"type": "button", "button": {"payload": "SIM", "text": "Sim"}})
    assert (tipo, texto) == ("button", "Sim")

    tipo, texto = respostas_service.extrair_texto(
        {"type": "interactive",
         "interactive": {"type": "button_reply",
                         "button_reply": {"id": "1", "title": "Agendar"}}})
    assert (tipo, texto) == ("interactive", "Agendar")

    tipo, texto = respostas_service.extrair_texto(
        {"type": "interactive",
         "interactive": {"type": "list_reply",
                         "list_reply": {"id": "2", "title": "Outro dia"}}})
    assert (tipo, texto) == ("interactive", "Outro dia")

    tipo, texto = respostas_service.extrair_texto(
        {"type": "image", "image": {"id": "mid.1"}})
    assert (tipo, texto) == ("outro", "")


def test_opt_out_so_palavra_exata():
    assert respostas_service._eh_opt_out("SAIR")
    assert respostas_service._eh_opt_out(" sair ")
    assert respostas_service._eh_opt_out("sair")
    assert not respostas_service._eh_opt_out("Quero sair")
    assert not respostas_service._eh_opt_out("SAIR!")
    assert not respostas_service._eh_opt_out("")
