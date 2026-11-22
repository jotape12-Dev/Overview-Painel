# -*- coding: utf-8 -*-
"""Testes do leitor de uso do Maestri (lib/maestri_uso.py): arquivo de status montado à mão, nenhuma CLI."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(RAIZ / "lib"))
sys.path.insert(0, str(RAIZ / "cotas"))

import maestri_uso   # noqa: E402

AGORA = 1794879600.0     # 2026-11-17T01:40Z
OK = "2026-11-17T01:19:00Z"


def janela(titulo, dur, usado, reset="2026-11-20T00:00:00Z"):
    return {"title": titulo, "durationSeconds": dur, "usedPercent": usado, "resetsAt": reset, "id": "x"}


STATUS = {"providers": [
    {"id": "claude", "name": "Claude Code", "state": "ready", "plan": "pro", "lastSuccessAt": OK, "meters": [
        {"id": "plan", "label": "Limites do plano", "windows": [janela("Sessão", 18000, 37), janela("Semanal", 604800, 39)]},
        {"id": "Fable", "label": "Fable", "windows": [janela("Semanal", 604800, 5)]}]},
    {"id": "account-2764", "name": "Conta", "state": "ready", "plan": "max", "lastSuccessAt": OK, "meters": [
        {"id": "plan", "label": "x", "windows": [janela("Semanal", 604800, 48)]}]},
    {"id": "codex", "name": "Codex", "state": "ready", "plan": "plus", "lastSuccessAt": OK, "meters": [
        {"id": "codex", "label": "Codex", "windows": [janela("Semanal", 604800, 90)]}]},
    {"id": "account-aaa", "name": "AGYX5 - chicle...", "state": "ready", "lastSuccessAt": OK, "meters": [
        {"id": "g", "label": "Gemini Models", "windows": [janela("Sessão", 18000, 30), janela("Semanal", 604800, 54)]},
        {"id": "t", "label": "Claude and GPT models", "windows": [janela("Sessão", 18000, 0), janela("Semanal", 604800, 0)]}]},
    {"id": "account-bbb", "name": "AGYX3 - jotapealb...", "state": "failed", "meters": []},
    {"id": "account-unused", "name": "agyx4 - exemplo", "state": "ready", "meters": []},
]}
MAPA = {"workspace": "FRILA", "vingadores": [
    {"nome": "Marika", "ferramenta": "claude", "grupo_cota": "Claude"},
    {"nome": "Trovão", "ferramenta": "agy", "grupo_cota": "agyx5 · Gemini"},
    {"nome": "Faísca", "ferramenta": "agy", "grupo_cota": "agyx3 · Gemini"},
    {"nome": "Farol", "ferramenta": "agy", "grupo_cota": "agyx5 · Gemini", "exibir_na_conta": False},
]}


class LeitorDoMaestri(unittest.TestCase):
    def foto(self, status=STATUS):
        with tempfile.TemporaryDirectory() as pasta:
            arquivo = Path(pasta) / "status.json"
            arquivo.write_text(json.dumps(status))
            return maestri_uso.foto(MAPA, arquivo, AGORA)

    def por_email(self, foto):
        return {c["email"]: c for c in foto["accounts"]}

    def test_so_a_conta_principal_do_claude_entra(self):
        foto = self.foto()
        self.assertEqual(sorted(c["email"] for c in foto["accounts"]), ["Claude", "Codex", "agyx3", "agyx5"])

    def test_claude_traz_sessao_semanal_e_a_do_fable(self):
        pool = self.por_email(self.foto())["Claude"]["pools"][0]
        self.assertEqual((pool["five_hour"]["used_percent"], pool["weekly"]["used_percent"]), (37, 39))
        self.assertEqual(pool["scoped"]["Fable"]["used_percent"], 5)

    def test_codex_so_tem_semanal(self):
        pool = self.por_email(self.foto())["Codex"]["pools"][0]
        self.assertIsNone(pool["five_hour"])
        self.assertEqual(pool["weekly"]["used_percent"], 90)

    def test_agy_separa_gemini_e_claude_gpt_e_liga_ao_terminal_pelo_numero(self):
        conta = self.por_email(self.foto())["agyx5"]
        self.assertEqual([p["id"] for p in conta["pools"]], ["gemini", "3p"])
        self.assertEqual(conta["pools"][0]["weekly"]["used_percent"], 54)
        self.assertEqual(conta["terminals"], ["Trovão"])
        self.assertEqual(conta["status"], "ok")

    def test_conta_que_o_maestri_marca_como_falha_vira_erro_sem_numero(self):
        conta = self.por_email(self.foto())["agyx3"]
        self.assertEqual(conta["error"], "maestri_failed")
        self.assertEqual(conta["status"], "sem dados")
        self.assertIsNone(conta["observed_at"])

    def test_codex_sem_janela_de_5h_fica_parcial_e_nao_ok(self):
        self.assertEqual(self.por_email(self.foto())["Codex"]["status"], "parcial")

    def test_leitura_velha_fica_desatualizada(self):
        velho = json.loads(json.dumps(STATUS))
        velho["providers"][2]["lastSuccessAt"] = "2026-11-17T00:00:00Z"
        self.assertEqual(self.por_email(self.foto(velho))["Codex"]["status"], "desatualizado")

    def test_arquivo_ausente_nao_quebra(self):
        foto = maestri_uso.foto(MAPA, "/nao/existe.json", AGORA)
        self.assertEqual(foto["accounts"], [])
        self.assertTrue(foto["discovery_error"])


if __name__ == "__main__":
    unittest.main()
