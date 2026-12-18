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

import cota_direta   # noqa: E402
import maestri_uso   # noqa: E402

AGORA = 1794879600.0     # 2026-11-17T01:40Z
OK = "2026-11-17T01:30:00Z"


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
MAPA = {"workspace": "FRILA", "agentes": [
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
        self.assertEqual(sorted(c["email"] for c in foto["accounts"]), ["Claude", "Codex", "agyx3", "agyx4", "agyx5"])

    def test_1970_com_uso_zero_e_periodo_que_nao_comecou(self):
        nova = maestri_uso._janela(janela("Sessão", 18000, 0, "1970-01-01T00:00:00Z"))
        self.assertEqual((nova["resets_at"], nova.get("sem_periodo")), (None, True))
        usada = maestri_uso._janela(janela("Sessão", 18000, 3, "1970-01-01T00:00:00Z"))
        self.assertEqual((usada["resets_at"], usada.get("sem_periodo")), (None, None))
        self.assertNotIn("sem_periodo", maestri_uso._janela(janela("Sessão", 18000, 0)))

    def test_hora_ausente_ou_invalida_continua_desconhecida(self):
        for hora in (None, "", "não é data", 0, "1969-12-31T00:00:00Z"):
            lida = maestri_uso._janela(janela("Sessão", 18000, 0, hora))
            self.assertEqual((lida["resets_at"], lida.get("sem_periodo")), (None, None), repr(hora))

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

    def test_codex_2_entra_como_conta_propria_e_nao_usar_fica_de_fora(self):
        status = json.loads(json.dumps(STATUS))
        extra = dict(status["providers"][2], id="account-abc", name="Codex 2")
        proibida = dict(status["providers"][2], name="NÃO USAR")
        status["providers"][2] = proibida
        status["providers"].append(extra)
        contas = self.por_email(self.foto(status))
        self.assertIn("Codex 2", contas)
        self.assertNotIn("NÃO USAR", contas)
        self.assertNotIn("Codex", contas)
        self.assertEqual(contas["Codex 2"]["harness"], "codex")

    def test_arquivo_ausente_nao_quebra(self):
        foto = maestri_uso.foto(MAPA, "/nao/existe.json", AGORA)
        self.assertEqual(foto["accounts"], [])
        self.assertTrue(foto["discovery_error"])


if __name__ == "__main__":
    unittest.main()


SAIDA_AGY = json.dumps({"status": "SUCCESS", "command": {"data": {"groups": [
    {"name": "Gemini Models", "buckets": [
        {"id": "gemini-5h", "window": "5h", "remaining_fraction": 0, "reset_time": "2026-11-17T04:19:00Z"},
        {"id": "gemini-weekly", "window": "weekly", "remaining_fraction": 0.4715, "reset_time": "2026-11-21T12:36:00Z"}]},
    {"name": "Claude and GPT models", "buckets": [
        {"id": "3p-5h", "window": "5h", "remaining_fraction": 1, "reset_time": ""},
        {"id": "3p-weekly", "window": "weekly", "remaining_fraction": 1, "reset_time": ""}]}]}}})


def com_login(pasta):
    """Cria o arquivo de login (só o nome importa) para a pasta contar como conta do Antigravity."""
    alvo = Path(pasta) / ".gemini" / "antigravity-cli"
    alvo.mkdir(parents=True, exist_ok=True)
    (alvo / "antigravity-oauth-token").write_text("x")


class LeituraDireta(unittest.TestCase):
    def test_traduz_o_usage_e_conta_o_esgotado_como_100_por_cento(self):
        medidores = cota_direta.traduzir(SAIDA_AGY)
        janelas = {j["id"]: j for m in medidores for j in m["windows"]}
        self.assertEqual(janelas["gemini-5h"]["usedPercent"], 100.0)
        self.assertAlmostEqual(janelas["gemini-weekly"]["usedPercent"], 52.85)
        self.assertEqual(janelas["gemini-5h"]["durationSeconds"], 18000)
        self.assertIsNone(janelas["3p-5h"]["resetsAt"])

    def test_saida_ruim_nao_vira_leitura(self):
        for saida in ("", "não é json", json.dumps({"status": "ERROR"}), json.dumps({"status": "SUCCESS"})):
            self.assertIsNone(cota_direta.traduzir(saida))

    def test_casas_sao_o_login_padrao_e_as_contas_do_maestri(self):
        with tempfile.TemporaryDirectory() as casa:
            conta = Path(casa) / ".maestri-local" / "accounts" / "00000000-0000-4000-8000-000000000001"
            conta.mkdir(parents=True)
            sem_login = Path(casa) / ".maestri-local" / "accounts" / "00000000-0000-4000-8000-000000000002"
            sem_login.mkdir(parents=True)
            for pasta in (Path(casa), conta):
                (pasta / ".gemini" / "antigravity-cli").mkdir(parents=True, exist_ok=True)
                (pasta / ".gemini" / "antigravity-cli" / "antigravity-oauth-token").write_text("x")
            achadas = cota_direta.casas_do_antigravity(casa)
        # a pasta sem login do Antigravity (a do Codex) não entra: o agy ali abriria o navegador pedindo o Google
        self.assertEqual([i for i, _ in achadas], ["antigravity", "account-00000000000040008000000000000001"])

    def test_leitura_direta_mais_nova_vence_a_do_maestri_e_marca_a_fonte(self):
        direta = {"account-aaa": {"meters": cota_direta.traduzir(SAIDA_AGY), "lido_em": AGORA - 60}}
        with tempfile.TemporaryDirectory() as pasta:
            arquivo = Path(pasta) / "status.json"
            arquivo.write_text(json.dumps(STATUS))
            foto = maestri_uso.foto(MAPA, arquivo, AGORA, diretas=direta)
        conta = {c["email"]: c for c in foto["accounts"]}["agyx5"]
        self.assertEqual(conta["fonte"], "direta")
        self.assertEqual(conta["pools"][0]["five_hour"]["used_percent"], 100.0)
        self.assertEqual(conta["status"], "ok")

    def test_leitura_direta_mais_velha_que_a_do_maestri_e_ignorada(self):
        direta = {"account-aaa": {"meters": cota_direta.traduzir(SAIDA_AGY), "lido_em": 1.0}}
        with tempfile.TemporaryDirectory() as pasta:
            arquivo = Path(pasta) / "status.json"
            arquivo.write_text(json.dumps(STATUS))
            foto = maestri_uso.foto(MAPA, arquivo, AGORA, diretas=direta)
        conta = {c["email"]: c for c in foto["accounts"]}["agyx5"]
        self.assertEqual((conta["fonte"], conta["pools"][0]["weekly"]["used_percent"]), ("maestri", 54))

    def test_contas_diferentes_com_numeros_identicos_recebem_aviso(self):
        status = json.loads(json.dumps(STATUS))
        copia = json.loads(json.dumps(status["providers"][3]))
        copia.update(id="account-ccc", name="agyx7 - igual")
        status["providers"].append(copia)
        with tempfile.TemporaryDirectory() as pasta:
            arquivo = Path(pasta) / "status.json"
            arquivo.write_text(json.dumps(status))
            foto = maestri_uso.foto(MAPA, arquivo, AGORA)
        por = {c["email"]: c for c in foto["accounts"]}
        self.assertIn("idêntica", por["agyx5"]["aviso"])
        self.assertIn("idêntica", por["agyx7"]["aviso"])
        self.assertNotIn("aviso", por["agyx3"])

    def test_leitor_consulta_cada_conta_e_guarda_a_ultima_boa(self):
        with tempfile.TemporaryDirectory() as casa:
            com_login(casa)
            chamadas = []

            def consulta(pasta):
                chamadas.append(str(pasta))
                return cota_direta.traduzir(SAIDA_AGY), None

            leitor = cota_direta.LeitorDireto(casa=casa, consulta=consulta)
            leitor.atualizar_se_for_hora(esperar=True)
            self.assertEqual(len(chamadas), 1)
            self.assertIn("antigravity", leitor.foto())
            leitor.atualizar_se_for_hora(esperar=True)       # ainda não passou o intervalo
            self.assertEqual(len(chamadas), 1)

    def test_falha_depois_de_uma_boa_nao_apaga_a_leitura(self):
        with tempfile.TemporaryDirectory() as casa:
            com_login(casa)
            respostas = [(cota_direta.traduzir(SAIDA_AGY), None), (None, "falhou")]
            leitor = cota_direta.LeitorDireto(casa=casa, consulta=lambda pasta: respostas.pop(0), intervalo=0)
            leitor.atualizar_se_for_hora(esperar=True)
            leitor.atualizar_se_for_hora(esperar=True)
        leitura = leitor.foto()["antigravity"]
        self.assertTrue(leitura["meters"])
        self.assertEqual(leitura["erro"], "falhou")
