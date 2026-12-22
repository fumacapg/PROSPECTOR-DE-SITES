# CRM de prospecção + gerador de contratos — inventário e plano

Status: **inventário feito, nada publicado.** Esta pasta contém só código e modelos de contrato. Banco de dados, `prospector-config.json` (CPF, telefone, espaço de senha) e PDFs de clientes ficaram de fora de propósito.

## 1. Onde está cada parte

| Peça | Origem | Estado |
|---|---|---|
| Servidor CRM (SQLite + API REST + dashboard) | `E:\Projetos\PROSPECTOR-DE-SITES\prospector-de-sites\skills\dashboard-leads\references\dashboard-server.py` (commit `0073124`, main) | Versão mais nova. Staged em `servidor/`. |
| Cópia rodando no dashboard local | `E:\Claude\ProspeccaoPliguin\dashboard-server.py` (13/07) | **Desatualizada**: não tem `servico` (planos) nem prazo configurável. |
| Banco do CRM | `E:\Claude\ProspeccaoPliguin\prospector.db` | Tem as 4 colunas novas (`plano`, `pagamentoManutencao`, `diaPagamento`, `valorSetupIsento`), mas o servidor local antigo não as conhece. Não copiado. |
| Contrato v2.1 (template HTML + gerador DOCX travado) | Plugin, `skills/contrato-servico/references/` | Staged em `contrato-plugin/`. |
| Gerador de contrato v2.0 (fonte única `contrato_texto.py` + `planos.json`) | `E:\Projetos\Sites-Clientes\asap\contrato\` | Staged em `contrato-asap-v2/`. Usa outro catálogo de planos. |
| Contrato gerado do cliente Castro e Carrasco | `E:\Claude\ProspeccaoPliguin\sites\castro-e-carrasco-advogados\` | Saída gerada, não é código. Ainda tem placeholders sem preencher (`{{PLACEHOLDERS}}`, `{{VIGENCIA_MANUTENCAO}}`, `{{TEXTO_RENOVACAO}}`, `{{TEXTO_MANUTENCAO_FORMATO}}`). |

## 2. Mudanças de contrato já feitas (o que "junta")

Commit `0df37ee` (mergeado em main via PR #6, 28/07), em 5 pontos:

1. **Cláusula 1ª (objeto):** URL do site antigo vem sempre de `siteAntigo`. Sem site antigo, o objeto vira "criação do site + domínio próprio".
2. **Cláusula 2ª (valor):** planos configuráveis em `servico.planos` (nome, setup, manutenção mensal e anual, desconto de setup no anual). Valor e isenção vêm do plano fechado.
3. **Cláusula 3ª (prazo):** `servico.prazoEntregaDias` (padrão 30), em vez de "0 dias".
4. **Cláusula 4ª (manutenção):** campo `diaPagamento` (1–31). A vigência é a primeira ocorrência desse dia após a assinatura. Texto varia entre mensal e anual parcelado.
5. **Rescisão:** se o setup saiu isento pelo plano anual, cobra o setup cheio (`valorSetupIsento`) no cancelamento antecipado.

Também do gerador v2.0 (ASAP): contrato em **uma** fonte (`contrato_texto.py`), HTML e DOCX saem do mesmo texto, e preços ficam só em `planos.json`.

## 3. Conflitos a resolver antes de unificar

1. **Três catálogos de preço diferentes.**
   - Plugin `setup.md` (padrão): Básico 497 / 97 mensal; Médio 897 / 147; Pro 1497 / 247.
   - `prospector-config.json` local: um plano só, "Presença Sem Preocupação", setup R$ 997. É esse o valor que saiu no contrato do Castro.
   - ASAP `planos.json`: Essencial Local 497 / 127 mensal; mais Profissional e Autoridade.
   - **Decisão necessária:** qual é a tabela de preços oficial?
2. **Dois modelos de entrada.** O plugin usa `prospector-config.json` com o plano por cliente. O ASAP v2.0 usa `dados.json` com `plano` e `modalidade` por contrato. Precisa escolher um.
3. **Dados de contato divergentes.** WhatsApp no config local `(13) 99149-1421`; telefone no `planos.json` do ASAP `(13) 99183-8716`. O CPF bate. Confirmar qual é o correto.
4. **Servidor local desatualizado.** Ele roda em `ProspeccaoPliguin` e não tem as mudanças de planos. Substituir pela versão do plugin antes de qualquer deploy.

## 4. Riscos do servidor atual se for publicado como está

- Não tem autenticação. Ele faz `ThreadingHTTPServer(('127.0.0.1', 8765))`, então hoje só escuta localhost. Expor na internet sem auth deixa qualquer um ler e editar o CRM, que tem dados de clientes.
- A senha do HostGator fica em texto puro no JSON de config. Em produção, isso tem que virar variável de ambiente do Coolify.
- O banco SQLite precisa de volume persistente no Coolify. Sem isso, cada deploy zera os leads.
- Não há endpoint de contrato. O gerador de contrato hoje é um script local que lê o banco. Para o MCP conseguir gerar contrato, ele precisa ser exposto como ação.

## 5. Plano proposto (não executado)

**Fase 0 — decisões (preciso de você):**
- Tabela de preços oficial (conflito 1).
- Modelo de entrada: plano por cliente no CRM ou por contrato no gerador (conflito 2).
- Telefone correto (conflito 3).

**Fase 1 — unificar código (local, sem publicar):**
- Uma pasta-fonte com o servidor do plugin + o gerador v2.0 como módulo do servidor (`/api/contratos/gerar`).
- Catálogo de planos em um só arquivo, lido pelo servidor e pelo gerador.
- Gerar DOCX e HTML a partir do mesmo texto. Regenerar o contrato Castro e conferir que não restam placeholders.
- Testes: gerar contratos de exemplo para os 3 planos, modalidade mensal e anual, com e sem site antigo, e comparar com os PDFs já assinados.

**Fase 2 — preparar para o Coolify:**
- `Dockerfile` (Python 3.13 slim, `python-docx`, porta por variável `PORT`).
- Variáveis de ambiente para segredos e URL pública.
- Autenticação: token de API (`Authorization: Bearer`) em todas as rotas. Sem isso, não sobe.
- Volume persistente para o SQLite (caminho por variável `DB_PATH`).
- Migração do `prospector.db` atual para o volume, com backup antes.

**Fase 3 — acesso por Claude:**
- Subdomínio, por exemplo `crm.carloscarmo.com.br`, apontado para o Coolify.
- Duas opções:
  - **API REST com token** + skill ou comando que chama a API. Mais simples e barato.
  - **Servidor MCP** em volta da mesma API (listar/editar leads, gerar contrato, marcar pago). Mais integrado, mais trabalho.
  - Recomendação: API primeiro, MCP em cima dela depois. Assim a API serve as duas sessões.

**Fase 4 — publicar (só com seu OK):** deploy no Coolify, migração do banco, teste de leitura e escrita pela API, depois conectar a sessão de prospecção.

## 6. O que eu não fiz

- Não publiquei nada e não mexi no Coolify.
- Não alterei o banco nem o `prospector-config.json`.
- Não unifiquei os dois geradores: isso depende das decisões da Fase 0.
- Não copiei `prospector.db`, `leads.csv`, `leads.md` nem os PDFs de cliente para esta pasta.

## 7. Acesso do Claude aos leads (feito, só local)

Implementada a Fase 3 (API primeiro, MCP em cima dela). Detalhes em `servidor/API.md`.

- `servidor/dashboard-server.py`: API REST com CRUD de leads, filtros, upsert que não apaga campos e validação (campo desconhecido = 400). Autenticação por `CRM_API_TOKEN`; com token, o servidor pode sair de `127.0.0.1`. Porta, banco e config vêm de variáveis de ambiente (`PORT`, `HOST`, `DB_PATH`, `CONFIG_PATH`).
- Correções de segurança no servidor: antes, o `SimpleHTTPRequestHandler` servia a pasta inteira, então `prospector-config.json` (senha do HostGator) e `dashboard.html` (leads embutidos) ficavam acessíveis por URL. Agora só `/api/*` responde, e o dashboard só é servido sem token.
- `servidor/crm_mcp.py`: servidor MCP em stdio (só biblioteca padrão) com `listar_leads`, `obter_lead`, `criar_lead`, `atualizar_lead` e `excluir_lead`. `excluir_lead` exige `confirmar=true`.
- `servidor/test_crm.py`: 23 testes (API, MCP, recusa de subir exposto sem token). Passam numa base vazia e sobre uma cópia da base real (218 leads).
- Teste de ponta a ponta com o servidor real numa cópia do `prospector.db`: API com e sem token, arquivos da pasta bloqueados, e o ciclo criar/atualizar/obter/excluir pelo MCP.

Atualização (2026-12-22): o dashboard (`dashboard.html`) foi reescrito no visual antigo, com Painel, Kanban, Tabela, Financeiro, Follow-up, Contratos e Configuração. Edição de status e de dados pelo modal. Login com `CRM_USUARIO`/`CRM_SENHA`. Novos campos `subdominio` e `previaUrl`, e a rota `GET /api/resumo` com a ferramenta MCP `resumo_financeiro`. Detalhes em `servidor/API.md` e no `CLAUDE.md` da raiz.

**Ainda não feito:** deploy no Coolify (com as variáveis `CRM_USUARIO` e `CRM_SENHA`), commit e push do estado atual, e a aba Sites do dashboard antigo.
