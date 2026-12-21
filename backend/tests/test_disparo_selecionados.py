from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import app
from app.services import whatsapp


def post(client, path, **payload):
    resposta = client.post("/api/v1" + path, json=payload)
    assert resposta.status_code in (200, 201), resposta.text
    return resposta.json()


def contato(client, sufixo, opt_in=True):
    cliente = post(client, "/clientes", nome=f"Teste {sufixo}", telefone=f"559499999{int(sufixo):04d}")
    if opt_in:
        post(client, f"/clientes/{cliente['id']}/whatsapp-optin")
    return cliente["id"]


def moto(client, cliente, chassi):
    m = post(client, "/motocicletas", cliente_id=cliente, chassi=chassi, modelo="Fazer")
    post(client, "/passagens", cliente_id=cliente, motocicleta_id=m["id"],
         data_passagem=(datetime.now(timezone.utc) - timedelta(days=190)).isoformat(),
         tipo_servico="1REV", km=1000)
    return {"cliente_id": cliente, "motocicleta_id": m["id"]}


def test_disparo_preserva_fila_alheia_revalida_e_evita_repeticao(monkeypatch):
    cfg = Settings(whatsapp_enabled=True, whatsapp_modo_simulacao=False, crm_disparos_ativos=True,
                   whatsapp_access_token="fake-token", whatsapp_phone_number_id="123")
    monkeypatch.setattr("app.api.routes.settings", lambda: cfg)
    chamadas = []
    monkeypatch.setattr(whatsapp, "_chamar_meta", lambda *args: chamadas.append(args))
    with TestClient(app) as client:
        a = contato(client, "1")
        alvo = moto(client, a, "TESTE000000000001")
        outro_modelo = moto(client, a, "TESTE000000000002")
        b = contato(client, "2")
        alheio = moto(client, b, "TESTE000000000003")
        inelegivel = moto(client, contato(client, "3", opt_in=False), "TESTE000000000004")
        post(client, "/whatsapp/lembretes", cliente_ids=[b])
        body = dict(idempotencia=str(uuid4()), contatos=[alvo, inelegivel])
        primeiro = post(client, "/whatsapp/disparos/selecionados", **body)
        replay = post(client, "/whatsapp/disparos/selecionados", **body)
        assert primeiro == replay == {
            "modo_simulacao": True, "selecionadas": 2, "simuladas": 1, "falhas": 0,
            "ignoradas_duplicados": 0, "inelegiveis": 1,
        }
        fila = client.get("/api/v1/whatsapp/fila").json()["itens"]
        assert {(m["motocicleta_id"], m["status"]) for m in fila} == {
            (alvo["motocicleta_id"], "SIMULADA"), (alheio["motocicleta_id"], "AGENDADA"),
        }
        body["contatos"] = [outro_modelo]
        assert client.post("/api/v1/whatsapp/disparos/selecionados", json=body).status_code == 409
        assert client.get("/api/v1/whatsapp/status").json()["pode_enviar_real"] is False
        post(client, "/whatsapp/fila/processar")
        assert not chamadas


def test_disparo_recusa_selecao_vazia():
    with TestClient(app) as client:
        resp = client.post("/api/v1/whatsapp/disparos/selecionados",
                           json={"idempotencia": str(uuid4()), "contatos": []})
        assert resp.status_code == 422


def test_simulacao_explicita_e_payload_meta():
    cfg = Settings(whatsapp_enabled=True, crm_disparos_ativos=True, whatsapp_access_token="fake-token",
                   whatsapp_phone_number_id="123", whatsapp_modo_simulacao=True)
    assert not whatsapp.pode_enviar_real(cfg)
    assert whatsapp.pode_enviar_real(cfg.model_copy(update={"whatsapp_modo_simulacao": False}))
    from app.models.base import MensagemWhatsApp
    mensagem = MensagemWhatsApp(telefone_destino="5594999990000", template="lembrete_revisao",
                               variaveis='{"nome":"Teste","modelo":"Fazer","ultima_revisao":"1REV","km":"1000","proxima_revisao":"2REV"}')
    data = whatsapp._payload_template(cfg, mensagem)
    assert data["type"] == "template" and data["template"]["language"]["code"] == "pt_BR"
    assert [v["text"] for v in data["template"]["components"][0]["parameters"]] == [
        "Teste", "Fazer", "1REV", "1000", "2REV",
    ]
