#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Prospector — servidor do CRM (SQLite + API REST + dashboard). Só biblioteca padrão.

Local:    python dashboard-server.py  -> http://127.0.0.1:8765 (sem token; dashboard aberto)
Servidor: HOST=0.0.0.0 DB_PATH=/data/prospector.db CRM_API_TOKEN=<segredo> python dashboard-server.py
  Com CRM_API_TOKEN, as rotas /api/* exigem 'Authorization: Bearer <token>' e o dashboard não é servido.
  Sem CRM_API_TOKEN, o servidor só sobe em 127.0.0.1.

Variáveis: HOST, PORT, DB_PATH, CONFIG_PATH, CRM_API_TOKEN, NO_BROWSER.
Rotas: ver servidor/API.md.
"""
import hmac, json, os, sqlite3, sys, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

PASTA = os.path.dirname(os.path.abspath(__file__))
DB = os.environ.get('DB_PATH') or os.path.join(PASTA, 'prospector.db')
CONFIG = os.environ.get('CONFIG_PATH') or os.path.join(PASTA, 'prospector-config.json')
HOST = os.environ.get('HOST', '127.0.0.1')
PORTA = int(os.environ.get('PORT', '8765'))
TOKEN = os.environ.get('CRM_API_TOKEN', '').strip()

CAMPOS = ['slug','nome','nicho','cidade','nota','avaliacoes','email','telefone','whatsapp',
          'siteAntigo','motivo','status','urlNova','dataProposta','valor','obs',
          'contratoStatus','contratoEm','manutencao','pago','docCliente','endCliente',
          'plano','pagamentoManutencao','diaPagamento','valorSetupIsento']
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
                       ('plano','TEXT'),('pagamentoManutencao','TEXT'),('diaPagamento','INTEGER'),('valorSetupIsento','REAL')]:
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
            if partes[:1] != ['api']:
                # Arquivos da pasta NUNCA são servidos (banco e config têm dados pessoais e senha).
                # Só a página do dashboard (sem dados) é pública. Os dados vêm da API com o token,
                # que o usuário digita no navegador.
                if metodo == 'GET' and partes in ([], ['dashboard.html']):
                    return self._dashboard()
                return self._json(404, {'erro': 'rota'})
            if not self._autorizado():
                return self._json(401, {'erro': 'token ausente ou inválido'})
            return self._api(metodo, partes, qs)
        except ValueError as e:
            return self._json(400, {'erro': str(e)})
        except sqlite3.Error as e:
            return self._json(500, {'erro': 'banco: %s' % e})

    def _dashboard(self):
        caminho = os.path.join(PASTA, 'dashboard.html')
        if not os.path.exists(caminho):
            return self._json(404, {'erro': 'dashboard.html não está nesta pasta'})
        with open(caminho, 'rb') as f: corpo = f.read()
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(corpo)))
        self.end_headers(); self.wfile.write(corpo)

    def _api(self, m, partes, qs):
        if partes == ['api', 'config']:
            if m == 'GET': return self._json(200, config_publica())
            if m == 'PUT':
                atualizar_config(self._corpo()); return self._json(200, {'ok': True})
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
        c = conexao(); c.row_factory = sqlite3.Row
        try: r = c.execute('SELECT * FROM leads WHERE slug=?', (slug,)).fetchone()
        finally: c.close()
        if r is None: return self._json(404, {'erro': 'lead não encontrado', 'slug': slug})
        return self._json(200, dict(r))

    def _criar(self, corpo):
        slug = corpo.get('slug')
        if not isinstance(slug, str) or not slug.strip():
            raise ValueError('slug obrigatório (texto)')
        slug = slug.strip()
        campos = normalizar(corpo)
        c = conexao()
        try:
            if existe(c, slug):  # upsert: atualiza só os campos enviados, sem zerar o resto
                atualizar_campos(c, slug, campos); c.commit()
                return self._json(200, {'ok': True, 'slug': slug, 'criado': False})
            cols = ['slug'] + list(campos)
            c.execute('INSERT INTO leads (%s) VALUES (%s)' % (','.join(cols), ','.join('?' * len(cols))),
                      [slug] + list(campos.values()))
            c.commit()
        finally: c.close()
        return self._json(201, {'ok': True, 'slug': slug, 'criado': True})

    def _atualizar(self, slug, corpo):
        if 'slug' in corpo and str(corpo['slug']) != slug:
            raise ValueError('o slug não muda por esta rota')
        campos = normalizar(corpo)
        c = conexao()
        try:
            if not existe(c, slug):
                return self._json(404, {'erro': 'lead não encontrado', 'slug': slug})
            atualizar_campos(c, slug, campos); c.commit()
        finally: c.close()
        return self._json(200, {'ok': True, 'slug': slug})

    def _excluir(self, slug):
        c = conexao()
        try:
            if not existe(c, slug):
                return self._json(404, {'erro': 'lead não encontrado', 'slug': slug})
            c.execute('DELETE FROM leads WHERE slug=?', (slug,)); c.commit()
        finally: c.close()
        return self._json(200, {'ok': True, 'slug': slug})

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
