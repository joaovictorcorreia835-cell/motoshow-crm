# MOTOSHOW CRM — Inteligência Comercial de Pós-Vendas

CRM independente para operações de pós-vendas. O projeto começa em modo seguro:

- `APP_ENV=development`
- `CRM_DISPAROS_ATIVOS=false`
- `WHATSAPP_MODO_SIMULACAO=true`
- `IA_RESPOSTAS_AUTOMATICAS=false`

Nenhuma campanha cria envio automático. Integrações externas usam adaptadores e permanecem desativadas até configuração explícita.

## Início rápido

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy ..\.env.example .env
uvicorn app.main:app --reload
```

Confira `ROADMAP.md` e `PROGRESSO.md` para o escopo e o estado real do projeto.
