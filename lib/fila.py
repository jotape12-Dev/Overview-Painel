# -*- coding: utf-8 -*-
"""A fila de produção técnica (fila.json): leitura, edição com trava e avisos de divergência.

O arquivo guarda as tarefas na ordem de prioridade; cada uma tem as etapas em ordem. Tarefa com
alguma etapa fora de "na fila" aparece em "Agora"; as outras, em "Depois". Os avisos só comparam a
fila com o que o coletor já lê: nada aqui altera a fila sozinho.
"""
import fcntl
import json
import os
from datetime import datetime
from pathlib import Path

import comum
from leitor import mascarar

ESTADOS = ("na_fila", "fazendo", "esperando", "feita")
MAX_TITULO = 120
MAX_ETAPA = 60
MAX_NOTA = 60
MAX_TAREFAS = 40
MAX_ETAPAS = 12
MAX_CONCLUIDAS = 20
OCIOSO_APOS_S = 180     # entre um turno e outro o agente fica ocioso: só avisa se continuar assim


def arquivo_da_fila():
    return Path(os.environ.get("PAINEL_FILA") or comum.RAIZ / "fila.json")


def fila_vazia():
    return {"versao": 1, "editado_em": None, "proximo_id": 1, "tarefas": [], "concluidas": []}


def _texto_ou_nada(valor):
    return valor is None or isinstance(valor, str)


def _conferir(fila):
    """Levanta ValueError se o conteúdo não for uma fila que o comando e o painel entendem."""
    if not isinstance(fila, dict) or not isinstance(fila.get("tarefas"), list) \
            or not isinstance(fila.get("concluidas", []), list) or type(fila.get("proximo_id", 1)) is not int:
        raise ValueError("formato inesperado")
    ids = set()
    for t in fila["tarefas"]:
        if not isinstance(t, dict) or type(t.get("id")) is not int or t["id"] in ids \
                or not isinstance(t.get("titulo"), str) or not isinstance(t.get("etapas"), list):
            raise ValueError("tarefa em formato inesperado")
        ids.add(t["id"])
        pr = t.get("pr")
        if pr is not None and not (isinstance(pr, dict) and isinstance(pr.get("repo"), str) and type(pr.get("numero")) is int):
            raise ValueError("PR em formato inesperado na tarefa %d" % t["id"])
        for e in t["etapas"]:
            if not isinstance(e, dict) or not isinstance(e.get("nome"), str) or e.get("estado") not in ESTADOS \
                    or not all(_texto_ou_nada(e.get(c)) for c in ("quem", "esperando", "nota")):
                raise ValueError("etapa em formato inesperado na tarefa %d" % t["id"])


def carregar(caminho=None):
    """Arquivo ausente é fila vazia; arquivo estragado levanta ValueError (ou OSError)."""
    caminho = Path(caminho or arquivo_da_fila())
    try:
        with open(caminho, encoding="utf-8") as f:
            fila = json.load(f)
    except FileNotFoundError:
        return fila_vazia()
    _conferir(fila)
    base = fila_vazia()
    base.update(fila)
    return base


def editar(funcao, caminho=None):
    """Lê, aplica `funcao(fila)` e grava de forma atômica, com trava. Erro na função: nada é gravado."""
    caminho = Path(caminho or arquivo_da_fila())
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with open(str(caminho) + ".trava", "w") as trava:
        fcntl.flock(trava, fcntl.LOCK_EX)
        try:
            fila = carregar(caminho)
        except (OSError, ValueError) as erro:
            raise comum.ErroDeEntrada("%s está ilegível (%s). Conserte o arquivo antes; nada foi gravado." % (caminho, erro))
        resultado = funcao(fila)
        fila["editado_em"] = comum.iso(comum.agora())
        gravar = json.dumps(fila, ensure_ascii=False, indent=1) + "\n"
        comum.gravar_atomico(caminho, gravar)
        return resultado


def iniciada(tarefa):
    return any(e["estado"] != "na_fila" for e in tarefa["etapas"])


def _seguro(valor, maximo):
    if not valor or not valor.strip():
        return None
    return mascarar(" ".join(valor.split()))[:maximo]


def motivo_sem_prs(consultar, lido_em, erro, agora_s, intervalo_s):
    """Por que a leitura dos PRs não serve para afirmar nada agora; None se serve."""
    if not consultar:
        return "PRs não consultados"
    if not lido_em:
        return "leitura dos PRs indisponível" if erro else "PRs ainda não lidos"
    idade = agora_s - lido_em
    if erro or idade > 2 * intervalo_s + 60:    # duas leituras perdidas
        return "leitura dos PRs velha, de %d min atrás" % (idade // 60)
    return None


def _avisos(tarefa, agentes, ocioso_ha, prs, repos_lidos, sem_prs):
    avisos = []
    for e in tarefa["etapas"]:
        quem = e.get("quem")
        if e["estado"] != "fazendo" or not quem or comum.slug(quem) == "jp":
            continue
        nome = agentes.get(comum.slug(quem))
        if not nome:
            avisos.append("%s não está no painel: não dá para conferir “%s”." % (quem, e["nome"]))
        elif ocioso_ha.get(nome, 0) >= OCIOSO_APOS_S:
            avisos.append("“%s” está como fazendo, mas %s está ocioso há %d min." % (e["nome"], nome, ocioso_ha[nome] // 60))
    pr = tarefa.get("pr")
    if pr and sem_prs:
        avisos.append("CI do PR #%d não conferida: %s." % (pr["numero"], sem_prs))
    elif pr and pr["repo"] in repos_lidos:
        achado = prs.get((pr["repo"], pr["numero"]))
        if not achado:
            avisos.append("PR #%d não está entre os abertos (mesclado ou fechado?)." % pr["numero"])
        elif achado["ci"]["estado"] == "falhou":
            n = achado["ci"]["falhou"]
            avisos.append("CI do PR #%d falhando (%d %s)." % (pr["numero"], n, "check" if n == 1 else "checks"))
    return avisos


def para_a_pagina(nomes_dos_agentes, ocioso_ha, itens_prs, repos_lidos, sem_prs=None, caminho=None):
    """O bloco "fila" do dados.json. `sem_prs` vem de motivo_sem_prs: com ele, a CI não é afirmada.

    Nunca levanta exceção: fila ilegível vira {"erro": ...} e o resto do painel segue.
    """
    try:
        fila = carregar(caminho)
        agentes = {comum.slug(n): n for n in nomes_dos_agentes}
        prs = {(p["repo"], p["numero"]): p for p in itens_prs}
        agora, depois = [], []
        for t in fila["tarefas"]:
            pr = t.get("pr")
            achado = pr and prs.get((pr["repo"], pr["numero"]))
            tarefa = {
                "id": t["id"],
                "titulo": _seguro(t["titulo"], MAX_TITULO) or "(sem título)",
                "editado_em": t.get("editado_em") or t.get("atualizada_em"),
                "pr": {"repo": pr["repo"], "numero": pr["numero"], "url": achado and achado.get("url")} if pr else None,
                "etapas": [{"nome": _seguro(e["nome"], MAX_ETAPA), "estado": e["estado"],
                            "quem": _seguro(e.get("quem"), comum.MAX_QUEM),
                            "esperando": _seguro(e.get("esperando"), comum.MAX_QUEM),
                            "nota": _seguro(e.get("nota"), MAX_NOTA),
                            "editado_em": e.get("editado_em") or e.get("atualizada_em")} for e in t["etapas"]],
                "avisos": _avisos(t, agentes, ocioso_ha, prs, repos_lidos, sem_prs),
            }
            (agora if iniciada(t) else depois).append(tarefa)
        return {"erro": None, "editado_em": fila.get("editado_em"), "agora": agora, "depois": depois}
    except Exception as erro:
        return {"erro": "fila.json ilegível (%s): a fila não foi lida" % type(erro).__name__,
                "editado_em": None, "agora": [], "depois": []}


def _timestamp_valido_e_fresco(editado_em, momento, validade_s):
    if not isinstance(editado_em, str) or not editado_em.strip():
        return False
    try:
        dt = datetime.fromisoformat(editado_em.replace("Z", "+00:00"))
    except ValueError:
        return False
    if dt.tzinfo is None:
        dt = dt.astimezone()
    return (momento - dt).total_seconds() <= validade_s


def missoes_da_fila(fila_pronta, nomes_dos_agentes, momento=None, validade_s=24 * 3600):
    """{agente: missão} das etapas em andamento ou em espera: dispensa anotar a missão à parte.

    Quando `momento` é informado, descarta etapas/tarefas sem timestamp próprio válido ou vencidas
    ANTES de escolher a missão de cada agente, permitindo que uma tarefa recente seguinte vença.
    """
    agentes = {comum.slug(n): n for n in nomes_dos_agentes}
    missoes = {}
    for estado in ("fazendo", "esperando"):     # o que está sendo feito vale antes do que espera
        for t in fila_pronta["agora"]:
            for e in t["etapas"]:
                nome = agentes.get(comum.slug(e["quem"] or ""))
                if e["estado"] != estado or not nome or nome in missoes:
                    continue
                editado_em = e.get("editado_em") or t.get("editado_em")
                if momento is not None and not _timestamp_valido_e_fresco(editado_em, momento, validade_s):
                    continue
                numero = "#%d · " % t["pr"]["numero"] if t["pr"] and "#%d" % t["pr"]["numero"] not in t["titulo"] else ""
                missoes[nome] = {
                    "texto": "%s%s — %s" % (numero, t["titulo"], e["nome"]),
                    "situacao": "trabalhando" if estado == "fazendo" else "esperando",
                    "esperando": e["esperando"], "previsao": None, "previsao_em": None,
                    "frente": None, "editado_em": editado_em,
                }
    return missoes


def acompanhar_ociosos(desde, leituras, agora_s):
    """Atualiza `desde` ({agente: início do ócio}) e devolve {agente: segundos ocioso}."""
    for nome, lido in leituras.items():
        if lido.get("estado") == "ocioso":
            desde.setdefault(nome, agora_s)
        else:
            desde.pop(nome, None)
    return {nome: int(agora_s - inicio) for nome, inicio in desde.items()}
