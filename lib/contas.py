# -*- coding: utf-8 -*-
"""Cota das contas, lida do que o próprio Maestri já mediu (lib/maestri_uso.py), sem rodar CLI nenhuma.

Nenhum comando `claude`, `codex` ou `agy` é executado aqui: as consultas por CLI abriam Keychain e login do
Google. Este módulo só traduz a foto de contas (formato do dashboard de cotas de fbtostadev, pasta cotas/,
licença MIT, origem em cotas/ORIGEM.txt) para as leituras de cota por grupo (lib/cotas.py, o mesmo lugar em
que a sonda entra) e para os cards da página.
"""
import re
import json
import sys
import time
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ / "cotas") not in sys.path:
    sys.path.insert(0, str(RAIZ / "cotas"))

import backend      # noqa: E402  (cotas/backend.py, de fbtostadev)
import cota_direta  # noqa: E402  (lib/cota_direta.py)
import maestri_uso  # noqa: E402  (lib/maestri_uso.py)

FERRAMENTA = {"codex": "codex", "claude": "claude", "antigravity": "agy"}       # harness -> ferramenta do mapa
NOME = {"codex": "Codex", "claude": "Claude Code", "antigravity": "Antigravity"}
INTERVALOS = dict(backend.INTERVALS)           # segundos entre consultas, por harness
POOL_DO_SUFIXO = (("Gemini", "gemini"), ("Claude/GPT", "3p"))    # grupo do painel -> pool do Antigravity
JANELA_MIN = {"5h": 300, "semana": 10080}
PROVISORIA_FOLGA_S = 60                        # folga, em segundos, para dizer que o período ainda não começou


class Contas:
    """As contas do painel, lidas do que o próprio Maestri já mediu (lib/maestri_uso.py).

    Não roda `claude`, `codex` nem `agy`, e não toca em Keychain, navegador ou casa antiga de conta: as
    consultas por CLI (CasasDoAntigravity, consultar_casa) abriam o login do Google pedindo senha. O Maestri
    mantém o uso de cada conta atualizado; aqui só se lê o arquivo dele a cada passada."""

    def __init__(self, mapa, raiz_do_maestri=None, coletor=None, leitor_de_processos=None, casas=None):
        self.mapa = mapa
        self._foto = {"workspace": {}, "accounts": []}
        self.leitor = cota_direta.LeitorDireto()

    def atualizar(self, esperar=False):
        # A cota é da conta: pergunta ao provedor, conta por conta, em segundo plano (a cada 5 min).
        # O que o Maestri já mediu continua valendo como reserva e quando for mais novo.
        self.leitor.atualizar_se_for_hora(esperar=esperar)
        self._foto = maestri_uso.foto(self.mapa, diretas=self.leitor.foto())

    def foto(self):
        return self._foto

    def fechar(self):
        pass


# ---------------------------------------------------------------- tradução para o painel

def arredondar_minuto(epoch):
    if not isinstance(epoch, (int, float)):
        return epoch
    return round(float(epoch) / 60) * 60


def renova_pt(epoch, agora):
    """epoch -> '16h19' (hoje) ou '13/10 às 09h59', o formato que a sonda já usava."""
    if epoch is None:
        return None
    try:
        momento = datetime.fromtimestamp(arredondar_minuto(epoch)).astimezone()
        hoje = datetime.fromtimestamp(float(agora)).astimezone()
    except (TypeError, ValueError, OverflowError, OSError):
        return None
    hora = "%02dh%02d" % (momento.hour, momento.minute)
    return hora if momento.date() == hoje.date() else "%02d/%02d às %s" % (momento.day, momento.month, hora)


def pct(janela):
    if not isinstance(janela, dict) or not isinstance(janela.get("used_percent"), (int, float)):
        return None
    return max(0, min(100, int(round(janela["used_percent"]))))


def base_do_grupo(grupo):
    """'k@example.com · Gemini' -> 'k@example.com'; 'Claude Max 5x' fica como está."""
    return grupo.rsplit(" · ", 1)[0] if " · " in grupo else grupo


def janela_provisoria(usado_pct, renova_epoch, lido_em_epoch, janela_min):
    """True quando o período ainda não começou: uso zero e hora de renovar colada em "leitura + duração".

    Sem uso, a fonte não tem um período de verdade e só projeta um a partir de agora; o card mostra "Ainda sem uso"
    em vez de um relógio que não existe. É o mesmo critério do quota-board em Node (provisional, em board.js)."""
    if usado_pct != 0 or isinstance(usado_pct, bool):
        return False
    if not isinstance(renova_epoch, (int, float)) or not isinstance(lido_em_epoch, (int, float)):
        return False
    return abs(renova_epoch - (lido_em_epoch + janela_min * 60)) <= PROVISORIA_FOLGA_S


def agentes_da_conta(conta, mapa):
    """Os agentes do mapa cujo terminal está nesta conta, na ordem do mapa."""
    nomes = set(conta.get("terminals") or [])
    ferramenta = FERRAMENTA.get(conta.get("harness"))
    return [v for v in mapa["agentes"] if v["nome"] in nomes and v.get("ferramenta") == ferramenta]


def _provider_id_da_conta(conta):
    ident = conta.get("id") or ""
    if ident.startswith("maestri:"):
        return ident[len("maestri:"):] or None
    return None


def _usa_identidade_de_provedor(conta, mapa):
    pid = _provider_id_da_conta(conta)
    if not pid:
        return False
    agentes = (mapa or {}).get("agentes") or []
    return any("conta_provider_id" in v for v in agentes)


def janelas_da_conta(conta, mapa):
    """As janelas de cota desta conta, por grupo do painel, na ordem dos cards.

    {grupo: {"rotulo": sufixo ou None, "5h": janela|None, "semana": janela|None, "so_semana": bool}}
    Quando o mapa vem do time real (`conta_provider_id`), as chaves usam o `provider_id` estável
    da conta com o modelo/pool acrescentado depois (ex.: `account-1111 · Gemini`), sem nunca
    derivar chave do rótulo.
    """
    vs = agentes_da_conta(conta, mapa)
    pools = {p.get("id"): p for p in (conta.get("pools") or []) if isinstance(p, dict)}
    grupos = {}
    usa_pid = _usa_identidade_de_provedor(conta, mapa)
    pid = _provider_id_da_conta(conta) if usa_pid else None

    if conta.get("harness") == "antigravity":
        if pid:
            bases = [pid]
        else:
            bases = []
            for v in vs:
                base = base_do_grupo(v["grupo_cota"])
                if base not in bases:
                    bases.append(base)
            if not bases:
                bases = [conta.get("email") or NOME["antigravity"]]
        for base in bases:
            for sufixo, pool in POOL_DO_SUFIXO:
                p = pools.get(pool) or {}
                grupos["%s · %s" % (base, sufixo)] = {"rotulo": sufixo, "5h": p.get("five_hour"),
                                                       "semana": p.get("weekly"), "so_semana": False}
        return grupos
    principal = next(iter(conta.get("pools") or []), None) or {}
    if pid:
        chaves = [pid]
    else:
        chaves = []
        for v in vs:
            if v["grupo_cota"] not in chaves:
                chaves.append(v["grupo_cota"])
        if not chaves and conta.get("harness") == "codex" and re.fullmatch(r"Codex \d+", conta.get("email") or ""):
            chaves = [conta["email"]]       # conta sem terminal: o card leva o nome dela, sem misturar com a outra
        if not chaves:
            chaves = [NOME.get(conta.get("harness"), "conta")]
    for grupo in chaves:
        grupos[grupo] = {"rotulo": None, "5h": principal.get("five_hour"), "semana": principal.get("weekly"),
                         "so_semana": False}
    escopos = principal.get("scoped") if isinstance(principal.get("scoped"), dict) else {}
    for v in vs:
        modelo = v.get("semanal_do_modelo")
        if modelo:
            base_escopo = pid or v["grupo_cota"]
            grupo = "%s · %s" % (base_escopo, modelo)
            if grupo not in grupos:
                grupos[grupo] = {"rotulo": modelo, "5h": None, "semana": escopos.get(modelo), "so_semana": True}
    return grupos


def leituras_para_cotas(foto, mapa, agora):
    """{grupo: leitura} no formato das leituras da sonda (estado["sondas"]), só com o que a CLI observou.

    Entra em lib/cotas.py pela mesma regra da sonda: vale a leitura mais recente do grupo.
    """
    leituras = {}
    for conta in (foto or {}).get("accounts") or []:
        observado = conta.get("observed_at")
        if not isinstance(observado, (int, float)):
            continue
        for grupo, j in janelas_da_conta(conta, mapa).items():
            cinco, semana = j["5h"], j["semana"]
            if cinco is None and semana is None:
                continue
            cinco_epoch = arredondar_minuto((cinco or {}).get("resets_at"))
            semana_epoch = arredondar_minuto((semana or {}).get("resets_at"))
            leituras[grupo] = {
                "lido_em": int(observado),
                "origem": "cli",
                "terminal": NOME.get(conta.get("harness"), "CLI"),      # a "fonte" que a página mostra
                "sessao_5h_pct": pct(cinco),
                "semanal_pct": pct(semana),
                "renova_sessao": renova_pt(cinco_epoch, agora),
                "renova_semanal": renova_pt(semana_epoch, agora),
                "renova_sessao_epoch": cinco_epoch,
                "renova_semanal_epoch": semana_epoch,
            }
    return leituras


def _posicao(conta, mapa):
    nomes = [v["nome"] for v in mapa["agentes"]]
    posicoes = [nomes.index(v["nome"]) for v in agentes_da_conta(conta, mapa)]
    return (min(posicoes) if posicoes else len(nomes), conta.get("harness") or "", conta.get("id") or "")


def _sem_fantasmas(contas):
    """Terminal cuja conta a descoberta não conseguiu provar (processo sumiu no meio da leitura,
    ou dois processos com identidades diferentes no mesmo terminal) vira, no painel original, uma
    conta à parte sem e-mail, sem pasta e sem dado: um card vazio que pisca. Aqui ele não vira card.
    No Claude Code, que só tem uma conta nesta máquina, o terminal entra no card dessa conta."""
    provadas = [c for c in contas if c.get("account_dirs") or c.get("email")]
    fantasmas = [c for c in contas if not (c.get("account_dirs") or c.get("email"))]
    for f in fantasmas:
        donos = [c for c in provadas if c.get("harness") == f.get("harness")]
        if f.get("harness") == "claude" and len(donos) == 1:
            donos[0]["terminals"] = sorted(set(donos[0].get("terminals") or []) | set(f.get("terminals") or []))
    return provadas


def cartoes(foto, mapa, grupos_do_painel, agora, leituras=None):
    """Um card por conta, com uma barra por janela de cota, pronto para a página.

    O número de cada barra é o do grupo resolvido pelo painel (lib/cotas.py): a leitura mais recente
    do grupo, venha da CLI ou da tela. Assim o card e a tabela nunca discordam. A hora de renovar
    vem da CLI quando ela tem a conta; senão, da última leitura que a trouxe.
    """
    lista = []
    contas_validas = sorted(_sem_fantasmas((foto or {}).get("accounts") or []), key=lambda c: _posicao(c, mapa))
    # Quando duas contas distintas compartilham o mesmo rótulo de grupo (ex.: login padrão "Codex" e conta
    # explícita "Codex"), cada card usa a própria janela da CLI para não misturar as barras.
    contagem_grupos = {}
    janelas_por_conta = []
    for conta in contas_validas:
        janelas = janelas_da_conta(conta, mapa)
        janelas_por_conta.append(janelas)
        for g in janelas:
            contagem_grupos[g] = contagem_grupos.get(g, 0) + 1
    for conta, janelas in zip(contas_validas, janelas_por_conta):
        harness = conta.get("harness")
        vs = agentes_da_conta(conta, mapa)
        titular = vs[0] if len(vs) == 1 else {}
        leitura = (leituras or {}).get(titular.get("nome"), {})
        observado = conta.get("observed_at") if isinstance(conta.get("observed_at"), (int, float)) else None
        barras = []
        sem_rotulo = [g for g, jj in janelas.items() if not jj["rotulo"]]
        for grupo, j in janelas.items():
            compartilhado = contagem_grupos.get(grupo, 0) > 1
            g = None if compartilhado else (grupos_do_painel.get(grupo) if isinstance(grupos_do_painel, dict) else None)
            g = g if isinstance(g, dict) else {}
            for tipo in ("5h", "semana"):
                if tipo == "5h" and j.get("so_semana"):
                    continue
                janela = j.get(tipo)
                campo = "sessao_5h_pct" if tipo == "5h" else "semanal_pct"
                barra = {"grupo": grupo, "tipo": tipo,
                         # a aba do card: "Gemini", "Claude/GPT", o modelo da semanal própria; vazio no grupo principal
                         "grupo_rotulo": j["rotulo"] or (grupo if len(sem_rotulo) > 1 else ""),
                         "rotulo": ("5h" if tipo == "5h" else "Semana") + (" · " + j["rotulo"] if j["rotulo"] else ""),
                         "usado_pct": None, "renova_epoch": None, "janela_min": JANELA_MIN[tipo],
                         "origem": None, "evidencia": None, "lido_em_epoch": None, "fonte": None,
                         "membros": list(g.get("membros") or [v["nome"] for v in vs])}
                if g.get("fonte") and g.get(campo) is not None:
                    barra.update(usado_pct=g[campo], origem=g.get("origem"), evidencia=g.get("evidencia"),
                                 lido_em_epoch=g.get("lido_em_epoch"), fonte=g.get("fonte"))
                elif janela is not None and observado is not None:
                    barra.update(usado_pct=pct(janela), origem="cli", evidencia="cli",
                                 lido_em_epoch=int(observado), fonte=NOME.get(harness))
                renova = janela.get("resets_at") if (janela is not None and observado is not None) else None
                if renova is None:
                    renova = g.get("renova_sessao_epoch" if tipo == "5h" else "renova_semanal_epoch")
                renova = arredondar_minuto(renova)
                barra["renova_epoch"] = renova if isinstance(renova, (int, float)) else None
                # "não começou" só vale se o número da barra é desta mesma consulta: o uso lido na tela, ou numa
                # consulta anterior, não se junta com o período que esta janela descreve
                mesma_consulta = (janela is not None and observado is not None and barra["origem"] == "cli"
                                  and barra["lido_em_epoch"] == int(observado))
                nao_comecou = mesma_consulta and bool(janela.get("sem_periodo")) and barra["usado_pct"] == 0
                if nao_comecou:
                    barra["renova_epoch"] = None        # a hora guardada era de um período anterior
                barra["provisorio"] = nao_comecou or (mesma_consulta and janela.get("resets_at") is not None
                    and janela_provisoria(barra["usado_pct"], barra["renova_epoch"], observado, barra["janela_min"]))
                barras.append(barra)
        if _usa_identidade_de_provedor(conta, mapa):
            titulo = conta.get("email") or NOME.get(harness, "conta")
        else:
            titulo = base_do_grupo(next(iter(janelas))) if janelas else NOME.get(harness, "conta")
        lista.append({
            "id": conta.get("id"),
            "ferramenta": FERRAMENTA.get(harness, harness),
            "ferramenta_nome": NOME.get(harness, harness),
            "titulo": titulo,
            "email": conta.get("email"),
            "plano": conta.get("plan"),
            "agentes": [v["nome"] for v in vs],
            "terminais": list(conta.get("terminals") or []),
            "modelo": conta.get("model") or leitura.get("modelo"),
            "esforco": conta.get("effort") or leitura.get("esforco"),
            "consultando": bool(conta.get("querying")),
            "erro": conta.get("error"),
            "erro_detalhe": conta.get("error_detail"),
            "situacao": conta.get("status"),
            "fonte": conta.get("fonte"),
            "aviso": conta.get("aviso"),
            "lido_em_epoch": int(observado) if observado is not None else None,
            "proxima_consulta_epoch": conta.get("next_refresh_at"),
            "keychain_limitado": bool(conta.get("keychain_limited")),
            "barras": barras,
        })
    return lista


def para_a_pagina(foto, mapa, grupos_do_painel, agora, consultadas=True, leituras=None):
    """O bloco "contas" do dados.json."""
    if not consultadas or foto is None:
        return {"consultadas": False, "erro": None, "canvas": None, "intervalos_s": INTERVALOS, "lista": []}
    erro = foto.get("discovery_error")
    return {
        "consultadas": True,
        "erro": "não foi possível ler os terminais do canvas; última lista mantida" if erro else None,
        "canvas": (foto.get("workspace") or {}).get("name"),
        "intervalos_s": INTERVALOS,
        "lista": cartoes(foto, mapa, grupos_do_painel, agora, leituras=leituras),
    }
