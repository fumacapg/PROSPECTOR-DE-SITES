// Testes unitários das regras do painel (dashboard-logica.js).
// Rodar, na pasta servidor:  node --test test_dashboard_logica.js
const test = require('node:test');
const assert = require('node:assert/strict');
const L = require('./dashboard-logica.js');

const AGORA = new Date('2026-12-22T12:00:00');

test('dias: data vazia vale 0', () => {
  assert.equal(L.dias(null, AGORA), 0);
  assert.equal(L.dias('', AGORA), 0);
});

test('dias: conta dias corridos a partir de AAAA-MM-DD', () => {
  assert.equal(L.dias('2026-12-22', AGORA), 0);
  assert.equal(L.dias('2026-12-18', AGORA), 4);
  assert.equal(L.dias('2026-12-01', AGORA), 21);
});

test('financeiro: soma só clientes fechados', () => {
  const leads = [
    { slug: 'a', status: 'fechado', valor: 1000, pago: 1, manutencao: 100 },
    { slug: 'b', status: 'fechado', valor: 500, pago: 0, manutencao: 50 },
    { slug: 'c', status: 'proposta', valor: 9999, pago: 0, manutencao: 999 },
  ];
  const r = L.financeiro(leads);
  assert.equal(r.fechados.length, 2);
  assert.equal(r.recebido, 1000);
  assert.equal(r.aReceber, 500);
  assert.equal(r.mrr, 150);
  assert.equal(r.projecao12, 1000 + 500 + 150 * 12);
});

test('financeiro: campos vazios ou texto não quebram a soma', () => {
  const leads = [
    { status: 'fechado', valor: null, pago: 1, manutencao: undefined },
    { status: 'fechado', valor: 'abc', pago: 0, manutencao: '80' },
  ];
  const r = L.financeiro(leads);
  assert.equal(r.recebido, 0);
  assert.equal(r.aReceber, 0);
  assert.equal(r.mrr, 80);
});

test('financeiro: lista vazia e entrada ausente dão zero', () => {
  const vazio = L.financeiro([]);
  assert.equal(vazio.recebido, 0);
  assert.equal(vazio.aReceber, 0);
  assert.equal(vazio.mrr, 0);
  assert.equal(vazio.projecao12, 0);
  assert.equal(L.financeiro(undefined).projecao12, 0);
});

test('followups: propostas com 4 dias ou mais', () => {
  const leads = [
    { slug: 'velha', status: 'proposta', dataProposta: '2026-12-10' },
    { slug: 'limite', status: 'proposta', dataProposta: '2026-12-18' },
    { slug: 'nova', status: 'proposta', dataProposta: '2026-12-20' },
    { slug: 'fechada', status: 'fechado', dataProposta: '2026-12-01' },
    { slug: 'sem-data', status: 'proposta', dataProposta: null },
  ];
  const slugs = L.followups(leads, AGORA).map(l => l.slug);
  assert.deepEqual(slugs, ['velha', 'limite']);
});

test('followups: limite é 4 dias', () => {
  assert.equal(L.FOLLOWUP_DIAS, 4);
});

test('contratos: só fechados, pendente por padrão', () => {
  const leads = [
    { slug: 'a', nome: 'A', status: 'fechado', contratoStatus: 'assinado' },
    { slug: 'b', nome: 'B', status: 'fechado' },
    { slug: 'c', nome: 'C', status: 'proposta', contratoStatus: 'enviado' },
  ];
  assert.deepEqual(L.contratos(leads), [
    { slug: 'a', nome: 'A', contratoStatus: 'assinado' },
    { slug: 'b', nome: 'B', contratoStatus: 'pendente' },
  ]);
});
