#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Testes do CRM (API REST + servidor MCP). Só biblioteca padrão.

Uso, na pasta servidor:
  python -m unittest -v test_crm
  CRM_TEST_DB=E:/Claude/ProspeccaoPliguin/prospector.db python -m unittest -v test_crm
    -> roda sobre uma CÓPIA da base real (a original não é aberta para escrita).

Tudo acontece numa pasta temporária, com token e config de teste. Os leads criados
têm slug 'teste-<hex>' e a senha de teste não sai do arquivo de config de teste.
"""
import atexit, importlib.util, json, os, shutil, subprocess, sys, tempfile, threading, unittest, urllib.error, urllib.parse, urllib.request, uuid

HERE = os.path.dirname(os.path.abspath(__file__))
TMP = tempfile.mkdtemp(prefix='crm-test-')
atexit.register(shutil.rmtree, TMP, True)
TOKEN = 'token-de-teste-' + uuid.uuid4().hex
DB_TESTE = os.path.join(TMP, 'prospector.db')
CONFIG_TESTE = os.path.join(TMP, 'config-teste.json')

if os.environ.get('CRM_TEST_DB'):
    shutil.copy2(os.environ['CRM_TEST_DB'], DB_TESTE)  # cópia: a base original não é tocada

with open(CONFIG_TESTE, 'w', encoding='utf-8') as f:
    json.dump({'hostgator': {'usuario': 'u-teste', 'senha': 'SENHA-SECRETA-TESTE'},
               'contratante': {'nome': 'Contratante Teste'}}, f)

os.environ.update({'DB_PATH': DB_TESTE, 'CONFIG_PATH': CONFIG_TESTE,
                   'CRM_API_TOKEN': TOKEN, 'HOST': '127.0.0.1'})
_spec = importlib.util.spec_from_file_location('dashboard_server', os.path.join(HERE, 'dashboard-server.py'))
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)

SRV = dash.criar_servidor('127.0.0.1', 0)  # porta livre
BASE = 'http://127.0.0.1:%d' % SRV.server_address[1]
threading.Thread(target=SRV.serve_forever, daemon=True).start()


def req(metodo, caminho, corpo=None, token=TOKEN, bruto=None):
    dados = bruto if bruto is not None else (None if corpo is None else json.dumps(corpo).encode('utf-8'))
    r = urllib.request.Request(BASE + caminho, data=dados, method=metodo)
    if dados is not None:
        r.add_header('Content-Type', 'application/json')
    if token:
        r.add_header('Authorization', 'Bearer ' + token)
    try:
        with urllib.request.urlopen(r) as resp:
            return resp.status, resp.read().decode('utf-8')
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode('utf-8')


def jreq(*a, **k):
    code, txt = req(*a, **k)
    return code, json.loads(txt)


def slug_novo():
    return 'teste-' + uuid.uuid4().hex[:10]


class ApiTests(unittest.TestCase):
    def novo(self, **campos):
        s = slug_novo()
        code, _ = jreq('POST', '/api/leads', dict(slug=s, **campos))
        self.assertIn(code, (200, 201))
        return s

    def test_health_sem_token(self):
        self.assertEqual(jreq('GET', '/api/health', token=None), (200, {'ok': True}))

    def test_api_exige_token(self):
        self.assertEqual(req('GET', '/api/leads', token=None)[0], 401)
        self.assertEqual(req('GET', '/api/leads', token='errado')[0], 401)
        self.assertEqual(req('GET', '/api/leads')[0], 200)

    def test_criar_parcial_nao_apaga_campos_existentes(self):
        s = self.novo(nome='Padaria Açúcar', cidade='Santos', nota='4,5')
        _, lead = jreq('GET', '/api/leads/' + s)
        self.assertEqual((lead['nome'], lead['nota'], lead['status']), ('Padaria Açúcar', 4.5, 'novo'))
        code, body = jreq('POST', '/api/leads', {'slug': s, 'status': 'contatado'})
        self.assertEqual((code, body['criado']), (200, False))
        _, lead = jreq('GET', '/api/leads/' + s)
        self.assertEqual((lead['status'], lead['nome'], lead['cidade']), ('contatado', 'Padaria Açúcar', 'Santos'))

    def test_patch_altera_so_o_enviado(self):
        s = self.novo(nome='Loja X', cidade='Campinas')
        self.assertEqual(jreq('PATCH', '/api/leads/' + s, {'obs': 'ligar amanhã'})[0], 200)
        _, lead = jreq('GET', '/api/leads/' + s)
        self.assertEqual((lead['obs'], lead['nome'], lead['cidade']), ('ligar amanhã', 'Loja X', 'Campinas'))

    def test_campo_desconhecido_e_recusado(self):
        s = self.novo(nome='Loja Y')
        code, body = jreq('PATCH', '/api/leads/' + s, {'nomee': 'typo'})
        self.assertEqual(code, 400)
        self.assertIn('nomee', body['erro'])
        _, lead = jreq('GET', '/api/leads/' + s)
        self.assertEqual(lead['nome'], 'Loja Y')

    def test_valores_invalidos_recusados(self):
        s = self.novo(nome='Loja Z')
        for corpo in ({'valor': 'abc'}, {'diaPagamento': 40}, {'avaliacoes': 2.5}, {'nota': [1]}):
            self.assertEqual(jreq('PATCH', '/api/leads/' + s, corpo)[0], 400, corpo)

    def test_valor_com_virgula_e_limpeza_com_null(self):
        s = self.novo(valor='497,90')
        _, lead = jreq('GET', '/api/leads/' + s)
        self.assertAlmostEqual(lead['valor'], 497.9)
        self.assertEqual(jreq('PATCH', '/api/leads/' + s, {'valor': None})[0], 200)
        _, lead = jreq('GET', '/api/leads/' + s)
        self.assertIsNone(lead['valor'])

    def test_slug_nao_muda_pela_rota(self):
        s = self.novo(nome='Loja W')
        self.assertEqual(jreq('PATCH', '/api/leads/' + s, {'slug': 'outro-slug'})[0], 400)

    def test_lead_inexistente(self):
        s = slug_novo()
        self.assertEqual(jreq('GET', '/api/leads/' + s)[0], 404)
        self.assertEqual(jreq('PATCH', '/api/leads/' + s, {'obs': 'x'})[0], 404)
        self.assertEqual(jreq('PUT', '/api/leads/' + s, {'obs': 'x'})[0], 404)
        self.assertEqual(jreq('DELETE', '/api/leads/' + s)[0], 404)

    def test_excluir(self):
        s = self.novo(nome='Loja V')
        self.assertEqual(jreq('DELETE', '/api/leads/' + s)[0], 200)
        self.assertEqual(jreq('GET', '/api/leads/' + s)[0], 404)

    def test_filtros_busca_e_status(self):
        cidade = 'cidade-' + uuid.uuid4().hex[:8]
        st = 'st-' + uuid.uuid4().hex[:8]
        a = self.novo(nome='A teste', cidade=cidade, status=st)
        b = self.novo(nome='B teste', cidade=cidade, status='outro')
        _, lista = jreq('GET', '/api/leads?' + urllib.parse.urlencode({'busca': cidade}))
        self.assertEqual({l['slug'] for l in lista}, {a, b})
        _, lista = jreq('GET', '/api/leads?' + urllib.parse.urlencode({'busca': cidade, 'status': st}))
        self.assertEqual({l['slug'] for l in lista}, {a})

    def test_json_invalido_400(self):
        self.assertEqual(req('POST', '/api/leads', bruto=b'{nao-json')[0], 400)

    def test_slug_obrigatorio(self):
        self.assertEqual(jreq('POST', '/api/leads', {'nome': 'sem slug'})[0], 400)

    def test_config_nao_expoe_senha(self):
        code, txt = req('GET', '/api/config')
        self.assertEqual(code, 200)
        self.assertNotIn('SENHA-SECRETA-TESTE', txt)
        self.assertTrue(json.loads(txt)['hostgator']['senhaDefinida'])

    def test_arquivos_da_pasta_nao_sao_servidos(self):
        for caminho in ('/prospector-config.json', '/prospector.db', '/dashboard-server.py'):
            self.assertEqual(req('GET', caminho, token=None)[0], 404, caminho)

    def test_dashboard_publico_sem_dados(self):
        for caminho in ('/', '/dashboard.html'):
            code, txt = req('GET', caminho, token=None)
            self.assertEqual(code, 200, caminho)
            self.assertIn('CRM', txt)
            self.assertNotIn('SENHA-SECRETA-TESTE', txt)


class StartupTests(unittest.TestCase):
    def test_recusa_subir_exposto_sem_token(self):
        env = {k: v for k, v in os.environ.items() if k != 'CRM_API_TOKEN'}
        env.update({'HOST': '0.0.0.0', 'DB_PATH': os.path.join(TMP, 'x.db'), 'NO_BROWSER': '1'})
        r = subprocess.run([sys.executable, os.path.join(HERE, 'dashboard-server.py')], env=env,
                           capture_output=True, text=True, timeout=30)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('exige CRM_API_TOKEN', r.stderr)


class McpTests(unittest.TestCase):
    id_ = 0

    @classmethod
    def setUpClass(cls):
        env = dict(os.environ, CRM_URL=BASE, CRM_API_TOKEN=TOKEN)
        cls.p = subprocess.Popen([sys.executable, os.path.join(HERE, 'crm_mcp.py')],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env)

    @classmethod
    def tearDownClass(cls):
        cls.p.stdin.close()
        cls.p.wait(timeout=10)

    def enviar(self, obj):
        self.p.stdin.write((json.dumps(obj, ensure_ascii=False) + '\n').encode('utf-8'))
        self.p.stdin.flush()

    def rpc(self, metodo, params=None):
        McpTests.id_ += 1
        msg = {'jsonrpc': '2.0', 'id': McpTests.id_, 'method': metodo}
        if params is not None:
            msg['params'] = params
        self.enviar(msg)
        return json.loads(self.p.stdout.readline().decode('utf-8'))

    def ferramenta(self, nome, args):
        r = self.rpc('tools/call', {'name': nome, 'arguments': args})
        self.assertNotIn('error', r, r)
        return r['result']

    @staticmethod
    def dados(res):
        return json.loads(res['content'][0]['text'])

    def test_initialize_e_notificacao_sem_resposta(self):
        r = self.rpc('initialize', {'protocolVersion': '2024-11-05', 'capabilities': {},
                                    'clientInfo': {'name': 't', 'version': '0'}})
        self.assertEqual(r['result']['serverInfo']['name'], 'crm-prospector')
        self.enviar({'jsonrpc': '2.0', 'method': 'notifications/initialized'})
        r = self.rpc('ping')
        self.assertEqual(r['id'], McpTests.id_)  # a notificação não gerou linha de resposta

    def test_tools_list(self):
        r = self.rpc('tools/list')
        nomes = {t['name'] for t in r['result']['tools']}
        self.assertEqual(nomes, {'listar_leads', 'obter_lead', 'criar_lead', 'atualizar_lead', 'excluir_lead'})

    def test_fluxo_completo_com_acentos(self):
        s = slug_novo()
        res = self.ferramenta('criar_lead', {'slug': s, 'campos': {'nome': 'Clínica Açaí', 'cidade': 'Recife'}})
        self.assertFalse(res['isError'])
        self.assertEqual(self.dados(self.ferramenta('obter_lead', {'slug': s}))['nome'], 'Clínica Açaí')
        self.ferramenta('atualizar_lead', {'slug': s, 'campos': {'status': 'contatado'}})
        d = self.dados(self.ferramenta('obter_lead', {'slug': s}))
        self.assertEqual((d['status'], d['nome']), ('contatado', 'Clínica Açaí'))
        # excluir sem confirmar é recusado e o lead continua lá
        res = self.ferramenta('excluir_lead', {'slug': s, 'confirmar': False})
        self.assertTrue(res['isError'])
        self.assertFalse(self.ferramenta('obter_lead', {'slug': s})['isError'])
        # com confirmação, apaga
        self.assertFalse(self.ferramenta('excluir_lead', {'slug': s, 'confirmar': True})['isError'])
        self.assertTrue(self.ferramenta('obter_lead', {'slug': s})['isError'])

    def test_campo_desconhecido_vira_erro_de_ferramenta(self):
        s = slug_novo()
        self.ferramenta('criar_lead', {'slug': s, 'campos': {'nome': 'Teste'}})
        res = self.ferramenta('atualizar_lead', {'slug': s, 'campos': {'nomee': 'x'}})
        self.assertTrue(res['isError'])
        self.assertIn('desconhecidos', res['content'][0]['text'])

    def test_listar_leads_com_busca(self):
        cidade = 'cidade-mcp-' + uuid.uuid4().hex[:8]
        s = slug_novo()
        self.ferramenta('criar_lead', {'slug': s, 'campos': {'nome': 'Teste', 'cidade': cidade}})
        lista = self.dados(self.ferramenta('listar_leads', {'busca': cidade}))
        self.assertEqual([l['slug'] for l in lista], [s])

    def test_metodo_desconhecido(self):
        r = self.rpc('foo/bar')
        self.assertEqual(r['error']['code'], -32601)

    def test_api_indisponivel_vira_erro_legivel(self):
        env = dict(os.environ, CRM_URL='http://127.0.0.1:9', CRM_API_TOKEN=TOKEN)
        msg = json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
                          'params': {'name': 'listar_leads', 'arguments': {}}}) + '\n'
        r = subprocess.run([sys.executable, os.path.join(HERE, 'crm_mcp.py')], input=msg.encode('utf-8'),
                           capture_output=True, env=env, timeout=30)
        res = json.loads(r.stdout.decode('utf-8'))['result']
        self.assertTrue(res['isError'])
        self.assertIn('indisponível', res['content'][0]['text'])


if __name__ == '__main__':
    unittest.main()
