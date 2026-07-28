---
name: contrato-servico
description: Esta skill deve ser usada ao gerar contratos de prestação de serviço para clientes fechados — criação/redesign de site, publicação e manutenção. Acione quando o usuário disser "contrato", "gerar contrato", "formalizar", "cliente fechou", "enviar contrato" ou rodar /contrato.
---

# Contrato de prestação de serviço

Gerar a minuta do contrato do serviço fechado (redesign + publicação de página, com manutenção opcional), pronta pra virar PDF e ir por e-mail.

## Fonte dos dados (nesta ordem)

1. **Banco (`prospector.db`)**: nome do cliente, cidade, URL publicada (`urlNova`), site anterior (`siteAntigo`), plano (`plano`), forma de pagamento da manutenção (`pagamentoManutencao`), dia de pagamento (`diaPagamento`).
2. **Config (`prospector-config.json`)**: dados do PRESTADOR — nome, CPF/CNPJ, endereço, cidade/UF (campo `contratante`; se não existir, colete do usuário UMA vez e salve); planos e prazo padrão (campo `servico`, ver skill `dashboard-leads`).
3. **Usuário** (ele pergunta ao cliente): CPF/CNPJ e endereço do CONTRATANTE. Se `plano`, `pagamentoManutencao` ou `diaPagamento` ainda não estiverem no banco, pergunte agora (junto com CPF/CNPJ e endereço — mesma etapa) e salve no banco antes de gerar o contrato: qual plano (liste os nomes de `servico.planos`), manutenção mensal ou anual, e o dia do mês (1-31) em que a mensalidade deve cair.

## Cálculo das cláusulas variáveis

Compute estes valores ANTES de preencher o template (mesma lógica pro HTML e pro `dados.json` do docx — os dois usam as mesmas chaves computadas aqui, não recalcule cada um do seu jeito):

- **`TEXTO_OBJETO`** (Cláusula 1ª): se `siteAntigo` do lead estiver preenchido → "a criação de nova versão da página na internet do CONTRATANTE ({{siteAntigo real do lead}})". Se `siteAntigo` estiver vazio (cliente nunca teve site) → "a criação do site do CONTRATANTE, incluindo a contratação de domínio próprio, conforme disponibilidade". **Nunca reutilize a URL nova/redesenhada aqui** — é sempre o site ANTIGO do cliente (ou a ausência dele).
- **`TEXTO_PUBLICACAO`** (Cláusula 1ª): se `urlNova` do lead já estiver definida → "publicação da página no endereço {{urlNova}}". Se ainda não houver domínio definido → "publicação da página no endereço que será disponibilizado conforme o domínio contratado no curso do desenvolvimento".
- **`NOME_PLANO`, `VALOR`, `VALOR_EXTENSO`, `FORMA_PAGAMENTO`** (Cláusula 2ª): busque o plano do lead em `servico.planos`. Se `pagamentoManutencao=='anual'` E o plano tiver `descontoSetupNoAnual=true` → `VALOR=0`, `VALOR_EXTENSO="zero reais"`, `FORMA_PAGAMENTO="isento de cobrança pela implementação, em razão da contratação do serviço de manutenção mensal no formato de pacote anual, descrito na Cláusula {{N_MANUTENCAO}}ª"` — e grave `valorSetupIsento = plano.valorSetup` no banco (é o valor "cheio" que a Cláusula de rescisão vai cobrar se cancelar cedo). Caso contrário → `VALOR=plano.valorSetup`, `FORMA_PAGAMENTO` descreve o meio combinado com o usuário (ex.: "à vista via Pix, no ato da assinatura deste contrato").
- **`PRAZO_ENTREGA`** (Cláusula 3ª): SEMPRE `servico.prazoEntregaDias` (padrão 30) por extenso — ex.: "30 (trinta) dias". Não zere o prazo mesmo que a página já esteja publicada na data do contrato; é uma cláusula de garantia contratual, não uma descrição literal do que já aconteceu.
- **Cláusula 4ª (manutenção)**, se contratada: `TEXTO_MANUTENCAO_FORMATO` e `TEXTO_RENOVACAO` variam conforme `pagamentoManutencao` (mensal vs. pacote anual parcelado em 12x — ver comentário no fim de `contrato-template.html` pro texto exato). `VIGENCIA_MANUTENCAO` = primeira data com dia-do-mês igual a `diaPagamento` estritamente APÓS a data de assinatura (ex.: dia 17, assinado 19/08 → vigência 17/09; assinado 10/08 → vigência 17/08). Calcule essa data você mesmo a cada contrato.
- **`TEXTO_RESCISAO_EXTRA`** (cláusula de rescisão): `""` por padrão. Se o setup foi isento (ver acima), preencha com a frase do comentário em `contrato-template.html`, citando `NOME_PLANO` e `valorSetupIsento`.

## Geração

- Template: `references/contrato-template.html` — arquivo único com CSS A4 de impressão. Substituir todos os `{{PLACEHOLDERS}}`; conferir que nenhum sobrou (busca por `{{`).
- Salvar em `sites/[slug]/contrato-[slug].html`. PDF: abrir no navegador → Ctrl+P → Salvar como PDF (informe isso ao usuário).
- Cláusulas parametrizáveis: manutenção mensal (incluir só se contratada) e parcelamento (texto muda conforme forma de pagamento).

## DOCX travado (o arquivo que vai pro cliente)

Script pronto: `references/gerar-docx.py` (requer `python-docx`). Recebe `dados.json` (mesmas chaves do template HTML + `MANUTENCAO: true/false` e `VALOR_MANUTENCAO`) e gera o .docx com proteção `readOnly` + regiões editáveis (`permStart/permEnd`, grupo everyone) nos pontos do cliente: CPF/CNPJ e endereço quando vierem como "(preencher)", data e assinatura — destacados em amarelo. Limitação honesta (avise o usuário 1 vez): a proteção do Word é dissuasória, guia o preenchimento mas não impede quem quiser desativá-la; para validade forte, assinatura eletrônica (gov.br, Autentique).

## E-mail de envio (rascunho no Gmail)

Assunto: `Contrato de prestação de serviço — nova página [Nome do negócio]`. Corpo (adaptar à voz do usuário): agradecer a confiança, resumir em 2 linhas o combinado (escopo + valor + prazo), pedir que leia a minuta anexa e responda com um "de acordo" (ou assine digitalmente, se o usuário usar alguma ferramenta), e fechar com a assinatura do config. Instruir o usuário a ANEXAR o PDF exportado antes de enviar.

## Limites

- SEMPRE manter o aviso do rodapé: minuta base, recomenda-se revisão por advogado.
- Não prometer validade jurídica nem substituir assinatura formal; se o usuário pedir assinatura eletrônica, sugerir que suba o PDF na ferramenta dele (gov.br, Autentique etc.).
- Nunca inventar cláusula financeira: tudo vem do `servico` do config, do banco ou do usuário — nunca um plano, valor ou prazo que não esteja em nenhum dos três.
