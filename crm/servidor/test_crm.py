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
                   'CRM_API_TOKEN': TOKEN, 'HOST': '127.0.0.1',
                   'CRM_USUARIO': 'usuario-teste', 'CRM_SENHA': 'senha-teste-123'})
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

    def test_subdominio_e_previa_gravam_e_voltam(self):
        slug = slug_novo()
        code, _ = jreq('POST', '/api/leads', {'slug': slug, 'nome': 'Prévia', 'subdominio': 'previa.exemplo.com.br',
                                               'previaUrl': 'https://previa.exemplo.com.br/'})
        self.assertEqual(code, 201)
        code, lead = jreq('GET', '/api/leads/' + slug)
        self.assertEqual(code, 200)
        self.assertEqual(lead['subdominio'], 'previa.exemplo.com.br')
        self.assertEqual(lead['previaUrl'], 'https://previa.exemplo.com.br/')
        # Deploy atualiza só o subdomínio; os outros campos ficam como estavam.
        self.assertEqual(jreq('PATCH', '/api/leads/' + slug, {'subdominio': 'novo.exemplo.com.br'})[0], 200)
        code, lead = jreq('GET', '/api/leads/' + slug)
        self.assertEqual(lead['subdominio'], 'novo.exemplo.com.br')
        self.assertEqual(lead['previaUrl'], 'https://previa.exemplo.com.br/')

    def test_campos_novos_aceitos_pelo_mcp_schema(self):
        import crm_mcp
        self.assertIn('subdominio', crm_mcp.CAMPOS_DESC)
        self.assertIn('previaUrl', crm_mcp.CAMPOS_DESC)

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

    def test_logica_do_dashboard_publica_sem_dados(self):
        code, txt = req('GET', '/dashboard-logica.js', token=None)
        self.assertEqual(code, 200)
        self.assertIn('financeiro', txt)
        self.assertNotIn(TOKEN, txt)
        self.assertNotIn('SENHA-SECRETA-TESTE', txt)


@unittest.skipUnless(shutil.which('node'), 'node não instalado: testes de dashboard-logica.js pulados')
class DashboardLogicaTests(unittest.TestCase):
    def test_regras_do_painel_em_node(self):
        r = subprocess.run(['node', '--test', os.path.join(HERE, 'test_dashboard_logica.js')],
                           capture_output=True, text=True, timeout=60, cwd=HERE)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


class LoginTests(unittest.TestCase):
    def test_login_certo_devolve_a_chave(self):
        code, j = jreq('POST', '/api/login', {'usuario': 'usuario-teste', 'senha': 'senha-teste-123'}, token=None)
        self.assertEqual(code, 200)
        self.assertEqual(j['token'], TOKEN)

    def test_senha_errada_401(self):
        code, j = jreq('POST', '/api/login', {'usuario': 'usuario-teste', 'senha': 'errada'}, token=None)
        self.assertEqual(code, 401)
        self.assertNotIn('token', j)

    def test_usuario_errado_401(self):
        code, _ = jreq('POST', '/api/login', {'usuario': 'outro', 'senha': 'senha-teste-123'}, token=None)
        self.assertEqual(code, 401)

    def test_login_sem_corpo_401(self):
        code, _ = jreq('POST', '/api/login', {}, token=None)
        self.assertEqual(code, 401)


class ResumoTests(unittest.TestCase):
    HOJE = __import__('datetime').date(2026, 12, 22)

    def leads(self):
        return [
            {'slug': 'a', 'nome': 'A', 'status': 'fechado', 'valor': 1000, 'pago': 1, 'manutencao': 100,
             'contratoStatus': 'assinado'},
            {'slug': 'b', 'nome': 'B', 'status': 'fechado', 'valor': 500, 'pago': 0, 'manutencao': 50},
            {'slug': 'c', 'nome': 'C', 'status': 'proposta', 'valor': 9999, 'pago': 0, 'manutencao': 999,
             'dataProposta': '2026-12-10', 'telefone': '13 99999-0000'},
            {'slug': 'd', 'nome': 'D', 'status': 'proposta', 'dataProposta': '2026-12-20'},
            {'slug': 'e', 'nome': 'E', 'status': 'proposta', 'dataProposta': None},
        ]

    def test_financeiro_so_conta_fechados(self):
        r = dash.resumo_financeiro(self.leads(), self.HOJE)
        f = r['financeiro']
        self.assertEqual(f['fechados'], 2)
        self.assertEqual(f['recebido'], 1000)
        self.assertEqual(f['aReceber'], 500)
        self.assertEqual(f['mrr'], 150)
        self.assertEqual(f['projecao12'], 1000 + 500 + 150 * 12)

    def test_followup_a_partir_de_4_dias(self):
        r = dash.resumo_financeiro(self.leads(), self.HOJE)
        self.assertEqual([x['slug'] for x in r['followups']], ['c'])
        self.assertEqual(r['followups'][0]['dias'], 12)
        self.assertEqual(r['followups'][0]['telefone'], '13 99999-0000')

    def test_contratos_pendente_por_padrao(self):
        r = dash.resumo_financeiro(self.leads(), self.HOJE)
        self.assertEqual(r['contratos'], [
            {'slug': 'a', 'nome': 'A', 'contratoStatus': 'assinado'},
            {'slug': 'b', 'nome': 'B', 'contratoStatus': 'pendente'},
        ])

    def test_lista_vazia_e_campos_ruins(self):
        r = dash.resumo_financeiro([{'slug': 'x', 'status': 'fechado', 'valor': 'abc', 'pago': 1}], self.HOJE)
        self.assertEqual(r['financeiro']['recebido'], 0.0)
        self.assertEqual(r['followups'], [])
        vazio = dash.resumo_financeiro([], self.HOJE)
        self.assertEqual(vazio['financeiro']['projecao12'], 0)
        self.assertEqual(vazio['contratos'], [])

    def test_api_resumo(self):
        code, r = jreq('GET', '/api/resumo')
        self.assertEqual(code, 200)
        self.assertIn('financeiro', r)
        self.assertIn('followups', r)
        self.assertIn('contratos', r)
        self.assertEqual(jreq('GET', '/api/resumo', token='errado')[0], 401)

    def test_mcp_tem_ferramenta_resumo(self):
        import crm_mcp
        nomes = [f['name'] for f in crm_mcp.FERRAMENTAS]
        self.assertIn('resumo_financeiro', nomes)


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
        self.assertEqual(nomes, {'listar_leads', 'obter_lead', 'criar_lead', 'atualizar_lead', 'excluir_lead', 'resumo_financeiro'})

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


class McpHttpTests(unittest.TestCase):
    """POST /mcp: mesmas ferramentas do crm_mcp.py, direto no banco, com Bearer."""
    rid = 0

    def rpc(self, metodo, params=None, token=TOKEN):
        McpHttpTests.rid += 1
        msg = {'jsonrpc': '2.0', 'id': McpHttpTests.rid, 'method': metodo}
        if params is not None: msg['params'] = params
        return jreq('POST', '/mcp', msg, token=token)

    def ferramenta(self, nome, args):
        code, r = self.rpc('tools/call', {'name': nome, 'arguments': args})
        self.assertEqual(code, 200)
        res = r['result']
        return res['isError'], json.loads(res['content'][0]['text'])

    def test_exige_token(self):
        self.assertEqual(self.rpc('ping', token=None)[0], 401)
        self.assertEqual(self.rpc('ping', token='errado')[0], 401)

    def test_so_post(self):
        self.assertEqual(req('GET', '/mcp')[0], 405)

    def test_initialize_e_ping(self):
        code, r = self.rpc('initialize', {'protocolVersion': '2024-11-05'})
        self.assertEqual(code, 200)
        self.assertIn('tools', r['result']['capabilities'])
        self.assertEqual(self.rpc('ping'), (200, {'jsonrpc': '2.0', 'id': McpHttpTests.rid, 'result': {}}))

    def test_notificacao_responde_202_sem_corpo(self):
        self.assertEqual(req('POST', '/mcp', {'jsonrpc': '2.0', 'method': 'notifications/initialized'}), (202, ''))

    def test_tools_list_tem_as_seis_ferramentas(self):
        _, r = self.rpc('tools/list')
        nomes = {t['name'] for t in r['result']['tools']}
        self.assertEqual(nomes, {'listar_leads', 'obter_lead', 'criar_lead', 'atualizar_lead',
                                 'excluir_lead', 'resumo_financeiro'})

    def test_metodo_desconhecido_e_json_invalido(self):
        _, r = self.rpc('nao/existe')
        self.assertEqual(r['error']['code'], -32601)
        self.assertEqual(req('POST', '/mcp', bruto=b'{nao json')[0], 400)

    def test_crud_pela_ferramenta(self):
        s = slug_novo()
        erro, r = self.ferramenta('criar_lead', {'slug': s, 'campos': {'nome': 'Oficina MCP', 'cidade': 'Santos'}})
        self.assertFalse(erro); self.assertTrue(r['criado'])

        erro, lead = self.ferramenta('obter_lead', {'slug': s})
        self.assertFalse(erro); self.assertEqual(lead['nome'], 'Oficina MCP')

        erro, r = self.ferramenta('atualizar_lead', {'slug': s, 'campos': {'status': 'proposta', 'dataProposta': '2026-12-20'}})
        self.assertFalse(erro)
        erro, lead = self.ferramenta('obter_lead', {'slug': s})
        self.assertEqual(lead['status'], 'proposta')
        self.assertEqual(lead['nome'], 'Oficina MCP')  # não apagou o resto

        erro, lista = self.ferramenta('listar_leads', {'status': 'proposta', 'busca': 'Oficina MCP'})
        self.assertFalse(erro); self.assertIn(s, [x['slug'] for x in lista])

        erro, r = self.ferramenta('resumo_financeiro', {})
        self.assertFalse(erro); self.assertIn(s, [f['slug'] for f in r['followups']])

    def test_excluir_exige_confirmacao(self):
        s = slug_novo()
        self.ferramenta('criar_lead', {'slug': s, 'campos': {'nome': 'Apagar'}})
        erro, r = self.ferramenta('excluir_lead', {'slug': s, 'confirmar': False})
        self.assertTrue(erro); self.assertIn('confirmar=true', r['erro'])
        erro, r = self.ferramenta('excluir_lead', {'slug': s, 'confirmar': True})
        self.assertFalse(erro)
        erro, r = self.ferramenta('obter_lead', {'slug': s})
        self.assertTrue(erro)

    def test_erros_de_regra_viram_iserror(self):
        erro, r = self.ferramenta('criar_lead', {'slug': slug_novo(), 'campos': {'campoInexistente': 1}})
        self.assertTrue(erro); self.assertIn('campos desconhecidos', r['erro'])
        erro, r = self.ferramenta('atualizar_lead', {'slug': 'nao-existe-' + uuid.uuid4().hex})
        self.assertTrue(erro)
        erro, r = self.ferramenta('ferramenta_que_nao_existe', {})
        self.assertTrue(erro)


if __name__ == '__main__':
    unittest.main()
