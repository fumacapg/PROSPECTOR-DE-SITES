# CRM consolidado — contexto para o Claude

## O que é
CRM de leads do Carlos (prospecção de sites e contratos). Python padrão + SQLite, sem dependências.
- `servidor/dashboard-server.py`: API REST (`/api/*`), páginas públicas (`/`, `/dashboard.html`, `/dashboard-logica.js`) e login (`POST /api/login`).
- `servidor/dashboard-server.py` também tem `GET /api/resumo` (financeiro, follow-ups, contratos), calculado por `resumo_financeiro()` em Python.
- `servidor/crm_mcp.py`: servidor MCP (listar, obter, criar, atualizar, excluir leads, e `resumo_financeiro`).
- `servidor/dashboard.html`: painel (Painel, Kanban, Tabela, Financeiro, Follow-up, Contratos, Configuração).
- `servidor/dashboard-logica.js`: regras do painel sem DOM (financeiro, follow-up, contratos). Testado por `test_dashboard_logica.js` (node).
- `servidor/migrar_prospector.py`: migração já feita do `prospector.db` do plugin para a API (218 leads).
- `servidor/test_crm.py`: testes Python (API, MCP, login, páginas públicas, startup). Chama o teste do Node se `node` existir.
- `servidor/API.md`: contrato da API.

## Estado (2026-12-22)
- No ar: https://crm-api.carloscarmo.com.br (app `crm-api` no Coolify, projeto CRM, painel em coolify.backoffice.carloscarmo.com.br). Volume `/data`. 218 leads.
- Último commit enviado: `8c9e8dbc912d4cf46491608c6823d16cb4028265` na branch `feat/crm-api-mcp` do repositório do plugin (`E:\Projetos\PROSPECTOR-DE-SITES`, pasta `crm/`). Não tocar na `main` (o plugin tem autoUpdate).
- Feito depois desse commit, NÃO enviado nem no ar: login com `CRM_USUARIO`/`CRM_SENHA`, dashboard no estilo antigo, edição de status, abas Financeiro/Follow-up/Contratos, `dashboard-logica.js` e seus testes, e os campos novos `subdominio` (preenchido pelo deploy na Hostinger) e `previaUrl` (prévia do site), na API e no MCP.
- Testes dessas últimas mudanças NÃO foram rodados: em 2026-12-22 o Bash estava bloqueado pelo modo automático. Antes de qualquer push, rodar em `servidor`:
  `python -m unittest test_crm` e `node --test test_dashboard_logica.js`.

## Pendências
1. Rodar os testes acima. Corrigir o que falhar.
2. Copiar os arquivos alterados de `servidor\` para `E:\Projetos\PROSPECTOR-DE-SITES\crm\servidor\` e enviar só a branch `feat/crm-api-mcp`.
3. Definir `CRM_USUARIO` e `CRM_SENHA` no Coolify (a senha é escolhida pelo Carlos; não colar no chat). Sem isso o login fica desligado.
4. Redeploy do `crm-api` no Coolify. Verificar `/api/health`, a página `/` e o login.
5. A aba "Sites" do dashboard antigo não foi portada: precisa de armazenamento dos sites, que o servidor não tem.
6. Os arquivos de contrato (.docx e folha HTML) não ficam no servidor: o Claude gera no plugin.

## Regras
- Dados de leads e a chave da API são privados. Não imprimir a chave, não gravá-la em arquivo e não colá-la no chat.
- Deploy e push só com aprovação explícita do Carlos, na sessão que ele autorizar.
- O painel antigo do plugin (`prospector-de-sites`) é referência de visual e regras. Não editar o plugin a partir daqui.

## Sequência
O Carlos vai pedir para outra sessão do Claude dar sequência a partir deste arquivo, pelas pendências acima.
