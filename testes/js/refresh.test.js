// O botão "atualizar tudo" só chama a porta que o coletor publicou nos dados.
const test = require("node:test");
const assert = require("node:assert");
const fs = require("fs");
const path = require("path");

const pagina = fs.readFileSync(path.join(__dirname, "../../publico/index.html"), "utf8");
const inicio = pagina.indexOf("/* ---------- botão de refresh completo");
const bloco = pagina.slice(inicio, pagina.indexOf("try { localStorage.removeItem(\"painel-layout\")", inicio));

function clicar(dados) {
  const chamadas = [];
  let clique;
  const botao = { disabled: true, title: "", classList: { add() {}, remove() {} }, addEventListener: (_, f) => { clique = f; } };
  const ajustar = new Function("el", "fetch", "carregar", "setTimeout", "clearTimeout", "dados", bloco + "; return ajustarRefresh;")(
    () => botao, (url) => { chamadas.push(url); return Promise.resolve(); }, () => {}, () => 0, () => {}, dados);
  ajustar();
  clique();
  return { chamadas, desligado: botao.disabled };
}

test("usa a porta publicada pelo coletor", () => {
  assert.deepStrictEqual(clicar({ refresh_porta: 7431 }), { chamadas: ["http://127.0.0.1:7431/refresh"], desligado: false });
});

test("sem porta publicada, o botão fica desligado e não chama nada", () => {
  for (const dados of [null, {}, { refresh_porta: null }, { refresh_porta: "7420" }]) {
    assert.deepStrictEqual(clicar(dados), { chamadas: [], desligado: true });
  }
});

test("a página não tem porta fixa", () => {
  assert.ok(!pagina.includes("127.0.0.1:7420"));
});
