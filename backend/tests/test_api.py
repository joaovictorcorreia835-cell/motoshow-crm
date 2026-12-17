from fastapi.testclient import TestClient
from app.main import app


def test_health_and_safe_defaults():
    with TestClient(app) as client:
        assert client.get('/healthz').status_code == 200
        estado = client.get('/api/v1/status').json()
        assert estado['disparos_ativos'] is False
        assert estado['whatsapp_modo_simulacao'] is True


def test_campaign_is_draft_and_cannot_start():
    with TestClient(app) as client:
        response = client.post('/api/v1/campanhas', json={'nome': 'Teste seguro', 'objetivo': 'revisoes'})
        assert response.status_code == 201
        assert response.json()['status'] == 'RASCUNHO'
        assert client.post(f"/api/v1/campanhas/{response.json()['id']}/iniciar").status_code == 409


def test_jornada_cliente_moto_passagem_agendamento():
    with TestClient(app) as client:
        cliente = client.post('/api/v1/clientes', json={'nome': 'Cliente de teste', 'telefone': '5594999999999'}).json()
        moto = client.post('/api/v1/motocicletas', json={'cliente_id': cliente['id'], 'chassi': '9C2TESTE000000001', 'modelo': 'Fazer'} )
        assert moto.status_code == 201
        passagem = client.post('/api/v1/passagens', json={'cliente_id': cliente['id'], 'motocicleta_id': moto.json()['id'], 'faturamento': 250.0})
        assert passagem.status_code == 201
        agenda = client.post('/api/v1/agendamentos', json={'cliente_id': cliente['id'], 'data_hora': '2027-01-10T09:00:00', 'tipo_servico': 'Revisão'})
        assert agenda.status_code == 201
        historico = client.get(f"/api/v1/clientes/{cliente['id']}/historico").json()
        assert len(historico['motocicletas']) == 1 and len(historico['passagens']) == 1
