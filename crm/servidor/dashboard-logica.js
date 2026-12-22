/* Regras do painel do CRM, sem DOM. Usado pelo dashboard.html (navegador)
 * e pelos testes em test_dashboard_logica.js (node --test). */
(function (raiz) {
  'use strict';

  var FOLLOWUP_DIAS = 4;

  // Dias desde uma data 'AAAA-MM-DD' (meio-dia local, como no painel antigo).
  function dias(iso, agora) {
    if (!iso) return 0;
    var hoje = agora instanceof Date ? agora : new Date();
    return Math.floor((hoje.getTime() - new Date(iso + 'T12:00:00').getTime()) / 864e5);
  }

  function numero(v) {
    var n = Number(v);
    return isNaN(n) ? 0 : n;
  }

  // Financeiro: só clientes fechados entram.
  function financeiro(leads) {
    var fechados = (leads || []).filter(function (l) { return l.status === 'fechado'; });
    var recebido = fechados.filter(function (l) { return !!l.pago; })
      .reduce(function (a, l) { return a + numero(l.valor); }, 0);
    var aReceber = fechados.filter(function (l) { return !l.pago; })
      .reduce(function (a, l) { return a + numero(l.valor); }, 0);
    var mrr = fechados.reduce(function (a, l) { return a + numero(l.manutencao); }, 0);
    return {
      fechados: fechados,
      recebido: recebido,
      aReceber: aReceber,
      mrr: mrr,
      projecao12: recebido + aReceber + mrr * 12
    };
  }

  // Follow-up: propostas paradas há FOLLOWUP_DIAS dias ou mais.
  function followups(leads, agora) {
    return (leads || []).filter(function (l) {
      return l.status === 'proposta' && dias(l.dataProposta, agora) >= FOLLOWUP_DIAS;
    });
  }

  // Contratos: só clientes fechados; contrato pendente por padrão.
  function contratos(leads) {
    return (leads || []).filter(function (l) { return l.status === 'fechado'; })
      .map(function (l) {
        return { slug: l.slug, nome: l.nome, contratoStatus: l.contratoStatus || 'pendente' };
      });
  }

  var api = {
    FOLLOWUP_DIAS: FOLLOWUP_DIAS,
    dias: dias,
    financeiro: financeiro,
    followups: followups,
    contratos: contratos
  };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else raiz.CRMLogica = api;
})(typeof window !== 'undefined' ? window : this);
