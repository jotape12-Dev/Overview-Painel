'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', '..', 'publico', 'index.html'), 'utf8');
const inicio = html.indexOf('/* ---------- visões: Fila e Painel ---------- */');
const fim = html.indexOf('function desenharFila()', inicio);
const bloco = html.slice(inicio, fim);

function criarAmbiente(hash, dadosIniciais) {
  const nos = {};
  const makeNo = (id) => ({
    id,
    hidden: false,
    textContent: '',
    title: '',
    attrs: {},
    setAttribute(k, v) { this.attrs[k] = String(v); },
    removeAttribute(k) { delete this.attrs[k]; },
  });
  for (const id of ['aba-painel', 'aba-fila', 'aba-painel-conta', 'aba-fila-conta', 'fila', 'agentes', 'contas', 'precisa', 'privacidade', 'rodape']) {
    nos[id] = makeNo(id);
  }
  const docAttrs = {};
  const doc = {
    title: '',
    documentElement: {
      setAttribute(k, v) { docAttrs[k] = String(v); },
      getAttribute(k) { return docAttrs[k]; },
    },
  };
  const fn = new Function(
    'el', 'location', 'document', 'dados',
    bloco + '\nreturn { visaoDaUrl, visaoAtual, contarParadosNaFila, contarParadosNoPainel, atualizarContagemOutraVisao, aplicarVisao };'
  );
  const api = fn((id) => nos[id], { hash }, doc, dadosIniciais);
  return { api, nos, doc, docAttrs };
}

test('visaoDaUrl resolve #fila e #painel com padrão painel', () => {
  const { api } = criarAmbiente('', null);
  assert.equal(api.visaoDaUrl('#fila'), 'fila');
  assert.equal(api.visaoDaUrl('#FILA'), 'fila');
  assert.equal(api.visaoDaUrl('#painel'), 'painel');
  assert.equal(api.visaoDaUrl(''), 'painel');
  assert.equal(api.visaoDaUrl('#desconhecido'), 'painel');
});

test('contarParadosNaFila conta tarefas com etapa esperando, avisos ou erro', () => {
  const { api } = criarAmbiente('#painel', null);
  assert.equal(api.contarParadosNaFila(null), 0);
  assert.equal(api.contarParadosNaFila({ erro: 'ilegível', agora: [], depois: [] }), 1);
  assert.equal(api.contarParadosNaFila({
    agora: [
      { etapas: [{ estado: 'fazendo' }], avisos: [] },
      { etapas: [{ estado: 'esperando' }], avisos: ['ocioso há 5 min'] },
      { etapas: [{ estado: 'fazendo' }], avisos: ['CI falhando'] },
    ],
    depois: [{ etapas: [{ estado: 'na_fila' }], avisos: [] }],
  }), 2);
});

test('contarParadosNoPainel conta itens em Precisa de você', () => {
  const { api } = criarAmbiente('#fila', null);
  assert.equal(api.contarParadosNoPainel(null), 0);
  assert.equal(api.contarParadosNoPainel({ quadro: { pendencias: [] } }), 0);
  assert.equal(api.contarParadosNoPainel({ quadro: { pendencias: [{ texto: 'A' }, { texto: 'B' }] } }), 2);
});

test('aplicarVisao alterna seções sem duplicar e exibe contagem simples só na outra visão', () => {
  const dados = {
    quadro: { pendencias: [{ texto: 'A' }, { texto: 'B' }] },
    fila: {
      agora: [{ etapas: [{ estado: 'esperando' }], avisos: [] }],
      depois: [],
    },
  };

  const emFila = criarAmbiente('#fila', dados);
  assert.equal(emFila.api.aplicarVisao(), 'fila');
  assert.equal(emFila.nos['fila'].hidden, false);
  assert.equal(emFila.nos['agentes'].hidden, true);
  assert.equal(emFila.nos['contas'].hidden, true);
  assert.equal(emFila.nos['precisa'].hidden, true);
  assert.equal(emFila.nos['aba-fila'].attrs['aria-current'], 'page');
  assert.equal(emFila.nos['aba-painel'].attrs['aria-current'], undefined);
  assert.equal(emFila.nos['aba-painel-conta'].hidden, false);
  assert.equal(emFila.nos['aba-painel-conta'].textContent, '2');
  assert.equal(emFila.nos['aba-fila-conta'].hidden, true);

  const emPainel = criarAmbiente('#painel', dados);
  assert.equal(emPainel.api.aplicarVisao(), 'painel');
  assert.equal(emPainel.nos['fila'].hidden, true);
  assert.equal(emPainel.nos['agentes'].hidden, false);
  assert.equal(emPainel.nos['contas'].hidden, false);
  assert.equal(emPainel.nos['precisa'].hidden, false);
  assert.equal(emPainel.nos['aba-painel'].attrs['aria-current'], 'page');
  assert.equal(emPainel.nos['aba-fila'].attrs['aria-current'], undefined);
  assert.equal(emPainel.nos['aba-fila-conta'].hidden, false);
  assert.equal(emPainel.nos['aba-fila-conta'].textContent, '1');
  assert.equal(emPainel.nos['aba-painel-conta'].hidden, true);
});

test('index.html tem navegação no topo por hash e listener de hashchange', () => {
  assert.match(html, /<nav class="visoes" id="visoes" aria-label="Visões">/);
  assert.match(html, /href="#painel"/);
  assert.match(html, /href="#fila"/);
  assert.match(html, /window\.addEventListener\("hashchange"/);
});
