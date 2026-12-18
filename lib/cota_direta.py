# -*- coding: utf-8 -*-
"""Leitura direta da cota de cada conta do Antigravity, direto do provedor.

A cota é da conta, não do terminal: ela é a mesma de onde a conta estiver sendo usada (outro terminal, outro
programa, outro aparelho). Por isso o painel pergunta ao provedor, conta por conta, com o `agy -p /usage` que
o próprio Maestri usa (providers/antigravity.json), em vez de depender de qual terminal está ligado a quem
nem de quando o Maestri atualizou o arquivo dele. O arquivo do Maestri continua como reserva.

Cada conta mora numa "casa" (a pasta HOME dela):
  - o login padrão (id "antigravity" no Maestri): a casa de verdade do usuário;
  - cada conta adicionada no Maestri: ~/.maestri-local/accounts/<UUID>, e o id no Maestri é
    "account-" + UUID em minúsculas e sem hífens.

Nada aqui lê ou imprime credencial: só o resultado do /usage (percentuais e horas de renovação).
A consulta roda em segundo plano, em paralelo, com limite de tempo; falha de uma conta não derruba as outras.
"""
import json
import os
import shutil
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path

INTERVALO_S = 300           # segundos entre consultas da mesma conta
ESPERA_FALHA_S = 6 * 3600   # depois de uma consulta que falhou, a conta só é tentada de novo depois disto
LIMITE_S = 90               # tempo máximo de uma consulta
DURACAO_S = {"5h": 18000, "weekly": 604800, "semana": 604800}


def casas_do_antigravity(casa=None):
    """[(id_no_maestri, pasta_HOME)]: o login padrão e cada conta adicionada no Maestri."""
    casa = Path(casa) if casa else Path.home()
    achadas = [("antigravity", casa)] if (casa / ".gemini" / "antigravity-cli" / "antigravity-oauth-token").exists() else []
    raiz = casa / ".maestri-local" / "accounts"
    try:
        pastas = sorted(p for p in raiz.iterdir() if p.is_dir())
    except OSError:
        pastas = []
    for pasta in pastas:
        # Só pasta com login do Antigravity: o `agy` numa pasta sem login abre o navegador pedindo o Google
        # (a pasta da conta do Codex, por exemplo). Só o nome do arquivo é conferido, nunca o conteúdo.
        if not (pasta / ".gemini" / "antigravity-cli" / "antigravity-oauth-token").exists():
            continue
        achadas.append(("account-" + pasta.name.lower().replace("-", ""), pasta))
    return achadas


def _executavel():
    return shutil.which("agy") or "/opt/homebrew/bin/agy"


def traduzir(saida):
    """O JSON do /usage vira a lista de medidores no formato do .status.json do Maestri (ou None)."""
    try:
        dados = json.loads(saida)
    except (TypeError, ValueError):
        return None
    if not isinstance(dados, dict) or dados.get("status") != "SUCCESS":
        return None
    grupos = (((dados.get("command") or {}).get("data") or {}).get("groups"))
    if not isinstance(grupos, list) or not grupos:
        return None
    medidores = []
    for grupo in grupos:
        janelas = []
        for balde in grupo.get("buckets") or []:
            restante = balde.get("remaining_fraction")
            if isinstance(restante, bool) or not isinstance(restante, (int, float)):
                continue
            usado = min(100.0, max(0.0, (1.0 - float(restante)) * 100.0))
            janelas.append({"id": balde.get("id"), "usedPercent": usado,
                            "resetsAt": balde.get("reset_time") or None,
                            "durationSeconds": DURACAO_S.get(str(balde.get("window")))})
        medidores.append({"id": grupo.get("name"), "label": grupo.get("name"), "windows": janelas})
    return medidores


def consultar(pasta, executavel=None, limite=LIMITE_S, rodar=subprocess.run):
    """Consulta uma conta. Devolve (medidores, erro): um dos dois é None."""
    # BROWSER inofensivo: conta sem login válido faz o `agy` abrir uma aba do Google pedindo entrada, a cada consulta.
    ambiente = dict(os.environ, HOME=str(pasta), BROWSER="/usr/bin/true")
    try:
        r = rodar([executavel or _executavel(), "-p", "/usage", "--output-format", "json"],
                  capture_output=True, text=True, timeout=limite, env=ambiente, cwd="/tmp")
    except (OSError, subprocess.SubprocessError) as erro:
        return None, "falha ao rodar o agy: %s" % type(erro).__name__
    medidores = traduzir(r.stdout)
    if medidores is None:
        return None, "o agy não devolveu a cota (saída %s)" % r.returncode
    return medidores, None


class LeitorDireto:
    """Consulta as contas em segundo plano e guarda a última leitura boa de cada uma."""

    def __init__(self, casa=None, intervalo=INTERVALO_S, consulta=consultar, agora=time.time):
        self.casa, self.intervalo, self.consulta, self.agora = casa, intervalo, consulta, agora
        self.trava = threading.Lock()
        self.leituras = {}      # id -> {"meters", "lido_em", "erro", "tentado_em"}
        self.fio = None

    def _uma(self, ident, pasta):
        momento = self.agora()
        medidores, erro = self.consulta(pasta)
        with self.trava:
            atual = dict(self.leituras.get(ident) or {})
            atual["tentado_em"], atual["erro"] = momento, erro
            if medidores is not None:
                atual["meters"], atual["lido_em"] = medidores, momento
                atual["proxima_em"] = momento + self.intervalo
            else:
                # Falhou: não insistir de 5 em 5 minutos (cada tentativa pode abrir uma aba de login do Google).
                atual["proxima_em"] = momento + max(self.intervalo, ESPERA_FALHA_S)
            self.leituras[ident] = atual

    def _devida(self, ident):
        with self.trava:
            v = self.leituras.get(ident)
        return not v or self.agora() >= v.get("proxima_em", 0)

    def _todas(self):
        fios = []
        for ident, pasta in casas_do_antigravity(self.casa):
            if not self._devida(ident):
                continue
            f = threading.Thread(target=self._uma, args=(ident, pasta), daemon=True)
            f.start()
            fios.append(f)
        for f in fios:
            f.join(LIMITE_S + 10)

    def atualizar_se_for_hora(self, esperar=False):
        """Dispara a rodada se alguma conta passou do intervalo. Não bloqueia, a menos que `esperar`."""
        if self.fio and self.fio.is_alive():
            return
        with self.trava:
            devidas = any(self.agora() >= v.get("proxima_em", 0)
                          for v in self.leituras.values()) or not self.leituras
        if not devidas:
            return
        if esperar:
            self._todas()
        else:
            self.fio = threading.Thread(target=self._todas, daemon=True)
            self.fio.start()

    def foto(self):
        with self.trava:
            return {k: dict(v) for k, v in self.leituras.items()}


def iso(epoch):
    return datetime.utcfromtimestamp(epoch).strftime("%Y-%m-%dT%H:%M:%SZ")
