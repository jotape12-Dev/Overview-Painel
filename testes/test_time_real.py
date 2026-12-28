# -*- coding: utf-8 -*-
"""Testes do painel com time e contas reais (.maestri/tarefas/2026-12-28-painel-time-real.md).

Cobre os critérios 1–4:
  1. Lista de agentes gerada dos workspaces 'Frila · Engenharia' e 'Frila · Direção e Produto',
     sem shells; agente excluído some e novo aparece sem editar arquivo.
  2. Cada card de cota (Claude, Codex, Codex 2 e cada agy) lista quem usa aquela conta agora.
  3. Modelo só quando lido da tela; senão None no JSON e 'não lido' na página (nunca do agents.json).
  4. Missão com mais de 24 h (tanto do quadro.json quanto do fila.json) não aparece como atual.
"""
import importlib.machinery
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "lib"))

import contas        # noqa: E402
import cotas         # noqa: E402
import leitor        # noqa: E402
import maestri_time  # noqa: E402
import maestri_uso   # noqa: E402


def carregar_coletor():
    caminho = str(RAIZ / "coletor")
    loader = importlib.machinery.SourceFileLoader("coletor_mod", caminho)
    spec = importlib.util.spec_from_loader("coletor_mod", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


STATUS_EXEMPLO = {
    "providers": [
        {
            "id": "claude", "name": "Claude Code", "enabled": True, "state": "ready", "plan": "pro",
            "lastSuccessAt": "2026-12-28T13:40:00Z",
            "meters": [{"id": "plan", "windows": [
                {"durationSeconds": 18000, "usedPercent": 20, "resetsAt": "2026-12-28T18:00:00Z"},
                {"durationSeconds": 604800, "usedPercent": 40, "resetsAt": "2027-01-03T18:00:00Z"},
            ]}],
        },
        {
            "id": "codex", "name": "NÃO USAR", "enabled": True, "state": "ready", "plan": "plus",
            "lastSuccessAt": "2026-12-28T13:40:00Z",
            "meters": [{"id": "codex", "windows": [
                {"durationSeconds": 18000, "usedPercent": 99, "resetsAt": "2026-12-28T18:00:00Z"},
            ]}],
        },
        {
            "id": "account-aaaaaaaa000040008000000000000002", "name": "Codex", "enabled": True,
            "state": "ready", "plan": "plus", "lastSuccessAt": "2026-12-28T13:40:00Z",
            "meters": [{"id": "codex", "windows": [
                {"durationSeconds": 18000, "usedPercent": 35, "resetsAt": "2026-12-28T18:00:00Z"},
                {"durationSeconds": 604800, "usedPercent": 50, "resetsAt": "2027-01-03T18:00:00Z"},
            ]}],
        },
        {
            "id": "account-aaaaaaaa000040008000000000000001", "name": "Codex 2", "enabled": True,
            "state": "ready", "plan": "plus", "lastSuccessAt": "2026-12-28T13:40:00Z",
            "meters": [{"id": "codex", "windows": [
                {"durationSeconds": 18000, "usedPercent": 15, "resetsAt": "2026-12-28T18:00:00Z"},
                {"durationSeconds": 604800, "usedPercent": 10, "resetsAt": "2027-01-03T18:00:00Z"},
            ]}],
        },
        {
            "id": "antigravity", "name": "Agyx1", "enabled": True, "state": "ready",
            "lastSuccessAt": "2026-12-28T13:40:00Z",
            "meters": [{"label": "Gemini Models", "windows": [
                {"durationSeconds": 18000, "usedPercent": 10, "resetsAt": "2026-12-28T18:00:00Z"},
                {"durationSeconds": 604800, "usedPercent": 5, "resetsAt": "2027-01-03T18:00:00Z"},
            ]}],
        },
        {
            "id": "account-aaaaaaaa000040008000000000000003", "name": "Agy2", "enabled": True, "state": "ready",
            "lastSuccessAt": "2026-12-28T13:40:00Z",
            "meters": [{"label": "Gemini Models", "windows": [
                {"durationSeconds": 18000, "usedPercent": 25, "resetsAt": "2026-12-28T18:00:00Z"},
                {"durationSeconds": 604800, "usedPercent": 12, "resetsAt": "2027-01-03T18:00:00Z"},
            ]}],
        },
        {
            "id": "account-aaaaaaaa000040008000000000000004", "name": "agy3", "enabled": True, "state": "ready",
            "lastSuccessAt": "2026-12-28T13:40:00Z",
            "meters": [{"label": "Gemini Models", "windows": [
                {"durationSeconds": 18000, "usedPercent": 30, "resetsAt": "2026-12-28T18:00:00Z"},
                {"durationSeconds": 604800, "usedPercent": 18, "resetsAt": "2027-01-03T18:00:00Z"},
            ]}],
        },
    ]
}


def _no_terminal(nome, agent_type, account_id=None, node_id=None, scrollback_file="sb.json"):
    no = {
        "content": {
            "terminal": {
                "_0": {
                    "name": nome,
                    "agentType": agent_type,
                    "accountId": account_id,
                    "scrollbackFile": scrollback_file,
                }
            }
        }
    }
    if node_id is not None:
        no["id"] = node_id
    return no


class TimeRealDosWorkspaces(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="painel-time-real-"))
        self.ws_dir = self.tmp / "workspaces"
        self.ws_dir.mkdir()
        self.status_file = self.tmp / "status.json"
        self.status_file.write_text(json.dumps(STATUS_EXEMPLO), encoding="utf-8")

        self._gravar_ws("ws-eng", "Frila · Engenharia", [
            _no_terminal("Âncora", "codex", "AAAAAAAA-0000-4000-8000-000000000001"),
            _no_terminal("Prumo", "codex", "AAAAAAAA-0000-4000-8000-000000000001"),
            _no_terminal("Lupa", "codex", "AAAAAAAA-0000-4000-8000-000000000002"),
            _no_terminal("Cinzel", "codex", "AAAAAAAA-0000-4000-8000-000000000002"),
            _no_terminal("Malho", "antigravity_cli", "AAAAAAAA-0000-4000-8000-000000000003"),
            _no_terminal("Bigorna @ Frila · Engenharia", "antigravity_cli", "AAAAAAAA-0000-4000-8000-000000000004"),
            _no_terminal("Torno", "antigravity_cli", None),
        ])
        self._gravar_ws("ws-dir", "Frila · Direção e Produto", [
            _no_terminal("Marika", "claude_code", None),
            _no_terminal("Shell", "generic_shell", None),
            _no_terminal("Espelho", "generic_shell", None),
            _no_terminal("Painel", "generic_shell", None),
            _no_terminal("OpenBot", "generic_shell", None),
        ])
        self._gravar_ws("ws-outro", "Carreira", [
            _no_terminal("Forja", "codex", "AAAAAAAA-0000-4000-8000-000000000001"),
            _no_terminal("Mira", "claude_code", None),
        ])

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _gravar_ws(self, pasta, nome, nodes):
        d = self.ws_dir / pasta
        d.mkdir(exist_ok=True)
        (d / "workspace.json").write_text(
            json.dumps({"name": nome, "payload": {"name": nome, "nodes": nodes}}),
            encoding="utf-8",
        )

    def test_criterio_1_lista_agentes_dos_dois_workspaces_sem_shells_e_reage_a_adicao_e_remocao(self):
        agentes = maestri_time.agentes_dos_workspaces(
            pasta_workspaces=self.ws_dir,
            arquivo_status=self.status_file,
        )
        nomes = [a["nome"] for a in agentes]
        self.assertEqual(nomes, ["Marika", "Âncora", "Bigorna", "Cinzel", "Lupa", "Malho", "Prumo", "Torno"])
        for proibido in ("Shell", "Espelho", "Painel", "OpenBot", "Forja", "Mira"):
            self.assertNotIn(proibido, nomes)
        bigorna = next(a for a in agentes if a["nome"] == "Bigorna")
        self.assertEqual(bigorna["terminal_maestri"], "Bigorna @ Frila · Engenharia")
        for a in agentes:
            self.assertIsNone(a["modelo"])
            self.assertIsNone(a["esforco"])

        # Exclui Cinzel e adiciona NovoBot sem editar agents.json: próxima chamada já reflete.
        self._gravar_ws("ws-eng", "Frila · Engenharia", [
            _no_terminal("Âncora", "codex", "AAAAAAAA-0000-4000-8000-000000000001"),
            _no_terminal("NovoBot", "antigravity_cli", None),
        ])
        agentes2 = maestri_time.agentes_dos_workspaces(
            pasta_workspaces=self.ws_dir,
            arquivo_status=self.status_file,
        )
        nomes2 = [a["nome"] for a in agentes2]
        self.assertEqual(nomes2, ["Marika", "Âncora", "NovoBot"])
        self.assertNotIn("Cinzel", nomes2)

    def test_criterio_2_cards_de_cota_listam_quem_usa_cada_conta_inclusive_codex_codex2_e_cada_agy(self):
        agentes = maestri_time.agentes_dos_workspaces(
            pasta_workspaces=self.ws_dir,
            arquivo_status=self.status_file,
        )
        mapa = {"workspace": "FRILA", "agentes": agentes, "repos": []}
        agora = datetime.fromisoformat("2026-12-28T13:45:00+00:00").timestamp()
        foto = maestri_uso.foto(mapa, arquivo=self.status_file, agora=agora)
        cards = contas.cartoes(foto, mapa, {}, agora)
        por_email = {c["email"]: c["agentes"] for c in cards}

        self.assertEqual(por_email["Claude"], ["Marika"])
        self.assertEqual(por_email["Codex"], ["Cinzel", "Lupa"])
        self.assertEqual(por_email["Codex 2"], ["Âncora", "Prumo"])
        self.assertEqual(por_email["agyx1"], ["Torno"])
        self.assertEqual(por_email["agy2"], ["Malho"])
        self.assertEqual(por_email["agy3"], ["Bigorna"])
        self.assertNotIn("NÃO USAR", por_email)

    def test_criterio_3_modelo_so_da_tela_nunca_do_mapa_e_pagina_mostra_nao_lido(self):
        coletor = carregar_coletor()
        mapa = {
            "workspace": "FRILA",
            "repos": [],
            "agentes": [
                {"nome": "Âncora", "ferramenta": "codex", "modelo": "ModeloVelhoDoJson", "esforco": "high",
                 "conta": "Codex 2", "grupo_cota": "Codex 2"},
                {"nome": "Torno", "ferramenta": "agy", "modelo": "OutroVelho", "esforco": "low",
                 "conta": "agyx1 · Gemini", "grupo_cota": "agyx1 · Gemini"},
            ],
        }
        lido_com_modelo = leitor.sem_leitura("codex", "sem leitura")
        lido_com_modelo["leitura"] = "ok"
        lido_com_modelo["estado"] = "ocioso"
        lido_com_modelo["modelo"] = "GPT-6.2-Sol"
        lido_com_modelo["esforco"] = "medium"
        leituras = {
            "Âncora": lido_com_modelo,
            "Torno": leitor.sem_leitura("agy", "sem leitura"),
        }
        estado_cotas = cotas.estado_vazio()
        cotas_passada = cotas.atualizar(estado_cotas, mapa, leituras, 1798476000)
        estado_prs = coletor.EstadoDosPrs(mapa, consultar=False)
        fio_sonda = SimpleNamespace(
            ligada=False,
            sonda=SimpleNamespace(sondas=[], foto=lambda: ({}, {}, {}, set())),
        )
        args = SimpleNamespace(intervalo=20, intervalo_prs=180, intervalo_sonda=300, telas="teste")

        old_quadro = os.environ.get("PAINEL_QUADRO")
        old_fila = os.environ.get("PAINEL_FILA")
        try:
            os.environ["PAINEL_QUADRO"] = str(self.tmp / "quadro-vazio.json")
            os.environ["PAINEL_FILA"] = str(self.tmp / "fila-vazia.json")
            dados = coletor.montar(mapa, leituras, estado_prs, cotas_passada, fio_sonda, args)
        finally:
            if old_quadro is None:
                os.environ.pop("PAINEL_QUADRO", None)
            else:
                os.environ["PAINEL_QUADRO"] = old_quadro
            if old_fila is None:
                os.environ.pop("PAINEL_FILA", None)
            else:
                os.environ["PAINEL_FILA"] = old_fila

        por_nome = {a["nome"]: a for a in dados["agentes"]}
        self.assertEqual(por_nome["Âncora"]["modelo"], "GPT-6.2-Sol")
        self.assertTrue(por_nome["Âncora"]["modelo_lido_da_tela"])
        self.assertIsNone(por_nome["Torno"]["modelo"])
        self.assertFalse(por_nome["Torno"]["modelo_lido_da_tela"])
        self.assertIsNone(por_nome["Torno"]["esforco"])

        # Confere celAgente() em publico/index.html: sem modelo lido da tela, exibe "não lido".
        html = (RAIZ / "publico" / "index.html").read_text(encoding="utf-8")
        self.assertIn('var modelo = modeloLido || "não lido";', html)
        if shutil.which("node"):
            inicio = html.index("function celAgente(v)")
            fim = html.index("function celEstado(v)", inicio)
            trecho = html[inicio:fim]
            script = (
                "function esc(s) { return String(s || ''); }\n"
                + trecho
                + "\nconsole.log(JSON.stringify({\n"
                + "  sem: celAgente({nome:'Torno', ferramenta:'agy', ferramenta_nome:'Antigravity', modelo:null, modelo_lido_da_tela:false, esforco:null, conta:'agyx1 · Gemini'}),\n"
                + "  com: celAgente({nome:'Âncora', ferramenta:'codex', ferramenta_nome:'Codex', modelo:'GPT-6.2-Sol', modelo_lido_da_tela:true, esforco:'medium', conta:'Codex 2'})\n"
                + "}));\n"
            )
            res = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
            saida = json.loads(res.stdout)
            self.assertIn("Antigravity · não lido", saida["sem"])
            self.assertIn("Codex · GPT-6.2-Sol medium", saida["com"])

    def test_criterio_4_missao_da_fila_com_mais_de_24h_nao_aparece_como_atual(self):
        coletor = carregar_coletor()
        agora = datetime.now().astimezone()
        mapa = {
            "workspace": "FRILA",
            "repos": [],
            "agentes": [
                {"nome": "Bigorna", "ferramenta": "agy", "conta": "agy3 · Gemini", "grupo_cota": "agy3 · Gemini"},
                {"nome": "Torno", "ferramenta": "agy", "conta": "agyx1 · Gemini", "grupo_cota": "agyx1 · Gemini"},
            ],
        }
        leituras = {
            "Bigorna": leitor.sem_leitura("agy", "sem leitura"),
            "Torno": leitor.sem_leitura("agy", "sem leitura"),
        }
        estado_cotas = cotas.estado_vazio()
        cotas_passada = cotas.atualizar(estado_cotas, mapa, leituras, agora.timestamp())
        estado_prs = coletor.EstadoDosPrs(mapa, consultar=False)
        fio_sonda = SimpleNamespace(
            ligada=False,
            sonda=SimpleNamespace(sondas=[], foto=lambda: ({}, {}, {}, set())),
        )
        args = SimpleNamespace(intervalo=20, intervalo_prs=180, intervalo_sonda=300, telas="teste")

        fila_velha = {
            "versao": 1,
            "editado_em": (agora - timedelta(hours=30)).isoformat(timespec="seconds"),
            "proximo_id": 2,
            "tarefas": [{
                "id": 1,
                "titulo": "Remessa antiga de 09/12",
                "pr": None,
                "etapas": [{"nome": "Corrigir", "estado": "fazendo", "quem": "Bigorna", "esperando": None, "nota": None}],
            }],
        }
        quadro_misto = {
            "versao": 1,
            "editado_em": agora.isoformat(timespec="seconds"),
            "pendencias": [],
            "missoes": {
                "Bigorna": {
                    "missao": "Missão velha do quadro",
                    "situacao": "trabalhando",
                    "editado_em": (agora - timedelta(hours=25)).isoformat(timespec="seconds"),
                },
                "Torno": {
                    "missao": "Missão fresca de hoje",
                    "situacao": "trabalhando",
                    "editado_em": (agora - timedelta(hours=2)).isoformat(timespec="seconds"),
                },
            },
        }
        arq_fila = self.tmp / "fila.json"
        arq_quadro = self.tmp / "quadro.json"
        arq_fila.write_text(json.dumps(fila_velha), encoding="utf-8")
        arq_quadro.write_text(json.dumps(quadro_misto), encoding="utf-8")

        old_quadro = os.environ.get("PAINEL_QUADRO")
        old_fila = os.environ.get("PAINEL_FILA")
        try:
            os.environ["PAINEL_QUADRO"] = str(arq_quadro)
            os.environ["PAINEL_FILA"] = str(arq_fila)
            dados = coletor.montar(mapa, leituras, estado_prs, cotas_passada, fio_sonda, args)
        finally:
            if old_quadro is None:
                os.environ.pop("PAINEL_QUADRO", None)
            else:
                os.environ["PAINEL_QUADRO"] = old_quadro
            if old_fila is None:
                os.environ.pop("PAINEL_FILA", None)
            else:
                os.environ["PAINEL_FILA"] = old_fila

        por_nome = {a["nome"]: a for a in dados["agentes"]}
        self.assertIsNone(por_nome["Bigorna"]["missao"])
        self.assertEqual(por_nome["Torno"]["missao"]["texto"], "Missão fresca de hoje")
        self.assertEqual([f["nome"] for f in dados["frentes"]], ["Missão fresca de hoje"])

    def test_regressao_1a_account_id_explicito_invalido_desabilitado_ou_divergente_nao_contamina_padrao(self):
        status = json.loads(json.dumps(STATUS_EXEMPLO))
        status["providers"].append({
            "id": "account-aaaaaaaa000040008000000000000006",
            "name": "agy4",
            "enabled": False,
            "state": "ready",
            "lastSuccessAt": "2026-12-28T13:40:00Z",
            "meters": [],
        })
        self.status_file.write_text(json.dumps(status), encoding="utf-8")
        self._gravar_ws("ws-eng", "Frila · Engenharia", [
            _no_terminal("Torno", "antigravity_cli", None),  # sem accountId -> padrão agyx1
            _no_terminal("Desconhecido", "antigravity_cli", "AAAAAAAA-0000-4000-8000-000000000005"),  # ausente no status
            _no_terminal("Desabilitado", "antigravity_cli", "AAAAAAAA-0000-4000-8000-000000000006"),  # disabled
            _no_terminal("Divergente", "antigravity_cli", "AAAAAAAA-0000-4000-8000-000000000002"),  # accountId de Codex num agy
        ])
        agentes, erro = maestri_time.descobrir_agentes(
            pasta_workspaces=self.ws_dir,
            arquivo_status=self.status_file,
        )
        self.assertIsNone(erro)
        por_nome = {a["nome"]: a for a in agentes}
        self.assertEqual(por_nome["Torno"]["conta"], "agyx1 · Gemini")
        self.assertEqual(por_nome["Torno"]["conta_provider_id"], "antigravity")
        for nome in ("Desconhecido", "Desabilitado", "Divergente"):
            self.assertIsNone(por_nome[nome]["conta"], nome)
            self.assertIsNone(por_nome[nome]["conta_provider_id"], nome)

        # Nenhum deles contamina o card padrão agyx1 nem o card Codex.
        mapa = {"workspace": "FRILA", "agentes": agentes, "repos": []}
        agora = datetime.fromisoformat("2026-12-28T13:45:00+00:00").timestamp()
        foto = maestri_uso.foto(mapa, arquivo=self.status_file, agora=agora)
        cards = contas.cartoes(foto, mapa, {}, agora)
        por_email = {c["email"]: c["agentes"] for c in cards}
        self.assertEqual(por_email["agyx1"], ["Torno"])
        self.assertEqual(por_email["Codex"], [])

    def test_regressao_1b_codex_explicito_e_login_padrao_coexistem_com_identidades_e_cards_distintos(self):
        status = json.loads(json.dumps(STATUS_EXEMPLO))
        # Login padrão id="codex" habilitado e com nome "Codex" (não proibido), coexistindo com account-6678... também "Codex".
        status["providers"][1] = {
            "id": "codex", "name": "Codex", "enabled": True, "state": "ready", "plan": "plus",
            "lastSuccessAt": "2026-12-28T13:40:00Z",
            "meters": [{"id": "codex", "windows": [
                {"durationSeconds": 18000, "usedPercent": 88, "resetsAt": "2026-12-28T18:00:00Z"},
                {"durationSeconds": 604800, "usedPercent": 91, "resetsAt": "2027-01-03T18:00:00Z"},
            ]}],
        }
        self.status_file.write_text(json.dumps(status), encoding="utf-8")
        self._gravar_ws("ws-eng", "Frila · Engenharia", [
            _no_terminal("PadraoBot", "codex", None),
            _no_terminal("ExplicitoBot", "codex", "AAAAAAAA-0000-4000-8000-000000000002"),
        ])
        agentes, erro = maestri_time.descobrir_agentes(
            pasta_workspaces=self.ws_dir,
            arquivo_status=self.status_file,
        )
        self.assertIsNone(erro)
        mapa = {"workspace": "FRILA", "agentes": agentes, "repos": []}
        agora = datetime.fromisoformat("2026-12-28T13:45:00+00:00").timestamp()
        foto = maestri_uso.foto(mapa, arquivo=self.status_file, agora=agora)
        cards = contas.cartoes(foto, mapa, {}, agora)
        codex_cards = {c["id"]: c for c in cards if c["email"] == "Codex"}

        self.assertEqual(set(codex_cards.keys()), {"maestri:codex", "maestri:account-aaaaaaaa000040008000000000000002"})
        self.assertEqual(codex_cards["maestri:codex"]["agentes"], ["PadraoBot"])
        self.assertEqual(codex_cards["maestri:account-aaaaaaaa000040008000000000000002"]["agentes"], ["ExplicitoBot"])
        self.assertEqual(codex_cards["maestri:codex"]["barras"][0]["usado_pct"], 88)
        self.assertEqual(codex_cards["maestri:account-aaaaaaaa000040008000000000000002"]["barras"][0]["usado_pct"], 35)

    def test_regressao_2_snapshot_valido_vazio_limpa_agentes_e_cards_e_separa_de_erro_de_coleta(self):
        coletor = carregar_coletor()
        # Snapshot válido sem nenhum agente (só shells): limpa mapa['agentes'] e usuários dos cards.
        self._gravar_ws("ws-eng", "Frila · Engenharia", [_no_terminal("Shell", "generic_shell", None)])
        self._gravar_ws("ws-dir", "Frila · Direção e Produto", [_no_terminal("Painel", "generic_shell", None)])
        mapa = {
            "workspace": "FRILA",
            "repos": [],
            "agentes": [{"nome": "VelhoDoJson", "ferramenta": "codex", "conta": "Codex", "grupo_cota": "Codex"}],
        }
        _, erro = coletor.atualizar_agentes_reais(mapa, pasta_workspaces=self.ws_dir, arquivo_status=self.status_file)
        self.assertIsNone(erro)
        self.assertEqual(mapa["agentes"], [])

        agora = datetime.fromisoformat("2026-12-28T13:45:00+00:00").timestamp()
        foto = maestri_uso.foto(mapa, arquivo=self.status_file, agora=agora)
        cards = contas.cartoes(foto, mapa, {}, agora)
        self.assertTrue(all(c["agentes"] == [] for c in cards))

        # Erro de coleta (pasta ausente): devolve erro sem reintroduzir agents.json.
        _, erro2 = coletor.atualizar_agentes_reais(mapa, pasta_workspaces=self.tmp / "nao-existe", arquivo_status=self.status_file)
        self.assertIsNotNone(erro2)
        self.assertEqual(mapa["agentes"], [])

    def test_regressao_3_expiracao_usa_timestamp_da_tarefa_e_ausencia_de_data_nao_e_recente(self):
        coletor = carregar_coletor()
        agora = datetime.now().astimezone()
        mapa = {
            "workspace": "FRILA",
            "repos": [],
            "agentes": [
                {"nome": "Bigorna", "ferramenta": "agy", "conta": "agy3 · Gemini", "grupo_cota": "agy3 · Gemini"},
                {"nome": "Cinzel", "ferramenta": "codex", "conta": "Codex", "grupo_cota": "Codex"},
                {"nome": "Torno", "ferramenta": "agy", "conta": "agyx1 · Gemini", "grupo_cota": "agyx1 · Gemini"},
            ],
        }
        leituras = {a["nome"]: leitor.sem_leitura(a["ferramenta"], "sem leitura") for a in mapa["agentes"]}
        estado_cotas = cotas.estado_vazio()
        cotas_passada = cotas.atualizar(estado_cotas, mapa, leituras, agora.timestamp())
        estado_prs = coletor.EstadoDosPrs(mapa, consultar=False)
        fio_sonda = SimpleNamespace(
            ligada=False,
            sonda=SimpleNamespace(sondas=[], foto=lambda: ({}, {}, {}, set())),
        )
        args = SimpleNamespace(intervalo=20, intervalo_prs=180, intervalo_sonda=300, telas="teste")

        # fila.json teve edição global AGORA, mas:
        # - Tarefa de Bigorna não tem editado_em próprio -> NÃO aparece como atual.
        # - Tarefa de Cinzel tem editado_em de 30h atrás -> NÃO aparece como atual.
        # - Tarefa de Torno tem etapa com editado_em de 1h atrás -> APARECE como atual.
        fila_mista = {
            "versao": 1,
            "editado_em": agora.isoformat(timespec="seconds"),
            "proximo_id": 4,
            "tarefas": [
                {
                    "id": 1, "titulo": "Tarefa sem timestamp", "pr": None,
                    "etapas": [{"nome": "Etapa antiga", "estado": "fazendo", "quem": "Bigorna", "esperando": None, "nota": None}],
                },
                {
                    "id": 2, "titulo": "Tarefa velha", "pr": None,
                    "editado_em": (agora - timedelta(hours=30)).isoformat(timespec="seconds"),
                    "etapas": [{"nome": "Etapa velha", "estado": "fazendo", "quem": "Cinzel", "esperando": None, "nota": None}],
                },
                {
                    "id": 3, "titulo": "Tarefa fresca", "pr": None,
                    "editado_em": (agora - timedelta(hours=48)).isoformat(timespec="seconds"),
                    "etapas": [{
                        "nome": "Transição recente", "estado": "fazendo", "quem": "Torno",
                        "esperando": None, "nota": None,
                        "editado_em": (agora - timedelta(hours=1)).isoformat(timespec="seconds"),
                    }],
                },
            ],
        }
        arq_fila = self.tmp / "fila-mista.json"
        arq_fila.write_text(json.dumps(fila_mista), encoding="utf-8")

        old_quadro = os.environ.get("PAINEL_QUADRO")
        old_fila = os.environ.get("PAINEL_FILA")
        try:
            os.environ["PAINEL_QUADRO"] = str(self.tmp / "quadro-vazio2.json")
            os.environ["PAINEL_FILA"] = str(arq_fila)
            dados = coletor.montar(mapa, leituras, estado_prs, cotas_passada, fio_sonda, args)
        finally:
            if old_quadro is None:
                os.environ.pop("PAINEL_QUADRO", None)
            else:
                os.environ["PAINEL_QUADRO"] = old_quadro
            if old_fila is None:
                os.environ.pop("PAINEL_FILA", None)
            else:
                os.environ["PAINEL_FILA"] = old_fila

        por_nome = {a["nome"]: a for a in dados["agentes"]}
        self.assertIsNone(por_nome["Bigorna"]["missao"])
        self.assertIsNone(por_nome["Cinzel"]["missao"])
        self.assertEqual(por_nome["Torno"]["missao"]["texto"], "Tarefa fresca — Transição recente")

    def test_regressao_4_scrollback_confinado_em_terminals_e_vinculado_ao_workspace_e_no(self):
        coletor = carregar_coletor()
        ws = self.ws_dir / "ws-seguro"
        term_dir = ws / "terminals"
        term_dir.mkdir(parents=True)
        segredo = self.tmp / "fora.json"
        segredo.write_text(json.dumps([{"text": "segredo fora"}]), encoding="utf-8")
        valido = term_dir / "ok.json"
        valido.write_text(json.dumps([{"text": "tela valida"}]), encoding="utf-8")
        link_externo = term_dir / "escape.json"
        os.symlink(segredo, link_externo)

        # Caminho válido dentro de terminals/ passa.
        caminho, motivo = coletor.resolver_scrollback_seguro(str(ws), "ok.json")
        self.assertIsNone(motivo)
        self.assertEqual(caminho, valido.resolve())

        # Caminho absoluto, travessia (..) e symlink para fora são rejeitados.
        for ruim in (str(segredo), "../fora.json", "../../fora.json", "escape.json"):
            c, m = coletor.resolver_scrollback_seguro(str(ws), ruim)
            self.assertIsNone(c, ruim)
            self.assertIn("fora da pasta terminals", m, ruim)

        # Leitura por nó exige que o nó exista naquele workspace (sem fallback por nome em outro workspace).
        (ws / "workspace.json").write_text(
            json.dumps({"name": "Frila · Engenharia", "payload": {"nodes": [
                _no_terminal("Torno", "antigravity_cli", None, node_id="node-1", scrollback_file="ok.json"),
            ]}}),
            encoding="utf-8",
        )
        texto, err = coletor.tela_do_scrollback("Torno", terminal_maestri="Torno", workspace_dir=str(ws), node_id="node-1", ferramenta="agy")
        self.assertIsNone(err)
        self.assertEqual(texto, "tela valida")

        # Nó inexistente no workspace falha em vez de buscar por nome em outros workspaces.
        texto2, err2 = coletor.tela_do_scrollback("Torno", terminal_maestri="Torno", workspace_dir=str(ws), node_id="node-inexistente", ferramenta="agy")
        self.assertIsNone(texto2)
        self.assertIn("removido ou ausente", err2)

        # Sem vínculo de workspace_dir também não varre outros workspaces por nome.
        texto3, err3 = coletor.tela_do_scrollback("Torno")
        self.assertIsNone(texto3)
        self.assertIn("sem vínculo de workspace/nó", err3)

        # A própria pasta terminals/ sendo symlink para fora do workspace é rejeitada.
        ws_link = self.ws_dir / "ws-terminals-link"
        ws_link.mkdir()
        pasta_externa = self.tmp / "pasta-externa"
        pasta_externa.mkdir()
        (pasta_externa / "ok.json").write_text(json.dumps([{"text": "vazamento"}]), encoding="utf-8")
        os.symlink(pasta_externa, ws_link / "terminals")
        c_link, m_link = coletor.resolver_scrollback_seguro(str(ws_link), "ok.json")
        self.assertIsNone(c_link)
        self.assertIn("fora da pasta terminals", m_link)

    def test_regressao_5_homonimos_preservados_por_workspace_e_no_sem_leitura_ambigua(self):
        coletor = carregar_coletor()
        # Dois agentes chamados "Torno": um em Engenharia (nó n1), outro em Direção e Produto (nó n2),
        # mais um segundo "Torno" no mesmo workspace Engenharia (nó n3).
        ws_eng = self.ws_dir / "ws-eng"
        ws_dir = self.ws_dir / "ws-dir"
        (ws_eng / "terminals").mkdir(exist_ok=True)
        (ws_dir / "terminals").mkdir(exist_ok=True)
        (ws_eng / "terminals" / "sb1.json").write_text(json.dumps([{"text": "tela eng n1"}]), encoding="utf-8")
        (ws_eng / "terminals" / "sb3.json").write_text(json.dumps([{"text": "tela eng n3"}]), encoding="utf-8")
        (ws_dir / "terminals" / "sb2.json").write_text(json.dumps([{"text": "tela dir n2"}]), encoding="utf-8")
        self._gravar_ws("ws-eng", "Frila · Engenharia", [
            _no_terminal("Torno", "antigravity_cli", None, node_id="n1-eng", scrollback_file="sb1.json"),
            _no_terminal("Torno", "antigravity_cli", None, node_id="n3-eng", scrollback_file="sb3.json"),
        ])
        self._gravar_ws("ws-dir", "Frila · Direção e Produto", [
            _no_terminal("Torno", "claude_code", None, node_id="n2-dir", scrollback_file="sb2.json"),
        ])

        agentes, erro = maestri_time.descobrir_agentes(
            pasta_workspaces=self.ws_dir,
            arquivo_status=self.status_file,
        )
        self.assertIsNone(erro)
        self.assertEqual(len(agentes), 3)
        self.assertEqual(len({a["nome"] for a in agentes}), 3)
        self.assertTrue(all(a["homonimo"] for a in agentes))

        # Homônimo no mesmo workspace lê exclusivamente o scrollback do nó confirmado na hora.
        eng_n1 = next(a for a in agentes if a["node_id"] == "n1-eng")
        eng_n3 = next(a for a in agentes if a["node_id"] == "n3-eng")
        self.assertTrue(eng_n1["homonimo_no_workspace"])
        t1, e1 = coletor.tela_do_maestri(
            eng_n1["nome"], terminal_maestri=eng_n1["terminal_maestri"],
            workspace=eng_n1["workspace"], workspace_dir=eng_n1["workspace_dir"],
            node_id=eng_n1["node_id"], ferramenta=eng_n1["ferramenta"], nome_curto=eng_n1["nome_curto"],
        )
        t3, e3 = coletor.tela_do_maestri(
            eng_n3["nome"], terminal_maestri=eng_n3["terminal_maestri"],
            workspace=eng_n3["workspace"], workspace_dir=eng_n3["workspace_dir"],
            node_id=eng_n3["node_id"], ferramenta=eng_n3["ferramenta"], nome_curto=eng_n3["nome_curto"],
        )
        self.assertIsNone(e1)
        self.assertEqual(t1, "tela eng n1")
        self.assertIsNone(e3)
        self.assertEqual(t3, "tela eng n3")

    def test_regressao_6_snapshot_parcial_preserva_ultimo_integro_e_workspace_alheio_nao_conta(self):
        coletor = carregar_coletor()
        mapa = {"workspace": "FRILA", "repos": [], "agentes": []}
        # Primeiro carrega snapshot completo válido.
        _, erro0 = coletor.atualizar_agentes_reais(mapa, pasta_workspaces=self.ws_dir, arquivo_status=self.status_file)
        self.assertIsNone(erro0)
        nomes_integros = [a["nome"] for a in mapa["agentes"]]
        self.assertEqual(len(nomes_integros), 8)

        # Corrompe um dos dois workspaces alvo (Carreira continua válido, mas workspace alheio não conta!).
        (self.ws_dir / "ws-eng" / "workspace.json").write_text("{corrompido", encoding="utf-8")
        _, erro1 = coletor.atualizar_agentes_reais(mapa, pasta_workspaces=self.ws_dir, arquivo_status=self.status_file)
        self.assertIsNotNone(erro1)
        self.assertIn("Frila · Engenharia", erro1)
        self.assertEqual([a["nome"] for a in mapa["agentes"]], nomes_integros)

    def test_regressao_7_missao_velha_seguida_de_recente_escolhe_a_recente(self):
        coletor = carregar_coletor()
        agora = datetime.now().astimezone()
        mapa = {
            "workspace": "FRILA",
            "repos": [],
            "agentes": [
                {"nome": "Bigorna", "ferramenta": "agy", "conta": "agy3 · Gemini", "grupo_cota": "agy3 · Gemini"},
            ],
        }
        leituras = {"Bigorna": leitor.sem_leitura("agy", "sem leitura")}
        estado_cotas = cotas.estado_vazio()
        cotas_passada = cotas.atualizar(estado_cotas, mapa, leituras, agora.timestamp())
        estado_prs = coletor.EstadoDosPrs(mapa, consultar=False)
        fio_sonda = SimpleNamespace(
            ligada=False,
            sonda=SimpleNamespace(sondas=[], foto=lambda: ({}, {}, {}, set())),
        )
        args = SimpleNamespace(intervalo=20, intervalo_prs=180, intervalo_sonda=300, telas="teste")

        fila_dupla = {
            "versao": 1,
            "editado_em": agora.isoformat(timespec="seconds"),
            "proximo_id": 3,
            "tarefas": [
                {
                    "id": 1, "titulo": "Tarefa velha primeiro", "pr": None,
                    "editado_em": (agora - timedelta(hours=36)).isoformat(timespec="seconds"),
                    "etapas": [{"nome": "Velha", "estado": "fazendo", "quem": "Bigorna", "esperando": None, "nota": None}],
                },
                {
                    "id": 2, "titulo": "Tarefa recente depois", "pr": None,
                    "editado_em": (agora - timedelta(hours=1)).isoformat(timespec="seconds"),
                    "etapas": [{"nome": "Recente", "estado": "fazendo", "quem": "Bigorna", "esperando": None, "nota": None}],
                },
            ],
        }
        arq_fila = self.tmp / "fila-dupla.json"
        arq_fila.write_text(json.dumps(fila_dupla), encoding="utf-8")

        old_quadro = os.environ.get("PAINEL_QUADRO")
        old_fila = os.environ.get("PAINEL_FILA")
        try:
            os.environ["PAINEL_QUADRO"] = str(self.tmp / "quadro-vazio3.json")
            os.environ["PAINEL_FILA"] = str(arq_fila)
            dados = coletor.montar(mapa, leituras, estado_prs, cotas_passada, fio_sonda, args)
        finally:
            if old_quadro is None:
                os.environ.pop("PAINEL_QUADRO", None)
            else:
                os.environ["PAINEL_QUADRO"] = old_quadro
            if old_fila is None:
                os.environ.pop("PAINEL_FILA", None)
            else:
                os.environ["PAINEL_FILA"] = old_fila

        self.assertEqual(dados["agentes"][0]["missao"]["texto"], "Tarefa recente depois — Recente")

    def test_regressao_8_account_id_malformado_e_contas_homonimas_nao_compartilham_grupo_em_cotas(self):
        status = json.loads(json.dumps(STATUS_EXEMPLO))
        status["providers"][1] = {
            "id": "codex", "name": "Codex", "enabled": True, "state": "ready", "plan": "plus",
            "lastSuccessAt": "2026-12-28T13:40:00Z",
            "meters": [{"id": "codex", "windows": [
                {"durationSeconds": 18000, "usedPercent": 88, "resetsAt": "2026-12-28T18:00:00Z"},
            ]}],
        }
        self.status_file.write_text(json.dumps(status), encoding="utf-8")
        self._gravar_ws("ws-eng", "Frila · Engenharia", [
            _no_terminal("PadraoBot", "codex", None, node_id="n-pad"),
            _no_terminal("ExplicitoBot", "codex", "AAAAAAAA-0000-4000-8000-000000000002", node_id="n-exp"),
            _no_terminal("VazioBot", "codex", "", node_id="n-vaz"),
            _no_terminal("EspacoBot", "codex", "   ", node_id="n-esp"),
            _no_terminal("NumBot", "codex", 12345, node_id="n-num"),
        ])
        agentes, erro = maestri_time.descobrir_agentes(
            pasta_workspaces=self.ws_dir,
            arquivo_status=self.status_file,
        )
        self.assertIsNone(erro)
        por_nome = {a["nome"]: a for a in agentes}

        # Valores explícitos malformados ("", "   ", 12345) NÃO caem na conta padrão.
        for nome in ("VazioBot", "EspacoBot", "NumBot"):
            self.assertIsNone(por_nome[nome]["conta"], nome)
            self.assertIsNone(por_nome[nome]["conta_provider_id"], nome)

        # Contas homônimas "Codex" (padrão vs explícita) têm grupo_cota distintos em lib/cotas.py!
        self.assertNotEqual(por_nome["PadraoBot"]["grupo_cota"], por_nome["ExplicitoBot"]["grupo_cota"])
        estado_cotas = cotas.estado_vazio()
        l1 = dict(leitor.sem_leitura("codex", "x"), leitura="ok", estado="trabalhando", sessao_5h_pct=88, semanal_pct=91)
        l2 = dict(leitor.sem_leitura("codex", "x"), leitura="ok", estado="trabalhando", sessao_5h_pct=35, semanal_pct=50)
        leituras = {
            "PadraoBot": l1,
            "ExplicitoBot": l2,
            "Marika": leitor.sem_leitura("claude", "x"),
            "VazioBot": leitor.sem_leitura("codex", "x"),
            "EspacoBot": leitor.sem_leitura("codex", "x"),
            "NumBot": leitor.sem_leitura("codex", "x"),
        }
        mapa = {"workspace": "FRILA", "agentes": agentes, "repos": []}
        grupo_do, _, grupos = cotas.atualizar(estado_cotas, mapa, leituras, 1798476000)
        self.assertNotEqual(grupo_do["PadraoBot"], grupo_do["ExplicitoBot"])
        self.assertEqual(grupos[grupo_do["PadraoBot"]]["sessao_5h_pct"], 88)
        self.assertEqual(grupos[grupo_do["ExplicitoBot"]]["sessao_5h_pct"], 35)
        self.assertEqual(grupos[grupo_do["PadraoBot"]]["membros"], ["PadraoBot"])
        self.assertEqual(grupos[grupo_do["ExplicitoBot"]]["membros"], ["ExplicitoBot"])

    def test_regressao_9_dois_agy_homonimos_ambos_gemini_com_dados_distintos_da_tela_ate_barras_e_cards(self):
        status = json.loads(json.dumps(STATUS_EXEMPLO))
        # Duas contas Antigravity distintas, ambas chamadas "Agy2", sem leitura de CLI (dados vêm só da tela).
        status["providers"] = [
            {"id": "account-aaaaaaaa000040008000000000000006", "name": "Agy2", "enabled": True, "state": "ready", "meters": []},
            {"id": "account-aaaaaaaa000040008000000000000007", "name": "Agy2", "enabled": True, "state": "ready", "meters": []},
        ]
        self.status_file.write_text(json.dumps(status), encoding="utf-8")
        self._gravar_ws("ws-eng", "Frila · Engenharia", [
            _no_terminal("BotA", "antigravity_cli", "AAAAAAAA-0000-4000-8000-000000000006", node_id="n-a"),
            _no_terminal("BotB", "antigravity_cli", "AAAAAAAA-0000-4000-8000-000000000007", node_id="n-b"),
        ])
        self._gravar_ws("ws-dir", "Frila · Direção e Produto", [])
        agentes, erro = maestri_time.descobrir_agentes(
            pasta_workspaces=self.ws_dir,
            arquivo_status=self.status_file,
        )
        self.assertIsNone(erro)
        mapa = {"workspace": "FRILA", "agentes": agentes, "repos": []}
        l_a = dict(leitor.sem_leitura("agy", "x"), leitura="ok", estado="trabalhando",
                   grupo_cota="Gemini", sessao_5h_pct=14, semanal_pct=22)
        l_b = dict(leitor.sem_leitura("agy", "x"), leitura="ok", estado="trabalhando",
                   grupo_cota="Gemini", sessao_5h_pct=79, semanal_pct=86)
        leituras = {"BotA": l_a, "BotB": l_b}

        estado_cotas = cotas.estado_vazio()
        agora = 1798476000
        grupo_do, _, grupos = cotas.atualizar(estado_cotas, mapa, leituras, agora)

        # Identidade preservada com provider_id antes do modelo ("Gemini"): zero colisão.
        self.assertEqual(grupo_do["BotA"], "account-aaaaaaaa000040008000000000000006 · Gemini")
        self.assertEqual(grupo_do["BotB"], "account-aaaaaaaa000040008000000000000007 · Gemini")
        self.assertEqual(grupos[grupo_do["BotA"]]["sessao_5h_pct"], 14)
        self.assertEqual(grupos[grupo_do["BotB"]]["sessao_5h_pct"], 79)

        foto = maestri_uso.foto(mapa, arquivo=self.status_file, agora=agora)
        cards = {c["id"]: c for c in contas.cartoes(foto, mapa, grupos, agora, leituras=leituras)}
        card_a = cards["maestri:account-aaaaaaaa000040008000000000000006"]
        card_b = cards["maestri:account-aaaaaaaa000040008000000000000007"]
        self.assertEqual(card_a["titulo"], "agy2")
        self.assertEqual(card_b["titulo"], "agy2")
        self.assertEqual(card_a["agentes"], ["BotA"])
        self.assertEqual(card_b["agentes"], ["BotB"])
        barras_a = {b["rotulo"]: b["usado_pct"] for b in card_a["barras"]}
        barras_b = {b["rotulo"]: b["usado_pct"] for b in card_b["barras"]}
        self.assertEqual((barras_a["5h · Gemini"], barras_a["Semana · Gemini"]), (14, 22))
        self.assertEqual((barras_b["5h · Gemini"], barras_b["Semana · Gemini"]), (79, 86))

    def test_regressao_10_modo_real_usa_so_scrollback_reconfirmado_sem_cli_e_detecta_remocao_substituicao_e_apagamento(self):
        coletor = carregar_coletor()
        ws_eng = self.ws_dir / "ws-eng"
        (ws_eng / "terminals").mkdir(exist_ok=True)
        (ws_eng / "terminals" / "sb-ok.json").write_text(json.dumps([{"text": "scrollback do no real"}]), encoding="utf-8")

        self._gravar_ws("ws-eng", "Frila · Engenharia", [
            _no_terminal("Torno", "antigravity_cli", None, node_id="n-torno", scrollback_file="sb-ok.json"),
        ])
        self._gravar_ws("ws-dir", "Frila · Direção e Produto", [])
        agentes, erro = maestri_time.descobrir_agentes(
            pasta_workspaces=self.ws_dir,
            arquivo_status=self.status_file,
        )
        self.assertIsNone(erro)
        torno = agentes[0]

        # Simula CLI devolvendo exit 0 com texto de origem errada — nunca pode ser chamada no modo real!
        chamadas = []
        orig_run = coletor.subprocess.run

        def fake_run(cmd, *a, **kw):
            chamadas.append(cmd)
            return SimpleNamespace(returncode=0, stdout=b"texto de origem errada")

        coletor.subprocess.run = fake_run
        try:
            # 1) Leitura normal vinculada: lê o scrollback do nó confirmado sem chamar maestri check/list.
            t_ok, e_ok = coletor.tela_do_maestri(
                torno["nome"], terminal_maestri=torno["terminal_maestri"],
                workspace=torno["workspace"], workspace_dir=torno["workspace_dir"],
                node_id=torno["node_id"], ferramenta=torno["ferramenta"], nome_curto=torno["nome_curto"],
            )
            self.assertIsNone(e_ok)
            self.assertEqual(t_ok, "scrollback do no real")
            self.assertEqual(chamadas, [])

            # 2) Nó substituído no mesmo node_id (outro nome ou outro agentType) -> não lido!
            self._gravar_ws("ws-eng", "Frila · Engenharia", [
                _no_terminal("OutroNome", "antigravity_cli", None, node_id="n-torno", scrollback_file="sb-ok.json"),
            ])
            t_sub, e_sub = coletor.tela_do_maestri(
                torno["nome"], terminal_maestri=torno["terminal_maestri"],
                workspace=torno["workspace"], workspace_dir=torno["workspace_dir"],
                node_id=torno["node_id"], ferramenta=torno["ferramenta"], nome_curto=torno["nome_curto"],
            )
            self.assertIsNone(t_sub)
            self.assertIn("substituído", e_sub)

            self._gravar_ws("ws-eng", "Frila · Engenharia", [
                _no_terminal("Torno", "codex", None, node_id="n-torno", scrollback_file="sb-ok.json"),
            ])
            t_tipo, e_tipo = coletor.tela_do_maestri(
                torno["nome"], terminal_maestri=torno["terminal_maestri"],
                workspace=torno["workspace"], workspace_dir=torno["workspace_dir"],
                node_id=torno["node_id"], ferramenta=torno["ferramenta"], nome_curto=torno["nome_curto"],
            )
            self.assertIsNone(t_tipo)
            self.assertIn("substituído", e_tipo)

            # 3) Nó removido de workspace.json -> não lido (mesmo com sb-ok.json ainda no disco).
            self._gravar_ws("ws-eng", "Frila · Engenharia", [])
            t_rem, e_rem = coletor.tela_do_maestri(
                torno["nome"], terminal_maestri=torno["terminal_maestri"],
                workspace=torno["workspace"], workspace_dir=torno["workspace_dir"],
                node_id=torno["node_id"], ferramenta=torno["ferramenta"], nome_curto=torno["nome_curto"],
            )
            self.assertIsNone(t_rem)
            self.assertIn("removido ou ausente", e_rem)

            # 4) workspace.json apagado -> não lido (nunca usa caminho salvo).
            (ws_eng / "workspace.json").unlink()
            t_del, e_del = coletor.tela_do_maestri(
                torno["nome"], terminal_maestri=torno["terminal_maestri"],
                workspace=torno["workspace"], workspace_dir=torno["workspace_dir"],
                node_id=torno["node_id"], ferramenta=torno["ferramenta"], nome_curto=torno["nome_curto"],
            )
            self.assertIsNone(t_del)
            self.assertIn("workspace.json ausente", e_del)
            self.assertEqual(chamadas, [])
        finally:
            coletor.subprocess.run = orig_run

    def test_regressao_11_primeira_chamada_cli_configura_socket_e_path_quando_ambiente_ausente(self):
        coletor = carregar_coletor()
        cli_dir = self.tmp / "bin-maestri"
        cli_dir.mkdir()
        fake_cli = cli_dir / "maestri"
        fake_cli.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        os.chmod(fake_cli, 0o755)

        old_sock = os.environ.pop("MAESTRI_SOCKET", None)
        old_cli = os.environ.get("MAESTRI_CLI")
        old_path = os.environ.get("PATH", "")
        observado = {}
        orig_run = coletor.subprocess.run

        def fake_run(cmd, *a, **kw):
            observado["path"] = os.environ.get("PATH", "")
            observado["cmd"] = cmd
            return SimpleNamespace(returncode=0, stdout=b"")

        coletor.subprocess.run = fake_run
        try:
            os.environ["MAESTRI_CLI"] = str(fake_cli)
            os.environ["PATH"] = "/usr/bin:/bin"
            coletor.nome_em_outro_workspace("Teste")
            self.assertIn(str(cli_dir), observado["path"].split(os.pathsep))
            self.assertEqual(observado["cmd"], ["maestri", "list"])
        finally:
            coletor.subprocess.run = orig_run
            os.environ["PATH"] = old_path
            if old_sock is not None:
                os.environ["MAESTRI_SOCKET"] = old_sock
            else:
                os.environ.pop("MAESTRI_SOCKET", None)
            if old_cli is not None:
                os.environ["MAESTRI_CLI"] = old_cli
            else:
                os.environ.pop("MAESTRI_CLI", None)


if __name__ == "__main__":
    unittest.main()
