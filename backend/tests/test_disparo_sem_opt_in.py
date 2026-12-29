"""Disparo selecionado com ignorar_opt_in (lote explícito e auditável).

Decisão do dono da loja: primeiro disparo para a base própria mesmo sem
opt-in registrado. O caminho NÃO pode: marcar opt-in em ninguém, enviar
para quem tem opt-out, nem mudar o comportamento padrão (sem a flag,
opt-in continua obrigatório).
"""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import app
from app.services import whatsapp


def post(client, path, **payload):
    resposta = client.post("/api/v1" + path, json=payload)
    assert resposta.status_code in (200, 201), resposta.text
    return resposta.json()


def cliente_sem_opt_in(client, sufixo, com_telefone2=True):
    dados = {"nome": f"Sem OptIn {sufixo}", "telefone": f"559498888{int(sufixo):04d}"}
    if com_telefone2:
        dados["telefone2"] = f"559499999{int(sufixo):04d}"
    return post(client, "/clientes", **dados)["id"]


def moto_recente(client, cliente_id, chassi, dias=190):
    m = post(client, "/motocicletas", cliente_id=cliente_id, chassi=chassi, modelo="Fazer")
    post(client, "/passagens", cliente_id=cliente_id, motocicleta_id=m["id"],
         data_passagem=(datetime.now(timezone.utc) - timedelta(days=dias)).isoformat(),
         tipo_servico="1REV", km=1000)
    return {"cliente_id": cliente_id, "motocicleta_id": m["id"]}


def test_sem_flag_cliente_sem_opt_in_continua_inelegivel():
    with TestClient(app) as client:
        alvo = moto_recente(client, cliente_sem_opt_in(client, "11"), "SEMOPTIN000000011")
        resultado = post(client, "/whatsapp/disparos/selecionados",
                         idempotencia=str(uuid4()), contatos=[alvo])
        assert resultado["inelegiveis"] == 1
        assert resultado["sem_opt_in"] == 0
        assert resultado["simuladas"] == 0 and resultado["enviadas"] == 0
        fila = client.get("/api/v1/whatsapp/fila").json()["itens"]
        assert all(m["cliente_id"] != alvo["cliente_id"] for m in fila)


def test_com_flag_sem_opt_in_entra_e_opt_in_permanece_false():
    with TestClient(app) as client:
        cliente_id = cliente_sem_opt_in(client, "12")
        alvo = moto_recente(client, cliente_id, "SEMOPTIN000000012")
        resultado = post(client, "/whatsapp/disparos/selecionados",
                         idempotencia=str(uuid4()), contatos=[alvo],
                         ignorar_opt_in=True)
        # Ambiente de teste = simulação: entra na fila e é processada.
        assert resultado["inelegiveis"] == 0
        assert resultado["sem_opt_in"] == 1
        assert resultado["simuladas"] == 1 and resultado["falhas"] == 0
        fila = client.get("/api/v1/whatsapp/fila").json()["itens"]
        msgs = [m for m in fila if m["cliente_id"] == cliente_id]
        assert len(msgs) == 1 and msgs[0]["status"] == "SIMULADA"
        # Marcador de origem do lote gravado nas variáveis da mensagem.
        assert msgs[0]["variaveis"].get("sem_opt_in") is True
        # O destino é o telefone2 (regra do chamamento).
        assert msgs[0]["telefone_destino"] == "5594999990012"
        # NADA de opt-in falso: o fluxo normal (lembretes) segue vendo o
        # cliente como inelegível, provando que whatsapp_opt_in segue False.
        normal = post(client, "/whatsapp/lembretes", cliente_ids=[cliente_id])
        assert normal["elegiveis"] == 0 and normal["criadas"] == 0


def test_com_flag_opt_out_nunca_entra():
    with TestClient(app) as client:
        cliente_id = cliente_sem_opt_in(client, "13")
        post(client, f"/clientes/{cliente_id}/whatsapp-optin")
        post(client, f"/clientes/{cliente_id}/whatsapp-optout", motivo="teste")
        alvo = moto_recente(client, cliente_id, "SEMOPTIN000000013")
        resultado = post(client, "/whatsapp/disparos/selecionados",
                         idempotencia=str(uuid4()), contatos=[alvo],
                         ignorar_opt_in=True)
        assert resultado["inelegiveis"] == 1
        assert resultado["sem_opt_in"] == 0
        assert resultado["simuladas"] == 0 and resultado["enviadas"] == 0
        fila = client.get("/api/v1/whatsapp/fila").json()["itens"]
        assert all(m["cliente_id"] != cliente_id for m in fila)


def test_processar_fila_nao_rebloqueia_mensagem_do_lote(monkeypatch):
    with TestClient(app) as client:
        cliente_id = cliente_sem_opt_in(client, "14")
        alvo = moto_recente(client, cliente_id, "SEMOPTIN000000014")
        # Segura o envio imediato do disparo: a mensagem fica AGENDADA,
        # como ficaria num lote enfileirado para processar depois.
        monkeypatch.setattr(whatsapp, "enviar", lambda db, mensagem, cfg=None: mensagem)
        resultado = post(client, "/whatsapp/disparos/selecionados",
                         idempotencia=str(uuid4()), contatos=[alvo],
                         ignorar_opt_in=True)
        assert resultado["sem_opt_in"] == 1
        monkeypatch.undo()
        resumo = post(client, "/whatsapp/fila/processar")
        assert resumo["processadas"] >= 1
        assert resumo["simuladas"] >= 1 and resumo["falhas"] == 0
        fila = client.get("/api/v1/whatsapp/fila").json()["itens"]
        msgs = [m for m in fila if m["cliente_id"] == cliente_id]
        assert len(msgs) == 1 and msgs[0]["status"] == "SIMULADA"
