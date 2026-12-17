# Roadmap

## Fundamentos
- [x] Estrutura de monólito modular, configuração segura, saúde e prontidão.
- [x] Modelos iniciais: unidades, usuários, clientes, motocicletas, campanhas e auditoria.
- [x] APIs iniciais para unidades, clientes e campanhas em rascunho.
- [ ] Migrações Alembic e autenticação com sessão/JWT.

## Próximas fases
- [ ] Importador CSV/XLSX com prévia, validação e relatório por linha.
- [ ] Carteira 360°, motos, passagens, OS e linha do tempo.
- [ ] Segmentação e campanhas com aprovação humana.
- [ ] Agenda, oportunidades, atendimento e automações.
- [ ] Adaptadores Sances/Pós-Vendas somente leitura e WhatsApp em modo simulado.
- [ ] Workers, métricas, auditoria ampliada, frontend React e testes ponta a ponta.

## Critérios de aceitação transversais
- Dados operacionais devem ter origem registrada; campos ausentes não são estimados.
- Disparos só podem ocorrer após aprovação humana e habilitação no backend.
- Indicadores financeiros só aparecem quando há fonte conciliada.
