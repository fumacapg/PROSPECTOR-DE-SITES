#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Servidor MCP (stdio) do CRM de prospecção. Só biblioteca padrão.

Não toca no banco: chama a API REST do dashboard-server.py (ver servidor/API.md).
Variáveis:
  CRM_URL        base da API (padrão http://127.0.0.1:8765)
  CRM_API_TOKEN  token Bearer (obrigatório se o servidor tiver CRM_API_TOKEN)

Registro no Claude Code (exemplo local):
  claude mcp add crm -e CRM_URL=http://127.0.0.1:8765 -- python E:\\CarlosCarmo\\crm-consolidado\\servidor\\crm_mcp.py
"""
import json, os, sys, urllib.error, urllib.parse, urllib.request

PROTOCOLO = '2024-11-05'
BASE = os.environ.get('CRM_URL', 'http://127.0.0.1:8765').rstrip('/')
TOKEN = os.environ.get('CRM_API_TOKEN', '').strip()

CAMPOS_DESC = ('nome, nicho, cidade, nota (número), avaliacoes (inteiro), email, telefone, whatsapp, '
               'siteAntigo, motivo, status, urlNova, dataProposta, valor (número), obs, contratoStatus, '
               'contratoEm, manutencao (número), pago (0/1), docCliente, endCliente, plano, '
               'pagamentoManutencao, diaPagamento (1-31), valorSetupIsento (número), '
               'subdominio (ex.: cliente.exemplo.com.br, preenchido pelo deploy na Hostinger), '
               'previaUrl (URL completa da prévia do site)')

SCHEMA_CAMPOS = {'type': 'object', 'additionalProperties': False,
                 'description': 'Campos do lead. Campos desconhecidos são recusados. Use null para limpar. '
                                'Campos: ' + CAMPOS_DESC}

FERRAMENTAS = [
    {'name': 'listar_leads',
     'description': 'Lista leads do CRM. Filtros opcionais: status, plano e contratoStatus (exatos) e '
                    'busca (texto em slug, nome, nicho, cidade, email, telefone, whatsapp).',
     'inputSchema': {'type': 'object', 'properties': {
         'status': {'type': 'string'}, 'plano': {'type': 'string'},
         'contratoStatus': {'type': 'string'}, 'busca': {'type': 'string'}}}},
    {'name': 'obter_lead',
     'description': 'Retorna um lead completo pelo slug.',
     'inputSchema': {'type': 'object', 'properties': {'slug': {'type': 'string'}},
                     'required': ['slug']}},
    {'name': 'criar_lead',
     'description': 'Cria um lead novo. Se o slug já existir, atualiza só os campos enviados (não apaga o resto).',
     'inputSchema': {'type': 'object', 'properties': {
         'slug': {'type': 'string'}, 'campos': SCHEMA_CAMPOS}, 'required': ['slug']}},
    {'name': 'atualizar_lead',
     'description': 'Altera campos de um lead existente. Envia só o que muda.',
     'inputSchema': {'type': 'object', 'properties': {
         'slug': {'type': 'string'}, 'campos': SCHEMA_CAMPOS}, 'required': ['slug', 'campos']}},
    {'name': 'resumo_financeiro',
     'description': 'Resumo do negócio: financeiro (recebido, a receber, MRR das manutenções, projeção de 12 meses), '
                    'follow-ups (propostas paradas há 4 dias ou mais) e status dos contratos dos clientes fechados.',
     'inputSchema': {'type': 'object', 'properties': {}}},
    {'name': 'excluir_lead',
     'description': 'Apaga um lead de forma permanente. Só executa com confirmar=true, e só depois que o usuário confirmar.',
     'inputSchema': {'type': 'object', 'properties': {
         'slug': {'type': 'string'}, 'confirmar': {'type': 'boolean'}},
         'required': ['slug', 'confirmar']}},
]


class ErroFerramenta(Exception):
    pass


def chamar_api(metodo, caminho, corpo=None):
    dados = None if corpo is None else json.dumps(corpo, ensure_ascii=False).encode('utf-8')
    req = urllib.request.Request(BASE + caminho, data=dados, method=metodo)
    req.add_header('Accept', 'application/json')
    if dados is not None:
        req.add_header('Content-Type', 'application/json; charset=utf-8')
    if TOKEN:
        req.add_header('Authorization', 'Bearer ' + TOKEN)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read().decode('utf-8') or 'null')
    except urllib.error.HTTPError as e:
        try: erro = json.loads(e.read().decode('utf-8'))
        except Exception: erro = {'erro': str(e.reason)}
        return e.code, erro


def _slug(args):
    slug = args.get('slug')
    if not isinstance(slug, str) or not slug.strip():
        raise ErroFerramenta('slug obrigatório')
    return urllib.parse.quote(slug.strip(), safe='')


def _campos(args):
    campos = args.get('campos')
    if not isinstance(campos, dict) or not campos:
        raise ErroFerramenta('campos obrigatório: objeto com pelo menos um campo')
    return campos


def executar(nome, args):
    if nome == 'listar_leads':
        qs = {k: args[k] for k in ('status', 'plano', 'contratoStatus', 'busca') if args.get(k)}
        caminho = '/api/leads' + ('?' + urllib.parse.urlencode(qs) if qs else '')
        return chamar_api('GET', caminho)
    if nome == 'obter_lead':
        return chamar_api('GET', '/api/leads/' + _slug(args))
    if nome == 'criar_lead':
        slug = args.get('slug')
        if not isinstance(slug, str) or not slug.strip():
            raise ErroFerramenta('slug obrigatório')
        corpo = dict(args.get('campos') or {})
        corpo['slug'] = slug.strip()
        return chamar_api('POST', '/api/leads', corpo)
    if nome == 'atualizar_lead':
        return chamar_api('PATCH', '/api/leads/' + _slug(args), _campos(args))
    if nome == 'resumo_financeiro':
        return chamar_api('GET', '/api/resumo')
    if nome == 'excluir_lead':
        if args.get('confirmar') is not True:
            raise ErroFerramenta('exclusão recusada: envie confirmar=true somente após confirmação do usuário')
        return chamar_api('DELETE', '/api/leads/' + _slug(args))
    raise ErroFerramenta('ferramenta desconhecida: ' + str(nome))


def chamar_ferramenta(params):
    nome = params.get('name')
    args = params.get('arguments') or {}
    try:
        status, dados = executar(nome, args)
        erro = status >= 400
    except ErroFerramenta as e:
        dados, erro = {'erro': str(e)}, True
    except urllib.error.URLError as e:
        dados, erro = {'erro': 'API do CRM indisponível em %s: %s' % (BASE, e.reason)}, True
    texto = json.dumps(dados, ensure_ascii=False, indent=2)
    return {'content': [{'type': 'text', 'text': texto}], 'isError': erro}


def tratar(msg):
    """Retorna o campo 'result' da resposta; LookupError para método desconhecido."""
    metodo = msg.get('method')
    params = msg.get('params') or {}
    if metodo == 'initialize':
        return {'protocolVersion': PROTOCOLO, 'capabilities': {'tools': {}},
                'serverInfo': {'name': 'crm-prospector', 'version': '1.0.0'}}
    if metodo == 'ping':
        return {}
    if metodo == 'tools/list':
        return {'tools': FERRAMENTAS}
    if metodo == 'tools/call':
        return chamar_ferramenta(params)
    raise LookupError('método não suportado: %s' % metodo)


def responder(obj):
    sys.stdout.buffer.write((json.dumps(obj, ensure_ascii=True) + '\n').encode('ascii'))
    sys.stdout.buffer.flush()


def main():
    for linha in sys.stdin.buffer:
        linha = linha.decode('utf-8').strip()
        if not linha:
            continue
        try:
            msg = json.loads(linha)
        except json.JSONDecodeError:
            responder({'jsonrpc': '2.0', 'id': None, 'error': {'code': -32700, 'message': 'JSON inválido'}})
            continue
        if 'id' not in msg:  # notificação (ex.: notifications/initialized): não responde
            continue
        try:
            responder({'jsonrpc': '2.0', 'id': msg['id'], 'result': tratar(msg)})
        except LookupError as e:
            responder({'jsonrpc': '2.0', 'id': msg['id'], 'error': {'code': -32601, 'message': str(e)}})
        except Exception as e:  # nunca derruba o servidor por causa de uma chamada
            responder({'jsonrpc': '2.0', 'id': msg['id'], 'error': {'code': -32603, 'message': str(e)}})


if __name__ == '__main__':
    main()
