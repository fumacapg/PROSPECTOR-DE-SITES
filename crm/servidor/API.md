# API do CRM de prospecção

Servido por `dashboard-server.py`. Só biblioteca padrão. Todas as rotas `/api/*` (exceto `/api/health`) exigem:

```
Authorization: Bearer <CRM_API_TOKEN>
```

Sem `CRM_API_TOKEN` definido (uso local), a API fica aberta e o servidor só sobe em `127.0.0.1`.

## Variáveis de ambiente

| Variável | Padrão | Para que serve |
|---|---|---|
| `HOST` | `127.0.0.1` | Interface. Diferente de localhost exige `CRM_API_TOKEN`. |
| `PORT` | `8765` | Porta. |
| `DB_PATH` | `servidor/prospector.db` | Caminho do SQLite. No Coolify, apontar para o volume. |
| `CONFIG_PATH` | `servidor/prospector-config.json` | Config (contratante, HostGator, planos). |
| `CRM_API_TOKEN` | vazio | Token Bearer. Com ele definido, o dashboard HTML não é servido. |
| `NO_BROWSER` | vazio | Qualquer valor impede abrir o navegador ao iniciar. |

## Leads

Campos (tabela `leads`): `slug` (chave), `nome`, `nicho`, `cidade`, `nota` (número), `avaliacoes` (inteiro), `email`, `telefone`, `whatsapp`, `siteAntigo`, `motivo`, `status`, `urlNova`, `dataProposta`, `valor` (número), `obs`, `contratoStatus`, `contratoEm`, `manutencao` (número), `pago` (0/1), `docCliente`, `endCliente`, `plano`, `pagamentoManutencao`, `diaPagamento` (1–31), `valorSetupIsento` (número), `subdominio` (ex.: `cliente.exemplo.com.br`, preenchido pelo deploy na Hostinger), `previaUrl` (URL completa da prévia do site).

Campo desconhecido, número inválido ou `diaPagamento` fora de 1–31 retornam **400** com a mensagem. Nada é gravado nesse caso. Para limpar um campo, envie `null`.

| Método | Rota | Efeito | Respostas |
|---|---|---|---|
| GET | `/api/leads` | Lista. Filtros opcionais: `status`, `plano`, `contratoStatus` (exatos) e `busca` (texto em slug, nome, nicho, cidade, email, telefone, whatsapp). | 200 lista |
| GET | `/api/leads/{slug}` | Um lead. | 200, 404 |
| POST | `/api/leads` | Cria com `slug` no corpo. Se o slug já existe, **atualiza só os campos enviados**. | 201 criado, 200 atualizado, 400 |
| PUT / PATCH | `/api/leads/{slug}` | Altera só os campos enviados. Não muda o slug. | 200, 400, 404 |
| DELETE | `/api/leads/{slug}` | Apaga de forma permanente. | 200, 404 |
| GET | `/api/health` | Verificação de saúde (sem token). | 200 |
| POST | `/api/login` | Corpo `{"usuario","senha"}`. Confere com `CRM_USUARIO`/`CRM_SENHA` e devolve `{"token"}` (a chave da API) para o navegador usar como Bearer. | 200, 401, 503 |
| GET | `/api/resumo` | Financeiro (`recebido`, `aReceber`, `mrr`, `projecao12`, `fechados`), `followups` (propostas com 4 dias ou mais, com `dias` e `telefone`) e `contratos` (clientes fechados com `contratoStatus`). | 200 |

Páginas públicas, sem token e sem dados: `/`, `/dashboard.html` e `/dashboard-logica.js`. Qualquer outro arquivo da pasta responde 404.

Exemplos:

```
curl -H "Authorization: Bearer $CRM_API_TOKEN" "$CRM_URL/api/leads?status=proposta&busca=campinas"
curl -X POST -H "Authorization: Bearer $CRM_API_TOKEN" -H "Content-Type: application/json" \
     -d '{"slug":"padaria-exemplo","nome":"Padaria Exemplo","cidade":"Santos"}' "$CRM_URL/api/leads"
curl -X PATCH -H "Authorization: Bearer $CRM_API_TOKEN" -H "Content-Type: application/json" \
     -d '{"status":"contatado","obs":"ligar na terça"}' "$CRM_URL/api/leads/padaria-exemplo"
```

## Configuração

| Método | Rota | Efeito |
|---|---|---|
| GET | `/api/config` | Contratante, HostGator (sem a senha: só `senhaDefinida`) e serviço/planos. |
| PUT | `/api/config` | Atualiza contratante, HostGator (senha em branco = mantém a atual), serviço e planos. |

## Servidor MCP

`crm_mcp.py` expõe as mesmas operações como ferramentas MCP (`listar_leads`, `obter_lead`, `criar_lead`, `atualizar_lead`, `excluir_lead`) e `resumo_financeiro` (chama `GET /api/resumo`). Ele chama esta API, então precisa de `CRM_URL` e, se houver token, `CRM_API_TOKEN`.

**MCP remoto (sem Python local):** `POST /mcp` no próprio servidor, JSON-RPC 2.0 (`initialize`, `ping`, `tools/list`, `tools/call`). Usa o mesmo `Authorization: Bearer <CRM_API_TOKEN>` da API, executa as ferramentas direto no banco e responde `202` sem corpo para notificações. `GET /mcp` devolve 405. Registro no Claude Code:

```
claude mcp add --transport http crm https://crm-api.carloscarmo.com.br/mcp --header "Authorization: Bearer <CRM_API_TOKEN>"
```

Registro no Claude Code:

```
claude mcp add crm -e CRM_URL=http://127.0.0.1:8765 -e CRM_API_TOKEN=<token> -- python E:\CarlosCarmo\crm-consolidado\servidor\crm_mcp.py
```

`excluir_lead` só executa com `confirmar=true`. O Claude deve pedir confirmação ao usuário antes.

## Testes

```
cd servidor
python -m unittest -v test_crm
CRM_TEST_DB=<caminho do prospector.db> python -m unittest -v test_crm   # roda sobre uma cópia da base
node --test test_dashboard_logica.js                                    # regras do painel (dashboard-logica.js)
```

Os testes de `dashboard-logica.js` são chamados por `test_crm` quando `node` está instalado.
