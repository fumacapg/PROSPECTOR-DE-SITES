#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Prospector — servidor do CRM (SQLite + API REST + dashboard). Só biblioteca padrão.

Local:    python dashboard-server.py  -> http://127.0.0.1:8765 (sem token; dashboard aberto)
Servidor: HOST=0.0.0.0 DB_PATH=/data/prospector.db CRM_API_TOKEN=<segredo> python dashboard-server.py
  Com CRM_API_TOKEN, as rotas /api/* exigem 'Authorization: Bearer <token>' e o dashboard não é servido.
  Sem CRM_API_TOKEN, o servidor só sobe em 127.0.0.1.

Variáveis: HOST, PORT, DB_PATH, CONFIG_PATH, CRM_API_TOKEN, NO_BROWSER.
Rotas: ver servidor/API.md. Também POST /mcp (MCP via HTTP, Bearer igual à API).
"""
import datetime, hmac, json, os, sqlite3, sys, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

from crm_mcp import FERRAMENTAS, PROTOCOLO  # schemas das ferramentas MCP (só dados, sem efeitos ao importar)

PASTA = os.path.dirname(os.path.abspath(__file__))
DB = os.environ.get('DB_PATH') or os.path.join(PASTA, 'prospector.db')
CONFIG = os.environ.get('CONFIG_PATH') or os.path.join(PASTA, 'prospector-config.json')
HOST = os.environ.get('HOST', '127.0.0.1')
PORTA = int(os.environ.get('PORT', '8765'))
TOKEN = os.environ.get('CRM_API_TOKEN', '').strip()
USUARIO = os.environ.get('CRM_USUARIO', '').strip()
SENHA = os.environ.get('CRM_SENHA', '')

CAMPOS = ['slug','nome','nicho','cidade','nota','avaliacoes','email','telefone','whatsapp',
          'siteAntigo','motivo','status','urlNova','dataProposta','valor','obs',
          'contratoStatus','contratoEm','manutencao','pago','docCliente','endCliente',
          'plano','pagamentoManutencao','diaPagamento','valorSetupIsento','subdominio','previaUrl']
INTEIROS = {'avaliacoes', 'pago', 'diaPagamento'}
REAIS = {'nota', 'valor', 'manutencao', 'valorSetupIsento'}
FILTROS = ('status', 'plano', 'contratoStatus')
BUSCA = ('slug', 'nome', 'nicho', 'cidade', 'email', 'telefone', 'whatsapp')

def ler_config():
    try:
        with open(CONFIG, encoding='utf-8') as f: return json.load(f)
    except Exception: return {}

def gravar_config(cfg):
    with open(CONFIG, 'w', encoding='utf-8') as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)

def conexao():
    c = sqlite3.connect(DB)
    c.execute('''CREATE TABLE IF NOT EXISTS leads(
        slug TEXT PRIMARY KEY, nome TEXT, nicho TEXT, cidade TEXT, nota REAL, avaliacoes INTEGER,
        email TEXT, telefone TEXT, whatsapp TEXT, siteAntigo TEXT, motivo TEXT,
        status TEXT DEFAULT 'novo', urlNova TEXT, dataProposta TEXT, valor REAL, obs TEXT,
        contratoStatus TEXT DEFAULT 'pendente', contratoEm TEXT, manutencao REAL, pago INTEGER DEFAULT 0,
        atualizado TEXT DEFAULT (datetime('now','localtime')))''')
    for col, tipo in [('contratoStatus',"TEXT DEFAULT 'pendente'"),('contratoEm','TEXT'),('manutencao','REAL'),('pago','INTEGER DEFAULT 0'),('docCliente','TEXT'),('endCliente','TEXT'),
                       ('plano','TEXT'),('pagamentoManutencao','TEXT'),('diaPagamento','INTEGER'),('valorSetupIsento','REAL'),
                       ('subdominio','TEXT'),('previaUrl','TEXT')]:
        try: c.execute('ALTER TABLE leads ADD COLUMN %s %s' % (col, tipo))
        except sqlite3.OperationalError: pass
    return c

def importar_snapshot():
    """Primeira execução sem banco: importa os leads embutidos no dashboard.html."""
    try:
        html = open(os.path.join(PASTA, 'dashboard.html'), encoding='utf-8').read()
        ini = html.index('<script id="dados" type="application/json">') + len('<script id="dados" type="application/json">')
        fim = html.index('</script>', ini)
        dados = json.loads(html[ini:fim])
        c = conexao()
        for l in dados.get('leads', []):
            c.execute('INSERT OR IGNORE INTO leads (%s) VALUES (%s)' % (','.join(CAMPOS), ','.join('?'*len(CAMPOS))),
                      [l.get(k) for k in CAMPOS])
        c.commit(); c.close()
        print('Snapshot importado do dashboard.html para o banco')
    except Exception as e:
        print('(sem snapshot para importar: %s)' % e)

def normalizar(campos):
    """Valida e converte campos recebidos. Campo desconhecido é erro (evita typo gravar nada em silêncio)."""
    desconhecidos = sorted(k for k in campos if k not in CAMPOS)
    if desconhecidos:
        raise ValueError('campos desconhecidos: ' + ', '.join(desconhecidos))
    out = {}
    for k, v in campos.items():
        if k == 'slug':
            continue
        if v is None or (isinstance(v, str) and not v.strip()):
            out[k] = None
        elif k in INTEIROS or k in REAIS:
            out[k] = _numero(k, v)
        elif isinstance(v, (dict, list)):
            raise ValueError('valor inválido para %s: use texto ou número' % k)
        else:
            out[k] = v if isinstance(v, str) else str(v)
    if out.get('diaPagamento') is not None and not 1 <= out['diaPagamento'] <= 31:
        raise ValueError('diaPagamento deve estar entre 1 e 31')
    return out

def _numero(k, v):
    try:
        if isinstance(v, str): v = v.strip().replace(',', '.')
        n = float(v)
        if k in INTEIROS:
            if n != int(n): raise ValueError
            return int(n)
        return n
    except (TypeError, ValueError, OverflowError):
        raise ValueError('valor inválido para %s: %r' % (k, v))

def existe(c, slug):
    return c.execute('SELECT 1 FROM leads WHERE slug=?', (slug,)).fetchone() is not None

def atualizar_campos(c, slug, campos):
    if not campos: return
    sets = ', '.join('%s=?' % k for k in campos)
    c.execute("UPDATE leads SET %s, atualizado=datetime('now','localtime') WHERE slug=?" % sets,
              list(campos.values()) + [slug])

def listar(qs):
    where, params = [], []
    for campo in FILTROS:
        if qs.get(campo):
            where.append('%s=?' % campo); params.append(qs[campo][0])
    if qs.get('busca'):
        termo = '%' + qs['busca'][0] + '%'
        where.append('(' + ' OR '.join('%s LIKE ?' % c for c in BUSCA) + ')')
        params += [termo] * len(BUSCA)
    sql = 'SELECT * FROM leads' + (' WHERE ' + ' AND '.join(where) if where else '') + ' ORDER BY nome COLLATE NOCASE'
    c = conexao(); c.row_factory = sqlite3.Row
    try: return [dict(r) for r in c.execute(sql, params).fetchall()]
    finally: c.close()

FOLLOWUP_DIAS = 4

def _num(v):
    try: return float(v or 0)
    except (TypeError, ValueError): return 0.0

def _dias(iso, hoje):
    """Dias corridos desde uma data AAAA-MM-DD; 0 se vazia ou inválida."""
    if not iso: return 0
    try: d = datetime.date.fromisoformat(str(iso)[:10])
    except ValueError: return 0
    return (hoje - d).days

def resumo_financeiro(leads, hoje=None):
    """Financeiro, follow-ups e contratos. Mesmas regras de dashboard-logica.js."""
    hoje = hoje or datetime.date.today()
    fechados = [l for l in leads if l.get('status') == 'fechado']
    recebido = sum(_num(l.get('valor')) for l in fechados if l.get('pago'))
    a_receber = sum(_num(l.get('valor')) for l in fechados if not l.get('pago'))
    mrr = sum(_num(l.get('manutencao')) for l in fechados)
    followups = [
        {'slug': l['slug'], 'nome': l.get('nome'), 'dias': _dias(l.get('dataProposta'), hoje),
         'telefone': l.get('telefone') or l.get('whatsapp')}
        for l in leads
        if l.get('status') == 'proposta' and _dias(l.get('dataProposta'), hoje) >= FOLLOWUP_DIAS
    ]
    return {
        'financeiro': {'recebido': recebido, 'aReceber': a_receber, 'mrr': mrr,
                       'projecao12': recebido + a_receber + mrr * 12, 'fechados': len(fechados)},
        'followups': followups,
        'contratos': [{'slug': l['slug'], 'nome': l.get('nome'),
                       'contratoStatus': l.get('contratoStatus') or 'pendente'} for l in fechados],
    }

def config_publica():
    cfg = ler_config()
    hg = dict(cfg.get('hostgator', {}))
    hg['senhaDefinida'] = bool(hg.get('senha'))
    hg.pop('senha', None)  # a senha NUNCA sai do arquivo
    return {'contratante': cfg.get('contratante', {}), 'hostgator': hg, 'servico': cfg.get('servico', {})}

def atualizar_config(corpo):
    cfg = ler_config()
    if 'contratante' in corpo or 'hostgator' in corpo or 'servico' in corpo:
        if 'contratante' in corpo:
            ct = cfg.get('contratante', {})
            ct.update({k: v for k, v in corpo['contratante'].items() if isinstance(v, str)})
            cfg['contratante'] = ct
        if 'hostgator' in corpo:
            hg = cfg.get('hostgator', {})
            for k, v in corpo['hostgator'].items():
                if not isinstance(v, str): continue
                if k == 'senha' and v == '': continue  # em branco = mantém a atual
                hg[k] = v
            cfg['hostgator'] = hg
        if 'servico' in corpo and isinstance(corpo['servico'], dict):
            sv = cfg.get('servico', {})
            body = corpo['servico']
            if 'prazoEntregaDias' in body:
                try: sv['prazoEntregaDias'] = int(body['prazoEntregaDias'])
                except (TypeError, ValueError): pass
            if 'planos' in body and isinstance(body['planos'], dict):
                planos = sv.get('planos', {})
                for k, v in body['planos'].items():
                    if not isinstance(v, dict): continue
                    p = planos.get(k, {})
                    if isinstance(v.get('nome'), str): p['nome'] = v['nome']
                    for campo in ('valorSetup', 'manutencaoMensal', 'manutencaoAnual'):
                        if campo in v:
                            try: p[campo] = float(v[campo])
                            except (TypeError, ValueError): pass
                    if 'descontoSetupNoAnual' in v: p['descontoSetupNoAnual'] = bool(v['descontoSetupNoAnual'])
                    planos[k] = p
                sv['planos'] = planos
            cfg['servico'] = sv
    else:  # compatibilidade: corpo plano = contratante
        ct = cfg.get('contratante', {})
        ct.update({k: v for k, v in corpo.items() if isinstance(v, str)})
        cfg['contratante'] = ct
    gravar_config(cfg)

def op_obter(slug):
    c = conexao(); c.row_factory = sqlite3.Row
    try: r = c.execute('SELECT * FROM leads WHERE slug=?', (slug,)).fetchone()
    finally: c.close()
    if r is None: return 404, {'erro': 'lead não encontrado', 'slug': slug}
    return 200, dict(r)

def op_criar(corpo):
    slug = corpo.get('slug')
    if not isinstance(slug, str) or not slug.strip():
        raise ValueError('slug obrigatório (texto)')
    slug = slug.strip()
    campos = normalizar(corpo)
    c = conexao()
    try:
        if existe(c, slug):  # upsert: atualiza só os campos enviados, sem zerar o resto
            atualizar_campos(c, slug, campos); c.commit()
            return 200, {'ok': True, 'slug': slug, 'criado': False}
        cols = ['slug'] + list(campos)
        c.execute('INSERT INTO leads (%s) VALUES (%s)' % (','.join(cols), ','.join('?' * len(cols))),
                  [slug] + list(campos.values()))
        c.commit()
    finally: c.close()
    return 201, {'ok': True, 'slug': slug, 'criado': True}

def op_atualizar(slug, corpo):
    if 'slug' in corpo and str(corpo['slug']) != slug:
        raise ValueError('o slug não muda por esta rota')
    campos = normalizar(corpo)
    c = conexao()
    try:
        if not existe(c, slug):
            return 404, {'erro': 'lead não encontrado', 'slug': slug}
        atualizar_campos(c, slug, campos); c.commit()
    finally: c.close()
    return 200, {'ok': True, 'slug': slug}

def op_excluir(slug):
    c = conexao()
    try:
        if not existe(c, slug):
            return 404, {'erro': 'lead não encontrado', 'slug': slug}
        c.execute('DELETE FROM leads WHERE slug=?', (slug,)); c.commit()
    finally: c.close()
    return 200, {'ok': True, 'slug': slug}

# --- MCP (Streamable HTTP, JSON-RPC em POST /mcp) -------------------------------------------
# Mesmas ferramentas do crm_mcp.py, mas executadas direto no banco (sem HTTP interno).

def _slug_arg(args):
    slug = args.get('slug')
    if not isinstance(slug, str) or not slug.strip():
        raise ValueError('slug obrigatório')
    return slug.strip()

def _campos_arg(args):
    campos = args.get('campos')
    if not isinstance(campos, dict) or not campos:
        raise ValueError('campos obrigatório: objeto com pelo menos um campo')
    return campos

def mcp_chamar(nome, args):
    """Retorna (status, dados). Erros de regra sobem como ValueError."""
    if nome == 'listar_leads':
        qs = {k: [args[k]] for k in ('status', 'plano', 'contratoStatus', 'busca') if args.get(k)}
        return 200, listar(qs)
    if nome == 'obter_lead':
        return op_obter(_slug_arg(args))
    if nome == 'criar_lead':
        corpo = dict(args.get('campos') or {})
        corpo['slug'] = _slug_arg(args)
        return op_criar(corpo)
    if nome == 'atualizar_lead':
        return op_atualizar(_slug_arg(args), _campos_arg(args))
    if nome == 'resumo_financeiro':
        return 200, resumo_financeiro(listar({}))
    if nome == 'excluir_lead':
        if args.get('confirmar') is not True:
            raise ValueError('exclusão recusada: envie confirmar=true somente após confirmação do usuário')
        return op_excluir(_slug_arg(args))
    raise ValueError('ferramenta desconhecida: %s' % nome)

def mcp_tool_call(params):
    try:
        status, dados = mcp_chamar(params.get('name'), params.get('arguments') or {})
        erro = status >= 400
    except ValueError as e:
        dados, erro = {'erro': str(e)}, True
    texto = json.dumps(dados, ensure_ascii=False, indent=2, default=str)
    return {'content': [{'type': 'text', 'text': texto}], 'isError': erro}

def mcp_tratar(metodo, params):
    """Campo 'result' da resposta JSON-RPC; LookupError para método desconhecido."""
    if metodo == 'initialize':
        return {'protocolVersion': PROTOCOLO, 'capabilities': {'tools': {}},
                'serverInfo': {'name': 'crm-prospector', 'version': '1.0.0'}}
    if metodo == 'ping':
        return {}
    if metodo == 'tools/list':
        return {'tools': FERRAMENTAS}
    if metodo == 'tools/call':
        return mcp_tool_call(params)
    raise LookupError('método não suportado: %s' % metodo)

class App(BaseHTTPRequestHandler):
    server_version = 'ProspectorCRM/3'

    def log_message(self, *a): pass

    def do_GET(self):    self._despachar('GET')
    def do_POST(self):   self._despachar('POST')
    def do_PUT(self):    self._despachar('PUT')
    def do_PATCH(self):  self._despachar('PATCH')
    def do_DELETE(self): self._despachar('DELETE')

    def _json(self, code, obj):
        corpo = json.dumps(obj, ensure_ascii=False).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(corpo)))
        self.end_headers(); self.wfile.write(corpo)

    def _autorizado(self):
        if not TOKEN: return True
        recebido = self.headers.get('Authorization', '')
        return hmac.compare_digest(recebido.encode('utf-8'), ('Bearer ' + TOKEN).encode('utf-8'))

    def _corpo(self):
        n = int(self.headers.get('Content-Length') or 0)
        if n > 2_000_000: raise ValueError('corpo grande demais')
        if n == 0: return {}
        try: dados = json.loads(self.rfile.read(n).decode('utf-8'))
        except (UnicodeDecodeError, json.JSONDecodeError): raise ValueError('JSON inválido no corpo')
        if not isinstance(dados, dict): raise ValueError('o corpo precisa ser um objeto JSON')
        return dados

    def _despachar(self, metodo):
        try:
            url = urlsplit(self.path)
            partes = [unquote(p) for p in url.path.split('/') if p]
            qs = parse_qs(url.query)
            if partes == ['api', 'health'] and metodo == 'GET':
                return self._json(200, {'ok': True})
            if partes == ['api', 'login'] and metodo == 'POST':
                return self._login(self._corpo())
            if partes == ['mcp']:
                if metodo != 'POST': return self._json(405, {'erro': 'use POST em /mcp'})
                if not self._autorizado(): return self._json(401, {'erro': 'token ausente ou inválido'})
                return self._mcp(self._corpo())
            if partes[:1] != ['api']:
                # Arquivos da pasta NUNCA são servidos (banco e config têm dados pessoais e senha).
                # Só a página do dashboard (sem dados) é pública. Os dados vêm da API com o token,
                # que o usuário digita no navegador.
                if metodo == 'GET' and partes in ([], ['dashboard.html'], ['dashboard-logica.js']):
                    return self._publico(partes)
                return self._json(404, {'erro': 'rota'})
            if not self._autorizado():
                return self._json(401, {'erro': 'token ausente ou inválido'})
            return self._api(metodo, partes, qs)
        except ValueError as e:
            return self._json(400, {'erro': str(e)})
        except sqlite3.Error as e:
            return self._json(500, {'erro': 'banco: %s' % e})

    def _login(self, dados):
        # Usuário e senha ficam nas variáveis CRM_USUARIO e CRM_SENHA. Sem elas, o login fica desligado.
        if not (USUARIO and SENHA and TOKEN):
            return self._json(503, {'erro': 'login não configurado no servidor'})
        usuario = str(dados.get('usuario', '')).encode('utf-8')
        senha = str(dados.get('senha', '')).encode('utf-8')
        # Sem 'and' curto-circuito: as duas comparações sempre rodam.
        ok = hmac.compare_digest(usuario, USUARIO.encode('utf-8')) & hmac.compare_digest(senha, SENHA.encode('utf-8'))
        if not ok:
            return self._json(401, {'erro': 'usuário ou senha inválidos'})
        return self._json(200, {'token': TOKEN})

    def _mcp(self, msg):
        if not isinstance(msg, dict) or not isinstance(msg.get('method'), str):
            return self._json(400, {'jsonrpc': '2.0', 'id': None,
                                    'error': {'code': -32600, 'message': 'requisição JSON-RPC inválida'}})
        if 'id' not in msg:  # notificação (ex.: notifications/initialized): sem corpo na resposta
            self.send_response(202); self.send_header('Content-Length', '0'); self.end_headers()
            return
        try:
            resultado = mcp_tratar(msg['method'], msg.get('params') or {})
        except LookupError as e:
            return self._json(200, {'jsonrpc': '2.0', 'id': msg['id'],
                                    'error': {'code': -32601, 'message': str(e)}})
        return self._json(200, {'jsonrpc': '2.0', 'id': msg['id'], 'result': resultado})

    def _publico(self, partes):
        # Só estes dois arquivos são públicos: página e regras de cálculo (sem dados).
        if partes == ['dashboard-logica.js']:
            nome, tipo = 'dashboard-logica.js', 'application/javascript; charset=utf-8'
        else:
            nome, tipo = 'dashboard.html', 'text/html; charset=utf-8'
        caminho = os.path.join(PASTA, nome)
        if not os.path.exists(caminho):
            return self._json(404, {'erro': nome + ' não está nesta pasta'})
        with open(caminho, 'rb') as f: corpo = f.read()
        self.send_response(200)
        self.send_header('Content-Type', tipo)
        self.send_header('Content-Length', str(len(corpo)))
        self.end_headers(); self.wfile.write(corpo)

    def _api(self, m, partes, qs):
        if partes == ['api', 'config']:
            if m == 'GET': return self._json(200, config_publica())
            if m == 'PUT':
                atualizar_config(self._corpo()); return self._json(200, {'ok': True})
        elif partes == ['api', 'resumo'] and m == 'GET':
            return self._json(200, resumo_financeiro(listar({})))
        elif partes == ['api', 'leads']:
            if m == 'GET': return self._json(200, listar(qs))
            if m == 'POST': return self._criar(self._corpo())
        elif len(partes) == 3 and partes[1] == 'leads':
            slug = partes[2]
            if m == 'GET': return self._obter(slug)
            if m in ('PUT', 'PATCH'): return self._atualizar(slug, self._corpo())
            if m == 'DELETE': return self._excluir(slug)
        return self._json(404, {'erro': 'rota'})

    def _obter(self, slug):
        return self._json(*op_obter(slug))

    def _criar(self, corpo):
        return self._json(*op_criar(corpo))

    def _atualizar(self, slug, corpo):
        return self._json(*op_atualizar(slug, corpo))

    def _excluir(self, slug):
        return self._json(*op_excluir(slug))

def criar_servidor(host=None, porta=None):
    """Usado pelo __main__ e pelos testes."""
    return ThreadingHTTPServer((host if host is not None else HOST, PORTA if porta is None else porta), App)

if __name__ == '__main__':
    if not TOKEN and HOST not in ('127.0.0.1', 'localhost', '::1'):
        sys.exit('Recusado: HOST=%s exige CRM_API_TOKEN. Defina o token ou use HOST=127.0.0.1.' % HOST)
    os.makedirs(os.path.dirname(os.path.abspath(DB)), exist_ok=True)
    novo = not os.path.exists(DB)
    conexao().close()
    if novo: importar_snapshot()
    print('Prospector rodando em http://%s:%d%s  (Ctrl+C para parar)' % (HOST, PORTA, ' — com token' if TOKEN else ''))
    if not TOKEN and not os.environ.get('NO_BROWSER'):
        try: webbrowser.open('http://127.0.0.1:%d' % PORTA)
        except Exception: pass
    try: criar_servidor().serve_forever()
    except KeyboardInterrupt: print('\nEncerrado.')
