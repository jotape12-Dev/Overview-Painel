# -*- coding: utf-8 -*-
"""Cota das contas lida do próprio Maestri, sem rodar CLI nenhuma.

O Maestri já consulta o uso de cada conta (Claude Code, Codex e cada conta do Antigravity) e grava o
resultado em ~/.maestri/usage/providers/.status.json: é o que alimenta os anéis de uso dele. Este módulo só
lê esse arquivo e o traduz para a "foto" de contas que o resto do painel já consome (a mesma forma do
backend de cotas/: {"accounts": [{harness, pools, observed_at, ...}]}).

Por que não consultar as CLIs de novo: o `agy -p /quota` rodado de uma casa antiga (~/.agy-contas/contaN)
abre o Keychain e o login do Google, pedindo senha ao dono. Hoje as contas ficam separadas dentro do Maestri
(accountId por terminal), então a fonte certa é o que o Maestri já leu.

Regras:
  - Claude: só a conta principal do Claude Code (id "claude", a logada na máquina). Outras contas Claude que
    o Maestri liste (id "account-…") são ignoradas de propósito.
  - Codex: a conta "codex".
  - Antigravity: só entram contas associadas a um terminal incluído na seção de cotas.
"""
import json
import re
import time
from datetime import datetime
from pathlib import Path

ARQUIVO = Path.home() / ".maestri" / "usage" / "providers" / ".status.json"
IDADE_MAXIMA_S = 30 * 60        # leitura do Maestri mais velha que isso conta como "desatualizada"
FERRAMENTA = {"claude": "claude", "codex": "codex", "antigravity": "agy"}
POOL_AGY = {"gemini models": "gemini", "claude and gpt models": "3p"}


def _epoch(valor):
    if not isinstance(valor, str):
        return None
    try:
        return datetime.fromisoformat(valor.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _janela(w):
    usado = w.get("usedPercent")
    if isinstance(usado, bool) or not isinstance(usado, (int, float)):
        return None
    usado = max(0.0, float(usado))
    return {"used_percent": usado, "remaining_percent": max(0.0, 100.0 - usado),
            "resets_at": _epoch(w.get("resetsAt")),
            "window_minutes": int(w.get("durationSeconds", 0) // 60) or None}


def _tipo(w):
    """'five_hour' ou 'weekly', pela duração da janela (confiável) ou, na falta, pelo título."""
    dur = w.get("durationSeconds")
    if dur == 18000:
        return "five_hour"
    if dur == 604800:
        return "weekly"
    titulo = (w.get("title") or "").lower()
    return "five_hour" if titulo.startswith("sess") else "weekly" if titulo.startswith("sem") else None


def _pools_claude_codex(provedor):
    pool = {"id": "main", "five_hour": None, "weekly": None}
    for medidor in provedor.get("meters") or []:
        principal = medidor.get("id") in ("plan", "codex")
        for w in medidor.get("windows") or []:
            janela = _janela(w)
            if janela is None:
                continue
            if principal:
                tipo = _tipo(w)
                if tipo and pool[tipo] is None:
                    pool[tipo] = janela
            elif _tipo(w) == "weekly":      # semanal própria de um modelo (Fable)
                pool.setdefault("scoped", {})[medidor.get("label") or medidor.get("id")] = janela
    return [pool]


def _pools_agy(provedor):
    pools = {}
    for medidor in provedor.get("meters") or []:
        chave = POOL_AGY.get((medidor.get("label") or "").strip().lower())
        if not chave:
            continue
        pool = pools.setdefault(chave, {"id": chave, "five_hour": None, "weekly": None})
        for w in medidor.get("windows") or []:
            janela, tipo = _janela(w), _tipo(w)
            if janela and tipo and pool[tipo] is None:
                pool[tipo] = janela
    return [pools[k] for k in ("gemini", "3p") if k in pools]


def _numero_agy(nome):
    achou = re.match(r"\s*(agyx\d+)\b", nome or "", re.I)
    return achou.group(1).lower() if achou else None


def _conta(provedor, mapa, agora):
    ident, nome = provedor.get("id") or "", provedor.get("name") or ""
    if ident == "claude":
        harness, rotulo, pools = "claude", "Claude", _pools_claude_codex(provedor)
    elif ident == "codex":
        harness, rotulo, pools = "codex", "Codex", _pools_claude_codex(provedor)
    elif ident == "antigravity" or ident.startswith("account-"):
        numero = _numero_agy(nome)
        if not numero:
            return None                 # conta que não é Antigravity (ex.: segunda conta do Claude): ignorada
        harness, rotulo, pools = "antigravity", numero, _pools_agy(provedor)
    else:
        return None
    ferramenta = FERRAMENTA[harness]
    if harness == "antigravity":
        terminais = [v["nome"] for v in mapa["vingadores"]
                     if v.get("ferramenta") == ferramenta and v.get("exibir_na_conta", True)
                     and _numero_agy(v.get("grupo_cota")) == rotulo]
        if not terminais:
            return None
    else:
        terminais = [v["nome"] for v in mapa["vingadores"] if v.get("ferramenta") == ferramenta]
    observado = _epoch(provedor.get("lastSuccessAt"))
    janelas = [p.get(k) for p in pools for k in ("five_hour", "weekly")]
    vencida = any(j and j.get("resets_at") is not None and j["resets_at"] <= agora for j in janelas)
    idade = max(0, agora - observado) if observado is not None else None
    if provedor.get("state") != "ready" or not any(janelas) or observado is None:
        situacao = "sem dados"
    elif vencida or idade >= IDADE_MAXIMA_S:
        situacao = "desatualizado"
    elif any(j is None for j in janelas):
        situacao = "parcial"
    else:
        situacao = "ok"
    erro = None
    if provedor.get("state") != "ready":
        erro = "maestri_%s" % (provedor.get("state") or "sem_estado")
    return {
        "id": "maestri:%s" % ident, "harness": harness, "email": rotulo, "plan": provedor.get("plan"),
        "title": None, "account": rotulo, "account_dirs": [], "terminals": terminais, "model": None,
        "effort": None, "status": situacao, "age_seconds": idade, "pools": pools, "querying": False,
        "observed_at": observado if any(janelas) else None, "source": "maestri",
        "error": erro, "error_detail": (provedor.get("error") if erro else None),
        "next_refresh_at": None, "keychain_limited": False,
    }


def foto(mapa, arquivo=None, agora=None):
    """A foto de contas, no formato do painel. Arquivo ausente ou ilegível: foto vazia com o motivo."""
    agora = time.time() if agora is None else agora
    arquivo = Path(arquivo) if arquivo else ARQUIVO
    try:
        dados = json.loads(arquivo.read_text())
    except (OSError, ValueError):
        return {"workspace": {}, "accounts": [], "discovery_error": "status do Maestri ilegível"}
    contas = []
    for provedor in dados.get("providers") or []:
        if not provedor.get("enabled", True):
            continue
        conta = _conta(provedor, mapa, agora)
        if conta is not None:
            contas.append(conta)
    return {"workspace": {"name": mapa.get("workspace")}, "accounts": contas}
