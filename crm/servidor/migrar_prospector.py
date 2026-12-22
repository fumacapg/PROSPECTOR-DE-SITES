"""Migra os leads do prospector.db (plugin) para o CRM no ar via POST /api/leads.

Uso (PowerShell, com o token numa variável de ambiente, sem colar no chat):
    $env:CRM_API_TOKEN = "<seu token>"
    python migrar_prospector.py "E:\\Claude\\ProspeccaoPliguin\\prospector.db"

Opcional: $env:CRM_URL para trocar a URL (padrão: https://crm-api.carloscarmo.com.br).
O banco de origem é aberto só para leitura. Nada é apagado.
Rodar de novo não duplica: POST /api/leads faz upsert pelo slug.
"""
import json
import os
import sqlite3
import sys
import urllib.error
import urllib.request

URL = os.environ.get('CRM_URL', 'https://crm-api.carloscarmo.com.br').rstrip('/')
TOKEN = os.environ.get('CRM_API_TOKEN', '').strip()
DB = sys.argv[1] if len(sys.argv) > 1 else r'E:\Claude\ProspeccaoPliguin\prospector.db'


def pedir(metodo, caminho, corpo=None):
    dados = json.dumps(corpo).encode('utf-8') if corpo is not None else None
    req = urllib.request.Request(URL + caminho, data=dados, method=metodo)
    req.add_header('Content-Type', 'application/json')
    req.add_header('Authorization', 'Bearer ' + TOKEN)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, json.loads(resp.read().decode('utf-8') or '{}')
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read().decode('utf-8')).get('erro', '')
        except Exception:
            msg = ''
        return e.code, {'erro': msg or e.reason}


def main():
    if not TOKEN:
        sys.exit('Defina CRM_API_TOKEN antes de rodar (ver instruções no topo do script).')
    if not os.path.exists(DB):
        sys.exit('Banco não encontrado: ' + DB)

    status, _ = pedir('GET', '/api/health')
    if status != 200:
        sys.exit('CRM não respondeu ao /api/health (HTTP %s). Abortando.' % status)
    print('CRM no ar. Lendo', DB)

    # Só leitura: abre o banco em modo ro.
    con = sqlite3.connect('file:%s?mode=ro' % DB.replace('\\', '/'), uri=True)
    con.row_factory = sqlite3.Row
    colunas = [r['name'] for r in con.execute('PRAGMA table_info(leads)')]
    linhas = con.execute('SELECT * FROM leads ORDER BY slug').fetchall()
    con.close()

    total = len(linhas)
    enviados = criados = atualizados = 0
    falhas = []
    print('Leads no banco de origem: %d' % total)

    for i, linha in enumerate(linhas, 1):
        registro = dict(zip(colunas, tuple(linha)))
        slug = registro.get('slug')
        if not slug:
            falhas.append(('(sem slug)', 'linha %d sem slug' % i))
            continue
        # 'atualizado' é gerado pelo servidor; não envia.
        corpo = {k: v for k, v in registro.items() if k != 'atualizado'}
        status, resp = pedir('POST', '/api/leads', corpo)
        if status in (200, 201):
            enviados += 1
            if status == 201:
                criados += 1
            else:
                atualizados += 1
        else:
            falhas.append((slug, 'HTTP %s: %s' % (status, resp.get('erro', ''))))
        if i % 25 == 0 or i == total:
            print('  %d/%d processados' % (i, total))

    print()
    print('=== RESULTADO ===')
    print('Enviados com sucesso: %d (criados: %d, atualizados: %d)' % (enviados, criados, atualizados))
    print('Falhas: %d' % len(falhas))
    for slug, motivo in falhas:
        print('  - %s: %s' % (slug, motivo))

    status, lista = pedir('GET', '/api/leads')
    if status == 200:
        itens = lista.get('leads', lista) if isinstance(lista, dict) else lista
        print('Total de leads no CRM agora: %d' % len(itens))
    else:
        print('Não consegui listar os leads do CRM para conferir (HTTP %s).' % status)


if __name__ == '__main__':
    main()
