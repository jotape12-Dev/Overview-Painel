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
  - Codex: a conta "codex" e as numeradas ("Codex 2"). A conta chamada "NÃO USAR" (Free) nunca entra.
  - Antigravity: só entram contas associadas a um terminal incluído na seção de cotas.
"""
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path

ARQUIVO = Path.home() / ".maestri" / "usage" / "providers" / ".status.json"
IDADE_MAXIMA_S = 15 * 60        # leitura do Maestri mais velha que isso conta como "desatualizada"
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
    renova = _epoch(w.get("resetsAt"))
    marcador = renova == 0                      # o Maestri grava 1970-01-01 quando o período não começou
    if renova is not None and renova <= 0:
        renova = None
    janela = {"used_percent": usado, "remaining_percent": max(0.0, 100.0 - usado), "resets_at": renova,
              "window_minutes": int(w.get("durationSeconds", 0) // 60) or None}
    if usado == 0 and marcador:                 # hora ausente ou ilegível não prova nada: fica desconhecida
        janela["sem_periodo"] = True
    return janela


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
    achou = re.match(r"\s*(agyx?\d+)\b", nome or "", re.I)   # "agyx1", "Agy2", "agy3"
    return achou.group(1).lower() if achou else None


def _codex_extra(nome):
    """'Codex 2', 'codex 3'…: outra conta do Codex, com cota própria."""
    achou = re.fullmatch(r"\s*codex\s*(\d+)\s*", nome or "", re.I)
    return "Codex %s" % achou.group(1) if achou else None


def _proibida(nome):
    """A conta Free que o JP não consegue apagar se chama "NÃO USAR": nunca aparece no painel."""
    return " ".join((nome or "").split()).casefold() in ("não usar", "nao usar")


def _conta(provedor, mapa, agora):
    ident, nome = provedor.get("id") or "", provedor.get("name") or ""
    if _proibida(nome):
        return None
    if ident == "claude":
        harness, rotulo, pools = "claude", "Claude", _pools_claude_codex(provedor)
    elif ident == "codex":
        harness, rotulo, pools = "codex", "Codex", _pools_claude_codex(provedor)
    elif ident.startswith("account-") and _codex_extra(nome):
        harness, rotulo, pools = "codex", _codex_extra(nome), _pools_claude_codex(provedor)
    elif ident == "antigravity" or ident.startswith("account-"):
        numero = _numero_agy(nome)
        if not numero:
            return None                 # conta que não é Antigravity (ex.: segunda conta do Claude): ignorada
        harness, rotulo, pools = "antigravity", numero, _pools_agy(provedor)
    else:
        return None
    ferramenta = FERRAMENTA[harness]
    if harness == "antigravity":
        terminais = [v["nome"] for v in mapa["agentes"]
                     if v.get("ferramenta") == ferramenta and v.get("exibir_na_conta", True)
                     and _numero_agy(v.get("grupo_cota")) == rotulo]
        # Sem terminal ligado a ela a conta entra do mesmo jeito: a cota é da conta, não do terminal.
    else:
        terminais = [v["nome"] for v in mapa["agentes"] if v.get("ferramenta") == ferramenta]
        if harness == "codex":      # cada terminal fica na conta que o grupo_cota dele nomeia
            terminais = [v["nome"] for v in mapa["agentes"] if v.get("ferramenta") == ferramenta
                         and (_codex_extra((v.get("grupo_cota") or "").split(" · ")[0]) or "Codex") == rotulo]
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
        "fonte": provedor.get("fonte") or "maestri",
        "error": erro, "error_detail": (provedor.get("error") if erro else None),
        "next_refresh_at": None, "keychain_limited": False,
    }


def foto(mapa, arquivo=None, agora=None, diretas=None):
    """A foto de contas, no formato do painel. Arquivo ausente ou ilegível: foto vazia com o motivo."""
    agora = time.time() if agora is None else agora
    arquivo = Path(arquivo) if arquivo else ARQUIVO
    try:
        dados = json.loads(arquivo.read_text())
    except (OSError, ValueError):
        return {"workspace": {}, "accounts": [], "discovery_error": "status do Maestri ilegível"}
    contas = []
    provedores = [p for p in dados.get("providers") or [] if p.get("enabled", True)]
    # Se há uma conta Codex adicionada no Maestri com o nome "Codex", é ela que o time usa:
    # ela toma o lugar do login padrão (id "codex").
    propria = next((p for p in provedores if (p.get("id") or "").startswith("account-")
                    and (p.get("name") or "").strip().lower() == "codex"), None)
    if propria is not None:
        provedores = [dict(p, id="codex") if p is propria else p
                      for p in provedores if p.get("id") != "codex"]
    for provedor in provedores:
        provedor = _com_leitura_direta(provedor, diretas)
        conta = _conta(provedor, mapa, agora)
        if conta is not None:
            contas.append(conta)
    _avisar_leituras_iguais(contas)
    return {"workspace": {"name": mapa.get("workspace")}, "accounts": contas}


def _com_leitura_direta(provedor, diretas):
    """A leitura feita direto no provedor (lib/cota_direta.py) vale quando é mais nova que a do Maestri."""
    leitura = (diretas or {}).get(provedor.get("id"))
    if not leitura or not leitura.get("meters") or not leitura.get("lido_em"):
        return provedor
    if leitura["lido_em"] < (_epoch(provedor.get("lastSuccessAt")) or 0):
        return provedor
    quando = datetime.fromtimestamp(leitura["lido_em"], tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return dict(provedor, meters=leitura["meters"], lastSuccessAt=quando, state="ready", fonte="direta")


def _assinatura(conta):
    """Os números de uso e as horas de renovar, para comparar contas."""
    return tuple((p["id"], k, round(j["used_percent"], 2), j.get("resets_at"))
                 for p in conta["pools"] for k in ("five_hour", "weekly") for j in [p.get(k)] if j)


def _avisar_leituras_iguais(contas):
    """Contas diferentes com números idênticos até a casa decimal quase sempre são a mesma conta lida duas vezes."""
    vistas = {}
    for conta in contas:
        if conta["harness"] != "antigravity" or not conta["pools"]:
            continue
        assinatura = _assinatura(conta)
        if assinatura:
            vistas.setdefault(assinatura, []).append(conta)
    for grupo in vistas.values():
        if len(grupo) > 1:
            nomes = ", ".join(c["account"] for c in grupo)
            for conta in grupo:
                conta["aviso"] = "leitura idêntica à de outra conta (%s): confira se não é o mesmo login" % nomes
