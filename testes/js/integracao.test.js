'use strict';
/* A costura do card H1 com a página do painel: o que não existe no quota-board em Node (ele busca /api/state e tem página própria)
   e que aqui precisa valer. O resto do card tem os testes do original (prazo, capsula, privacidade, resumo, atualizando). */
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const ler = (nome) => fs.readFileSync(path.join(__dirname, '..', '..', 'publico', nome), 'utf8');
const cotas = ler('cotas.js');
const codigo = cotas.slice(cotas.indexOf('(function () {'));      // sem o comentário de abertura, que cita o que saiu
const css = ler('cartao-cota.css');
const html = ler('index.html');

test('o card só desenha com os módulos do original carregados, e a página os carrega antes do cotas.js', () => {
  assert.match(cotas, /!window\.Prazo \|\| !window\.Capsula \|\| !window\.Privacidade \|\| !window\.Resumo\) return;/);
  assert.match(html, /var fila = \["prazo\.js", "capsula\.js", "privacidade\.js", "resumo\.js", "cotas\.js"\];/);
  assert.match(html, /estilo\.href = "cartao-cota\.css\?t=" \+ Date\.now\(\)/);
  assert.match(html, /s\.onload = proximo/, 'um de cada vez, em ordem');
});

test('a página alimenta o card: nada de rede, e a API é a que o index.html já chama', () => {
  assert.doesNotMatch(codigo, /fetch\(|\/api\/|XMLHttpRequest/, 'o card não busca nada; recebe o bloco "contas" do dados.js');
  assert.match(cotas, /window\.__painelContas = \{ desenhar: desenhar \};/);
  assert.match(html, /window\.__painelContas\.desenhar\(dados\.contas, agoraS\)/);
  assert.match(cotas, /function desenhar\(contas, agoraS\)/);
});

test('as mensagens do bloco "contas" são as da página (coletor --sem-contas e canvas vazio)', () => {
  assert.match(cotas, /A consulta às CLIs está desligada \(coletor --sem-contas\)/);
  assert.match(cotas, /Nenhuma conta em execução no canvas/);
});

test('o verso, o painel Efeito e o giro não vieram: o interruptor está desligado no original', () => {
  assert.doesNotMatch(codigo, /Ascii|virar\(|girar\(|FLIP_ATIVO|efeito:virar|card-verso|verso-efeito/);
  assert.doesNotMatch(css, /\.card-verso|\.verso-efeito|\.card-lustro|\.virado/);
});

test('o Tema e o Atualizar são da página; a Privacidade é do card, com a chave da página e o estado no rótulo', () => {
  assert.doesNotMatch(cotas, /getElementById\("tema"\)|getElementById\("atualizar"\)|quota-board-tema/);
  assert.match(cotas, /localStorage\.getItem\("painel-privacidade"\) !== "0"/);
  assert.match(cotas, /localStorage\.setItem\("painel-privacidade", privado \? "1" : "0"\)/);
  assert.match(cotas, /texto\(botao, "Privacidade: " \+ \(privado \? "ligada" : "desligada"\)\)/);
  assert.match(html, /<button id="privacidade" type="button"/);
});

test('trocar o tema (pelo botão da página ou pelo sistema) redesenha a tarja, que é pintada na cor do texto', () => {
  assert.match(cotas, /new MutationObserver\(aplicarPrivacidade\)\.observe\(document\.documentElement, \{ attributes: true, attributeFilter: \["data-tema"\] \}\)/);
  assert.match(cotas, /matchMedia\("\(prefers-color-scheme: dark\)"\)\.addEventListener\("change", aplicarPrivacidade\)/);
});

test('as cores e a fonte do original valem só dentro da seção #contas, sem mexer nos tokens da página', () => {
  assert.match(css, /^#contas \{ color: var\(--tinta\); font: 13px\/1\.45 -apple-system/m);
  assert.match(css, /^#contas \{ --sup: #ffffff;[^}]*--tinta: #1b1b1a;/m, 'claro');
  assert.match(css, /html\[data-tema="escuro"\] #contas \{ --sup: #161615;[^}]*--tinta: #f7f7f3;/, 'escuro');
  assert.doesNotMatch(css, /^:root|^html \{|^body \{/m, 'nada global');
  assert.match(css, /#contas\.cartao \{ background: none;/);
});

test('o ícone do Codex vai embutido (a máscara não vale por file://); os outros dois ficam como arquivo', () => {
  assert.match(css, /\.card\[data-ferramenta="codex"\] \{ --icone: url\("data:image\/png;base64,/);
  assert.match(css, /\.card\[data-ferramenta="claude"\] \{ --icone: url\(icone-claude\.png\); \}/);
  assert.match(css, /\.card\[data-ferramenta="agy"\] \{ --icone: url\(icone-agy\.png\); \}/);
  for (const arq of ['icone-claude.png', 'icone-codex.png', 'icone-agy.png']) assert.ok(fs.existsSync(path.join(__dirname, '..', '..', 'publico', arq)), arq);
});

test('o card consome o contrato do painel: grupo_rotulo e provisorio vêm de lib/contas.py', () => {
  const py = fs.readFileSync(path.join(__dirname, '..', '..', 'lib', 'contas.py'), 'utf8');
  assert.match(py, /"grupo_rotulo": j\["rotulo"\]/);
  assert.match(py, /barra\["provisorio"\] = nao_comecou or \(mesma_consulta/);
  assert.match(cotas, /grupo_rotulo/);
  assert.match(ler('prazo.js'), /b\.provisorio/);
});

test('as contas do Antigravity vão num grupo só (com mais de uma), e a grade externa deixa a altura do grupo livre', () => {
  assert.match(cotas, /filter\(function \(c\) \{ return c\.ferramenta === "agy"; \}\)\.length > 1/);
  assert.match(cotas, /className = "contas-grupo"/);
  assert.match(cotas, /texto\(grupoAgy\.qtd, noGrupo\.length \+ " contas"\)/);
  assert.match(css, /\.contas-grupo \{ grid-column: 1 \/ -1;/);
  assert.match(css, /#contas-grade \{ grid-auto-rows: auto; \}\n\.card-slot \{ height: 312px; \}/);
});

test('a tarja só é desenhada com o card no DOM: fora dele a cor computada é vazia e o canvas pintaria de preto', () => {
  assert.match(cotas, /if \(privado && email && !no\.isConnected\) \{ no\._assinatura = null; no\.textContent = ""; return; \}/);
  const depoisDeDesenharOsCards = cotas.indexOf('posicionar(grupoAgy.grade, noGrupo)');
  assert.ok(depoisDeDesenharOsCards > 0);
  assert.match(cotas.slice(depoisDeDesenharOsCards, depoisDeDesenharOsCards + 400), /identidade\(cards\[id\]\)/, 'identidade roda de novo com os cards já posicionados');
});

test('a régua de tempo nunca é escondida: sem tempo ela fica vazia, sem agulha nem decorrido', () => {
  assert.match(cotas, /<div class="regua">/);
  assert.match(cotas, /<span class="tempo-nome">Tempo<\/span>/);
  assert.doesNotMatch(cotas, /oculto\(barra\.(regua|nomeTempo)|regua\.hidden|sem-regua/);
  assert.doesNotMatch(css, /sem-regua|\.regua\[hidden\]/);
  assert.match(css, /\.visual\.sem-tempo \.agulha, \.visual\.sem-tempo \.decorrido \{ display: none; \}/);
});

/* ---- o que este painel mantém por cima do card original ---- */
test('quem usa a conta e o modelo continuam no card, e cada aba diz o uso do seu grupo', () => {
  assert.match(cotas, /<p class="quem-usa"><\/p>/);
  assert.match(cotas, /c\.agentes && c\.agentes\.length \? c\.agentes : c\.terminais/);
  assert.match(cotas, /texto\(card\.etiqueta, etiqueta\)/);
  assert.match(cotas, /texto\(aba, nomeDoGrupo\(aba\._grupo\) \+ \(r\.pico === null \? "" : " " \+ pct\(r\.pico\)\)\)/);
});

test('a leitura velha diz a idade; a consulta que falhou diz o motivo, sem e-mail à mostra', () => {
  assert.match(cotas, /if \(velho\) return "cota lida " \+ Prazo\.idade\(agoraS - observado\);/);
  assert.match(cotas, /mascarar\(card\.conta\.erro_detalhe\)/);
});

test('a tarja e a cópia só escondem o que é e-mail', () => {
  assert.match(cotas, /Privacidade\.separarEmail\(t\)/);
  assert.match(cotas, /email: mascarar\(nomesDaConta\(card\.conta\)\)/);
  assert.doesNotMatch(cotas, /partesDoEmail\(c\.email|partesDoEmail\(card\.conta/, 'o apelido nunca é tratado como e-mail');
});

/* Roda a escreverComEmail de verdade num DOM de mentira: o que importa é o texto que chega à tela. */
function naTela(rotulo, privado) {
  const funcao = codigo.slice(codigo.indexOf('function escreverComEmail'), codigo.indexOf('/* Quem é a conta'));
  const filhos = [];
  const no = { isConnected: true, appendChild: (f) => filhos.push(f), set textContent(v) { filhos.length = 0; } };
  new Function('Privacidade', 'privado', 'getComputedStyle', 'document', 'bloco', funcao + '; return escreverComEmail;')(
    require('../../publico/privacidade.js'), privado, () => ({}), { createTextNode: (t) => t }, () => '[tarja]')(no, rotulo);
  return filhos.join('');
}

test('com dois e-mails no rótulo, os dois levam a tarja', () => {
  const rotulo = 'primeira@exemplo.com · segunda@outro.com Pro';
  assert.equal(naTela(rotulo, true), 'pr[tarja]@exemplo.com · se[tarja]@outro.com Pro');
  assert.equal(naTela(rotulo, false), rotulo);
  assert.equal(naTela('agyx4 Pro', true), 'agyx4 Pro');
});

/* Roda a identidade de verdade: o que vai no título, na linha de baixo e no nome acessível de cada card. */
function identidadeDe(conta) {
  const funcao = codigo.slice(codigo.indexOf('function identidade(card)'), codigo.indexOf('var ICONES_COPIAR'));
  const P = require('../../publico/privacidade.js');
  const escrito = new Map(), atributos = new Map();
  const titulo = { parentNode: {} }, card = { conta, titulo, rotuloConta: {}, no: {} };
  new Function('escreverComEmail', 'atributo', 'mascarar', 'capitalizar', funcao + '; return identidade;')(
    (no, t) => escrito.set(no, t), (no, n, v) => atributos.set(no, Object.assign(atributos.get(no) || {}, { [n]: v })),
    (t) => P.mascararEmails(t), (t) => (t ? t[0].toUpperCase() + t.slice(1) : t))(card);
  return { titulo: escrito.get(titulo), linha: escrito.get(card.rotuloConta), nome: atributos.get(card.no)['aria-label'],
           dica: atributos.get(titulo.parentNode).title };
}

test('o apelido da conta é o texto principal; o provedor fica no logo e no nome acessível', () => {
  assert.deepEqual(identidadeDe({ ferramenta_nome: 'Antigravity', titulo: 'agyx5', email: 'agyx5' }),
    { titulo: 'agyx5', linha: '', nome: 'Antigravity: agyx5', dica: 'Antigravity: agyx5' });
  const claude = identidadeDe({ ferramenta_nome: 'Claude Code', titulo: 'Claude', email: 'Claude', plano: 'pro' });
  assert.deepEqual([claude.titulo, claude.linha], ['Claude', 'Pro']);
  const sem = identidadeDe({ ferramenta_nome: 'Codex' });
  assert.deepEqual([sem.titulo, sem.linha], ['Codex', 'conta não identificada']);
});

test('conta identificada por e-mail: o título passa pela tarja e as dicas saem mascaradas', () => {
  const r = identidadeDe({ ferramenta_nome: 'Antigravity', titulo: 'grupo', email: 'pessoa.teste@exemplo.com' });
  assert.equal(r.titulo, 'pessoa.teste@exemplo.com', 'vai inteiro para escreverComEmail, que põe a tarja');
  assert.equal(r.linha, 'grupo');
  assert.equal(r.nome, 'Antigravity: pe••••••@exemplo.com');
  assert.equal(r.dica, r.nome);
});
