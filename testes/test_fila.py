# -*- coding: utf-8 -*-
"""Fila de produção: o comando painel-fila, os avisos e o que o coletor publica."""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "lib"))

import fila    # noqa: E402

PR_VERMELHO = {"repo": "app-frontend", "numero": 7, "url": "https://x/7", "ci": {"estado": "falhou", "falhou": 2}}


class Base(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        self.addCleanup(self.pasta.cleanup)
        self.arquivo = Path(self.pasta.name) / "fila.json"

    def rodar(self, *args, codigo=0):
        ambiente = dict(os.environ, PAINEL_FILA=str(self.arquivo), PAINEL_SO_EXEMPLO="1")
        ambiente.pop("PAINEL_REPO_PADRAO", None)
        p = subprocess.run([sys.executable, "-B", str(RAIZ / "painel-fila")] + list(args),
                           env=ambiente, capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, codigo, p.stdout + p.stderr)
        return p

    def ler(self):
        return json.loads(self.arquivo.read_text(encoding="utf-8"))

    def estados(self, i=0):
        return [e["estado"] for e in self.ler()["tarefas"][i]["etapas"]]

    def pagina(self, ocioso=None, prs=(), repos={"app-frontend"}, sem_prs=None):
        return fila.para_a_pagina(["Bigorna"], ocioso or {}, list(prs), repos, sem_prs, self.arquivo)


class Comando(Base):
    def test_cria_avanca_reordena_e_conclui(self):
        self.rodar("criar", "Login com senha", "--etapa", "Correção=jp", "--etapa", "Revisão")
        self.rodar("criar", "Outra coisa")
        self.assertEqual(self.ler()["tarefas"][0]["etapas"][0]["quem"], "JP")
        self.rodar("avancar", "1")
        self.assertEqual(self.estados(), ["fazendo", "na_fila"])
        self.rodar("avancar", "1")
        self.assertEqual(self.estados(), ["feita", "fazendo"])
        self.rodar("mover", "2", "1")
        self.assertEqual([t["id"] for t in self.ler()["tarefas"]], [2, 1])
        self.rodar("concluir", "1", codigo=2)
        self.rodar("avancar", "1")
        self.rodar("concluir", "1")
        self.assertEqual([t["id"] for t in self.ler()["tarefas"]], [2])
        self.assertEqual(self.ler()["concluidas"][0]["id"], 1)
        self.rodar("criar", "Terceira")
        self.assertEqual(self.ler()["tarefas"][-1]["id"], 3)      # id não se repete

    def test_marcar_esperando_e_nota(self):
        self.rodar("criar", "T", "--etapa", "Teste")
        self.rodar("marcar", "1", "1", "esperando", "--esperando", "JP", "--nota", "no iPhone")
        etapa = self.ler()["tarefas"][0]["etapas"][0]
        self.assertEqual((etapa["estado"], etapa["esperando"], etapa["nota"]), ("esperando", "JP", "no iPhone"))
        self.rodar("marcar", "1", "1", "feita")
        self.assertNotIn("esperando", self.ler()["tarefas"][0]["etapas"][0])

    def test_entrada_invalida_nao_muda_o_arquivo(self):
        self.rodar("criar", "T", "--etapa", "Teste", "--pr", "7")
        antes = self.arquivo.read_bytes()
        for args in (["criar", ""], ["criar", "T"], ["criar", "x" * 200], ["criar", "N", "--pr", "nao#1"],
                     ["criar", "N", "--pr", "abc"], ["avancar", "9"], ["marcar", "1", "2", "feita"],
                     ["marcar", "1", "1", "esperando"], ["marcar", "1", "1", "pronto"], ["mover", "1", "5"],
                     ["mover", "1", "0"], ["concluir", "1"], ["apagar", "1"], ["listar", "--forcar"]):
            self.rodar(*args, codigo=2)
            self.assertEqual(self.arquivo.read_bytes(), antes, args)

    def test_arquivo_estragado_nao_e_sobrescrito(self):
        for lixo in ("{nao é json", '{"tarefas": [{"id": 1}]}', "[]"):
            self.arquivo.write_text(lixo, encoding="utf-8")
            self.rodar("criar", "T", codigo=2)
            self.rodar("listar", codigo=2)
            self.assertEqual(self.arquivo.read_text(encoding="utf-8"), lixo)


class Pagina(Base):
    def test_ausente_e_ilegivel(self):
        self.assertEqual(self.pagina()["agora"], [])
        self.assertIsNone(self.pagina()["erro"])
        self.arquivo.write_bytes(b"\xff\x00")
        self.assertIn("ilegível", self.pagina()["erro"])

    def test_agora_depois_e_avisos_sem_alterar_a_fila(self):
        self.rodar("criar", "Em curso", "--pr", "7", "--etapa", "Falhas da CI=Bigorna")
        self.rodar("criar", "Depois")
        self.rodar("avancar", "1")
        antes = self.arquivo.read_bytes()
        bloco = self.pagina(ocioso={"Bigorna": 600}, prs=[PR_VERMELHO])
        self.assertEqual([t["titulo"] for t in bloco["agora"]], ["Em curso"])
        self.assertEqual([t["titulo"] for t in bloco["depois"]], ["Depois"])
        avisos = " ".join(bloco["agora"][0]["avisos"])
        self.assertIn("ocioso há 10 min", avisos)
        self.assertIn("CI do PR #7 falhando (2 checks)", avisos)
        self.assertEqual(self.arquivo.read_bytes(), antes)
        missao = fila.missoes_da_fila(bloco, ["Bigorna"])["Bigorna"]
        self.assertEqual((missao["texto"], missao["situacao"]), ("#7 · Em curso — Falhas da CI", "trabalhando"))

    def test_sem_falso_alarme(self):
        self.rodar("criar", "T", "--pr", "7", "--etapa", "Correção=Bigorna")
        self.rodar("avancar", "1")
        self.assertEqual(self.pagina(ocioso={"Bigorna": 60}, repos=set())["agora"][0]["avisos"], [])
        self.assertIn("não está entre os abertos", self.pagina()["agora"][0]["avisos"][0])

    def test_leitura_velha_nao_afirma_a_ci(self):
        self.assertIsNone(fila.motivo_sem_prs(True, 1000, None, 1420, 180))
        self.assertIn("velha, de 7 min", fila.motivo_sem_prs(True, 1000, None, 1421, 180))
        self.assertIn("velha", fila.motivo_sem_prs(True, 1000, "gh falhou", 1010, 180))
        self.assertIn("indisponível", fila.motivo_sem_prs(True, None, "gh falhou", 1010, 180))
        self.assertIn("não consultados", fila.motivo_sem_prs(False, None, None, 1010, 180))
        self.rodar("criar", "T", "--pr", "7")
        avisos = self.pagina(prs=[PR_VERMELHO], sem_prs="leitura dos PRs velha, de 9 min atrás")["depois"][0]["avisos"]
        self.assertEqual(avisos, ["CI do PR #7 não conferida: leitura dos PRs velha, de 9 min atrás."])

    def test_tempo_ocioso_zera_quando_volta_a_trabalhar(self):
        desde = {}
        fila.acompanhar_ociosos(desde, {"A": {"estado": "ocioso"}}, 100)
        self.assertEqual(fila.acompanhar_ociosos(desde, {"A": {"estado": "ocioso"}}, 400), {"A": 300})
        self.assertEqual(fila.acompanhar_ociosos(desde, {"A": {"estado": "indeterminado"}}, 500), {})


class Coletor(Base):
    def test_fila_ilegivel_nao_derruba_a_passada(self):
        self.arquivo.write_text("lixo", encoding="utf-8")
        saida = Path(self.pasta.name) / "saida"
        ambiente = dict(os.environ, PAINEL_FILA=str(self.arquivo), PAINEL_SO_EXEMPLO="1",
                        PAINEL_QUADRO=str(Path(self.pasta.name) / "quadro.json"))
        p = subprocess.run([sys.executable, "-B", str(RAIZ / "coletor"), "--uma-vez", "--sem-gh",
                            "--telas", str(RAIZ / "telas-de-exemplo"), "--saida", str(saida)],
                           env=ambiente, capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        dados = json.loads((saida / "dados.json").read_text(encoding="utf-8"))
        self.assertIn("ilegível", dados["fila"]["erro"])
        self.assertTrue(dados["agentes"])


class GatilhoDeRefresh(Base):
    def porta_publicada(self, quadro):
        """Sobe o coletor em laço numa porta livre e devolve (porta pedida, porta publicada)."""
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            porta = s.getsockname()[1]
        saida = Path(self.pasta.name) / "saida"
        ambiente = dict(os.environ, PAINEL_FILA=str(self.arquivo), PAINEL_SO_EXEMPLO="1")
        ambiente.pop("PAINEL_QUADRO", None)
        if quadro:
            ambiente["PAINEL_QUADRO"] = str(quadro)
        p = subprocess.Popen([sys.executable, "-B", str(RAIZ / "coletor"), "--sem-gh", "--porta", str(porta),
                              "--telas", str(RAIZ / "telas-de-exemplo"), "--saida", str(saida)],
                             env=ambiente, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            limite = time.time() + 30
            while not (saida / "dados.json").exists() and time.time() < limite:
                time.sleep(0.1)
            return porta, json.loads((saida / "dados.json").read_text(encoding="utf-8"))["refresh_porta"]
        finally:
            p.kill()
            p.wait()

    def test_publica_a_propria_porta(self):
        porta, publicada = self.porta_publicada(None)
        self.assertEqual(publicada, porta)

    def test_quadro_de_outra_pasta_desliga_o_refresh(self):
        self.assertIsNone(self.porta_publicada(Path(self.pasta.name) / "quadro.json")[1])


if __name__ == "__main__":
    unittest.main()
