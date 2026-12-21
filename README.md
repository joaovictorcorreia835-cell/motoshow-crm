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

### Disparo por seleção (modo simulado)

Em **Campanhas → Ver público elegível**, marque os itens e clique em **Disparar selecionados**. A seleção começa vazia. O servidor revalida telefone, autorização de WhatsApp e período, processa somente os pares de cliente e moto do lote e registra o resultado na fila. Repetir a mesma requisição com a mesma chave devolve o resultado anterior. A simulação usa o modelo padrão do servidor, não o texto editável da prévia.

A integração existente usa o [WhatsApp Cloud API da Meta](https://developers.facebook.com/documentation/business-messaging/whatsapp/overview/). A configuração deve ficar no servidor (nunca no navegador, Git ou chat): `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_BUSINESS_ACCOUNT_ID`, `WHATSAPP_API_VERSION`, `WHATSAPP_TEMPLATE_LEMBRETE` e `WHATSAPP_TEMPLATE_LANGUAGE`. O template aprovado deve corresponder à ordem e à quantidade de variáveis da integração.

**Credenciais por si só não disparam mensagens.** Mantenha `CRM_DISPAROS_ATIVOS=false`, `WHATSAPP_ENABLED=false` e `WHATSAPP_MODO_SIMULACAO=true`. As rotas de processamento forçam a simulação inclusive na presença de credenciais. Antes de liberar tráfego real, integrar autenticação e autorização de operador por unidade (inclusive nos cadastros e no opt-in), configurar a validação de assinatura do webhook, e homologar um template aprovado e um número de teste. Não usar a fila global para iniciar o disparo de uma seleção.
