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
            "modo_simulacao": False, "selecionadas": 2, "simuladas": 0, "enviadas": 1,
            "falhas": 0, "ignoradas_duplicados": 0, "inelegiveis": 1, "sem_opt_in": 0,
        }
        fila = client.get("/api/v1/whatsapp/fila").json()["itens"]
        assert {(m["motocicleta_id"], m["status"]) for m in fila} == {
            (alvo["motocicleta_id"], "ENVIADA"), (alheio["motocicleta_id"], "AGENDADA"),
        }
        body["contatos"] = [outro_modelo]
        assert client.post("/api/v1/whatsapp/disparos/selecionados", json=body).status_code == 409
        assert client.get("/api/v1/whatsapp/status").json()["pode_enviar_real"] is True
        resumo = post(client, "/whatsapp/fila/processar")
        assert resumo["modo_simulacao"] is False and resumo["enviadas"] == 1
        assert len(chamadas) == 2


def test_disparo_sem_flags_permanece_simulado(monkeypatch):
    chamadas = []
    monkeypatch.setattr(whatsapp, "_chamar_meta", lambda *args: chamadas.append(args))
    with TestClient(app) as client:
        a = contato(client, "7")
        alvo = moto(client, a, "TESTE000000000007")
        body = dict(idempotencia=str(uuid4()), contatos=[alvo])
        resultado = post(client, "/whatsapp/disparos/selecionados", **body)
        assert resultado["modo_simulacao"] is True
        assert resultado["simuladas"] == 1 and resultado["enviadas"] == 0
        assert not chamadas
        assert client.get("/api/v1/whatsapp/status").json()["pode_enviar_real"] is False


def test_disparo_recusa_selecao_vazia():
    with TestClient(app) as client:
        resp = client.post("/api/v1/whatsapp/disparos/selecionados",
                           json={"idempotencia": str(uuid4()), "contatos": []})
        assert resp.status_code == 422


def moto_com_passagem(client, cliente, chassi, dias):
    m = post(client, "/motocicletas", cliente_id=cliente, chassi=chassi, modelo="Fazer")
    post(client, "/passagens", cliente_id=cliente, motocicleta_id=m["id"],
         data_passagem=(datetime.now(timezone.utc) - timedelta(days=dias)).isoformat(),
         tipo_servico="1REV", km=1000)
    return m["id"]


def test_disparo_so_cliente_resolve_moto_da_passagem_mais_recente():
    """Contato só com cliente_id: entra UMA vez, pela moto da passagem
    mais recente do cliente (seleção por cliente, não por par exato)."""
    with TestClient(app) as client:
        a = contato(client, "21")
        moto_antiga = moto_com_passagem(client, a, "PORCLIENTE0000001", dias=300)
        moto_recente = moto_com_passagem(client, a, "PORCLIENTE0000002", dias=190)
        resultado = post(client, "/whatsapp/disparos/selecionados",
                         idempotencia=str(uuid4()),
                         contatos=[{"cliente_id": a, "motocicleta_id": None}])
        assert resultado["selecionadas"] == 1
        assert resultado["inelegiveis"] == 0
        assert resultado["simuladas"] == 1 and resultado["enviadas"] == 0
        fila = client.get("/api/v1/whatsapp/fila").json()["itens"]
        msgs = [m for m in fila if m["cliente_id"] == a]
        assert len(msgs) == 1
        assert msgs[0]["motocicleta_id"] == moto_recente
        assert msgs[0]["motocicleta_id"] != moto_antiga


def test_disparo_moto_explicita_continua_exigindo_par_exato():
    """Com motocicleta_id informada não há resolução: o par precisa casar
    exatamente — moto cuja última passagem está fora da janela não entra,
    mesmo havendo outra moto do mesmo cliente dentro da janela."""
    with TestClient(app) as client:
        a = contato(client, "22")
        moto_na_janela = moto_com_passagem(client, a, "PORCLIENTE0000003", dias=190)
        moto_fora = moto_com_passagem(client, a, "PORCLIENTE0000004", dias=500)
        resultado = post(client, "/whatsapp/disparos/selecionados",
                         idempotencia=str(uuid4()),
                         contatos=[{"cliente_id": a, "motocicleta_id": moto_fora}])
        assert resultado["inelegiveis"] == 1
        assert resultado["simuladas"] == 0 and resultado["enviadas"] == 0
        fila = client.get("/api/v1/whatsapp/fila").json()["itens"]
        assert all(m["cliente_id"] != a for m in fila)
        # Sanidade: o par exato da moto na janela entra normalmente.
        ok = post(client, "/whatsapp/disparos/selecionados",
                  idempotencia=str(uuid4()),
                  contatos=[{"cliente_id": a, "motocicleta_id": moto_na_janela}])
        assert ok["inelegiveis"] == 0 and ok["simuladas"] == 1


def test_disparo_so_cliente_sem_passagem_continua_inelegivel():
    """Cliente sem passagem alguma: o par resolvido segue (cliente, None)
    e nada entra — não há passagem na janela para elegê-lo."""
    with TestClient(app) as client:
        a = contato(client, "23")
        resultado = post(client, "/whatsapp/disparos/selecionados",
                         idempotencia=str(uuid4()),
                         contatos=[{"cliente_id": a, "motocicleta_id": None}])
        assert resultado["inelegiveis"] == 1
        assert resultado["simuladas"] == 0 and resultado["enviadas"] == 0
        fila = client.get("/api/v1/whatsapp/fila").json()["itens"]
        assert all(m["cliente_id"] != a for m in fila)


def test_escolher_telefone_prioriza_telefone2():
    from app.models.base import Cliente
    ambos = Cliente(nome="A", telefone="(94) 98888-1111", telefone2="(94) 97777-2222")
    destino, origem, alternativo = whatsapp.escolher_telefone(ambos)
    assert (destino, origem) == ("5594977772222", "telefone2")
    assert alternativo == "5594988881111"
    so_principal = Cliente(nome="B", telefone="(94) 98888-1111", telefone2="123")
    assert whatsapp.escolher_telefone(so_principal) == ("5594988881111", "principal", None)
    so_segundo = Cliente(nome="C", telefone=None, telefone2="(94) 97777-2222")
    assert whatsapp.escolher_telefone(so_segundo) == ("5594977772222", "telefone2", None)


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
        "Teste", "Fazer",
    ]
