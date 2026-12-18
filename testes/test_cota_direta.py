# -*- coding: utf-8 -*-
"""Conta com consulta que falha não é tentada de 5 em 5 minutos (cada tentativa pode abrir uma aba de login do Google)."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lib"))
import cota_direta  # noqa: E402


def _casa_com(*uuids):
    raiz = Path(tempfile.mkdtemp())
    for u in uuids:
        d = raiz / ".maestri-local" / "accounts" / u / ".gemini" / "antigravity-cli"
        d.mkdir(parents=True)
        (d / "antigravity-oauth-token").write_text("x")
    return raiz


class EsperaDaFalha(unittest.TestCase):
    def test_conta_que_falha_so_volta_depois_de_seis_horas_e_a_boa_segue_a_cada_cinco_minutos(self):
        casa = _casa_com("AAA", "BBB")
        relogio = [1000.0]
        chamadas = []

        def consulta(pasta):
            chamadas.append(Path(pasta).name)
            return ([{"id": "g"}], None) if Path(pasta).name == "AAA" else (None, "o agy não devolveu a cota (saída 1)")

        leitor = cota_direta.LeitorDireto(casa=casa, consulta=consulta, agora=lambda: relogio[0])
        leitor.atualizar_se_for_hora(esperar=True)
        self.assertEqual(sorted(chamadas), ["AAA", "BBB"])

        chamadas.clear()
        relogio[0] += cota_direta.INTERVALO_S + 1          # 5 min depois: só a boa
        leitor.atualizar_se_for_hora(esperar=True)
        self.assertEqual(chamadas, ["AAA"])

        chamadas.clear()
        relogio[0] += 5 * 3600                             # ~5 h depois: a que falhou ainda espera
        leitor.atualizar_se_for_hora(esperar=True)
        self.assertNotIn("BBB", chamadas)

        chamadas.clear()
        relogio[0] += 2 * 3600                             # passou das 6 h: tenta de novo uma vez
        leitor.atualizar_se_for_hora(esperar=True)
        self.assertIn("BBB", chamadas)

    def test_consulta_passa_browser_inofensivo(self):
        visto = {}

        def rodar(cmd, **kw):
            visto.update(kw["env"])
            class R:
                stdout, returncode = "", 1
            return R()

        cota_direta.consultar("/tmp", executavel="agy", rodar=rodar)
        self.assertEqual(visto["BROWSER"], "/usr/bin/true")


if __name__ == "__main__":
    unittest.main()
