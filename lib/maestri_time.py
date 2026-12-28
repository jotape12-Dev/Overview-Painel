# -*- coding: utf-8 -*-
"""Descoberta dinâmica do time e das contas reais a partir dos workspaces do Maestri.

Fonte real no Mac:
  - ~/.maestri/workspaces/*/workspace.json (payload.nodes[].content.terminal._0)
  - ~/.maestri/usage/providers/.status.json (nomes das contas por accountId e contas padrão)

Regras:
  - Exige leitura válida de todos os workspaces alvo ("Frila · Direção e Produto" e
    "Frila · Engenharia"); workspace alheio não conta, e ausência/erro de um workspace alvo
    retorna erro para preservar o último snapshot íntegro. Snapshot completo sem agentes
    retorna ([], None).
  - Exclui shells (generic_shell e qualquer agentType fora das CLIs de agentes).
  - Preserva agentes homônimos por (workspace_dir, node_id), detectando homônimos em TODOS
    os workspaces (inclusive fora dos dois alvo) e sufixo " @ ..." divergente no nome.
  - Só accountId realmente ausente (None) usa a conta padrão do CLI. Qualquer valor explícito
    malformado, ausente do status, desabilitado, proibido ou de outra ferramenta fica sem
    atribuição confirmada (None), sem contaminar a cota padrão.
  - Preserva conta_provider_id como identidade estável em todos os agrupamentos de cota
    (incluindo contas Agy homônimas): modelo/pool é acrescentado depois da identidade.
  - Nunca traz modelo nem esforço de agents.json (ficam None até serem lidos da tela).
"""
import json
import re
import unicodedata
from pathlib import Path

import comum
import maestri_uso

WORKSPACES_PADRAO = ("Frila · Direção e Produto", "Frila · Engenharia")
DIR_WORKSPACES = Path.home() / ".maestri" / "workspaces"
FERRAMENTA_DO_AGENT_TYPE = {
    "claude_code": "claude",
    "codex": "codex",
    "antigravity_cli": "agy",
}
RE_SUFIXO_WORKSPACE = re.compile(r"\s+@\s+(.+)$")
RE_UUID_HEX = re.compile(r"^[0-9a-f]{32}$")


def _uuid_hex(valor):
    if not isinstance(valor, str):
        return None
    limpo = valor.strip().lower().replace("-", "")
    return limpo if RE_UUID_HEX.match(limpo) else None


def nome_exibicao(nome_bruto, nome_workspace=None):
    """'Bigorna @ Frila · Engenharia' -> 'Bigorna', normalizado em NFC."""
    texto = unicodedata.normalize("NFC", str(nome_bruto or "").strip())
    if nome_workspace:
        sufixo = " @ " + unicodedata.normalize("NFC", str(nome_workspace).strip())
        if texto.endswith(sufixo):
            texto = texto[:-len(sufixo)].strip()
    texto = RE_SUFIXO_WORKSPACE.sub("", texto).strip()
    return texto


def tem_sufixo_divergente(nome_bruto, nome_workspace):
    """True se o nome bruto embute ' @ <outro>' diferente do workspace real do nó."""
    texto = unicodedata.normalize("NFC", str(nome_bruto or "").strip())
    achou = RE_SUFIXO_WORKSPACE.search(texto)
    if not achou:
        return False
    embutido = unicodedata.normalize("NFC", achou.group(1).strip())
    ws_real = unicodedata.normalize("NFC", str(nome_workspace or "").strip())
    return embutido != ws_real


def contas_do_status(arquivo_status=None):
    """Resolve contas habilitadas a partir de ~/.maestri/usage/providers/.status.json.

    Devolve (por_account_id, padrao_por_ferramenta):
      - por_account_id: {uuid_hex_lower: (ferramenta, rotulo, provider_id)}
      - padrao_por_ferramenta: {"claude": (rotulo, provider_id), ...}
    """
    por_id = {}
    padrao = {}
    arquivo = Path(arquivo_status) if arquivo_status else maestri_uso.ARQUIVO
    try:
        dados = json.loads(arquivo.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return por_id, padrao

    for provedor in dados.get("providers") or []:
        if not provedor.get("enabled", True):
            continue
        ident = provedor.get("id") or ""
        nome = (provedor.get("name") or "").strip()
        if maestri_uso._proibida(nome):
            continue
        if ident == "claude":
            padrao["claude"] = ("Claude", "claude")
        elif ident == "codex":
            padrao["codex"] = ("Codex", "codex")
        elif ident == "antigravity":
            numero = maestri_uso._numero_agy(nome)
            if numero:
                padrao["agy"] = (numero, "antigravity")
        elif ident.startswith("account-"):
            chave = _uuid_hex(ident[len("account-"):])
            if not chave:
                continue
            if nome.lower() == "codex":
                por_id[chave] = ("codex", "Codex", ident)
            elif maestri_uso._codex_extra(nome):
                por_id[chave] = ("codex", maestri_uso._codex_extra(nome), ident)
            else:
                numero = maestri_uso._numero_agy(nome)
                if numero:
                    por_id[chave] = ("agy", numero, ident)
    return por_id, padrao


def _resolver_conta(ferramenta, account_id, por_id, padrao):
    """Retorna (rotulo, provider_id) ou (None, None) se a atribuição não puder ser confirmada.

    Só accountId realmente ausente (None) usa a conta padrão do CLI. Qualquer valor explícito
    (inclusive vazio, malformado, ausente no status, desabilitado, proibido ou de outra ferramenta)
    fica sem atribuição confirmada (None, None).
    """
    if account_id is None:
        pad = padrao.get(ferramenta)
        return pad if pad else (None, None)
    chave = _uuid_hex(account_id)
    if chave is None:
        return None, None
    achado = por_id.get(chave)
    if achado and achado[0] == ferramenta:
        return achado[1], achado[2]
    return None, None


def descobrir_agentes(workspaces=WORKSPACES_PADRAO, pasta_workspaces=None, arquivo_status=None):
    """Lê todos os workspaces alvo do Maestri e devolve (agentes, erro).

    Exige leitura válida de todos os workspaces alvo. Se qualquer um deles estiver ausente ou
    ilegível, devolve (None, motivo) — workspace alheio não conta. Um snapshot completo válido
    sem agentes devolve ([], None).
    Detecta homônimos em TODOS os workspaces (inclusive fora dos dois alvo).
    """
    raiz = Path(pasta_workspaces) if pasta_workspaces else DIR_WORKSPACES
    if not raiz.is_dir():
        return None, "pasta de workspaces do Maestri não encontrada"
    ordem_ws = {unicodedata.normalize("NFC", ws): idx for idx, ws in enumerate(workspaces)}
    por_id, padrao = contas_do_status(arquivo_status)

    encontrados = []
    workspaces_alvo_lidos = set()
    nos_vistos = set()
    # Conta ocorrências de cada nome em TODOS os workspaces (inclusive fora dos dois alvo).
    ocorrencias_globais = {}
    ocorrencias_no_ws = {}

    for ws_file in sorted(raiz.glob("*/workspace.json")):
        try:
            dados = json.loads(ws_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(dados, dict):
            continue
        payload = dados.get("payload")
        if not isinstance(payload, dict) or not isinstance(payload.get("nodes"), list):
            continue
        ws_nome = unicodedata.normalize("NFC", str(dados.get("name") or payload.get("name") or "").strip())
        ws_dir = str(ws_file.parent.resolve())
        no_recorte = ws_nome in ordem_ws
        if no_recorte:
            workspaces_alvo_lidos.add(ws_nome)

        for idx_node, node in enumerate(payload.get("nodes") or []):
            if not isinstance(node, dict):
                continue
            term = ((node.get("content") or {}).get("terminal") or {}).get("_0")
            if not isinstance(term, dict):
                continue
            nome_bruto = str(term.get("name") or "").strip()
            nome_base = nome_exibicao(nome_bruto, ws_nome)
            if not nome_base:
                continue
            node_id = node.get("id")
            chave_no = (ws_dir, node_id if node_id else ("idx", idx_node))
            slug_base = comum.slug(nome_base)
            ocorrencias_globais.setdefault(slug_base, set()).add(chave_no)
            ocorrencias_no_ws.setdefault((ws_dir, slug_base), set()).add(chave_no)

            if not no_recorte:
                continue
            ferramenta = FERRAMENTA_DO_AGENT_TYPE.get(term.get("agentType"))
            if not ferramenta:
                continue
            if chave_no in nos_vistos:
                continue
            nos_vistos.add(chave_no)

            rotulo, provider_id = _resolver_conta(ferramenta, term.get("accountId"), por_id, padrao)
            conta = ("%s · Gemini" % rotulo if ferramenta == "agy" else rotulo) if rotulo else None
            # Identidade estável por provider_id (modelo/pool vem depois da identidade, nunca do rótulo).
            if provider_id:
                grupo_cota = "%s · Gemini" % provider_id if ferramenta == "agy" else provider_id
            else:
                grupo_cota = None

            encontrados.append((
                ordem_ws[ws_nome],
                slug_base,
                str(node_id or idx_node),
                {
                    "nome": nome_base,
                    "nome_curto": nome_base,
                    "terminal_maestri": nome_bruto,
                    "sufixo_divergente": tem_sufixo_divergente(nome_bruto, ws_nome),
                    "workspace": ws_nome,
                    "workspace_dir": ws_dir,
                    "node_id": node_id,
                    "scrollback_file": term.get("scrollbackFile"),
                    "ferramenta": ferramenta,
                    "account_id": term.get("accountId"),
                    "conta_provider_id": provider_id,
                    "homonimo": False,
                    "homonimo_no_workspace": False,
                    "modelo": None,
                    "esforco": None,
                    "conta": conta,
                    "grupo_cota": grupo_cota,
                    "exibir_na_conta": True,
                },
            ))

    faltantes = [ws for ws in ordem_ws if ws not in workspaces_alvo_lidos]
    if faltantes:
        return None, "workspaces alvo indisponíveis: %s" % ", ".join(faltantes)

    encontrados.sort(key=lambda item: (item[0], item[1], item[2]))
    agentes = [item[3] for item in encontrados]

    # Marca homônimos (inclusive com workspaces fora do recorte) e desambigua duplicados no recorte.
    por_slug_recorte = {}
    for a in agentes:
        s = comum.slug(a["nome_curto"])
        por_slug_recorte.setdefault(s, []).append(a)
        if len(ocorrencias_globais.get(s, ())) > 1:
            a["homonimo"] = True
        if len(ocorrencias_no_ws.get((a["workspace_dir"], s), ())) > 1:
            a["homonimo_no_workspace"] = True

    for lista in por_slug_recorte.values():
        if len(lista) > 1:
            for a in lista:
                if a["homonimo_no_workspace"]:
                    sufixo = str(a["node_id"])[:8] if a.get("node_id") else a["workspace"]
                    a["nome"] = "%s (%s · %s)" % (a["nome_curto"], a["workspace"], sufixo)
                else:
                    a["nome"] = "%s (%s)" % (a["nome_curto"], a["workspace"])

    return agentes, None


def agentes_dos_workspaces(workspaces=WORKSPACES_PADRAO, pasta_workspaces=None, arquivo_status=None):
    """Atalho que devolve a lista de agentes (ou [] em erro)."""
    agentes, _ = descobrir_agentes(workspaces=workspaces, pasta_workspaces=pasta_workspaces, arquivo_status=arquivo_status)
    return agentes or []
