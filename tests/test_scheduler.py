import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from datetime import date, timedelta

import src.scheduler as s
from tests.base import BancoTemporario


class TestScheduler(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        p = patch.object(s, "DB_PATH", Path(d.name) / "x.db")
        p.start()
        self.addCleanup(p.stop)

    def test_job_que_falha_nao_derruba_os_outros(self):
        quebra, ok = MagicMock(side_effect=RuntimeError("boom")), MagicMock()
        with patch.object(s, "JOBS", [("a", quebra, 1), ("b", ok, 1)]), \
             self.assertLogs("src.scheduler", "ERROR"):
            s.rodar_uma_vez()
        ok.assert_called_once()

    def test_segunda_instancia_e_bloqueada(self):
        with s._lock():
            with self.assertRaisesRegex(RuntimeError, "Já existe"):
                with s._lock():
                    pass

    def test_lock_e_liberado_ao_sair(self):
        with s._lock():
            pass
        with s._lock():
            pass


class TestResumoDiario(BancoTemporario):
    def test_resumo_roda_uma_vez_por_dia_e_nao_ha_alerta_de_anomalia(self):
        nomes = {nome: intervalo for nome, _, intervalo in s.JOBS}
        self.assertEqual(nomes["resumo"], 24 * 60 * 60)
        self.assertNotIn("anomalia", nomes)

    def test_banco_vazio_loga_resumo_zerado(self):
        with self.assertLogs("src.scheduler", "INFO") as cm:
            s.resumo_diario()
        linha = cm.output[0]
        self.assertIn("receita R$ 0.00, 0 pedido(s)", linha)
        self.assertIn("cobertura de custo sem vendas", linha)
        self.assertIn("produtos em prejuízo: 0", linha)

    def test_janela_e_ontem_ate_hoje(self):
        vazio = {"receita": 0, "pedidos": 0, "margem": 0, "cobertura_custo_pct": None}
        with patch.object(s, "resumo", return_value=vazio) as rs, \
             patch.object(s, "produtos_prejuizo", return_value=[]) as pp, \
             self.assertLogs("src.scheduler", "INFO"):
            s.resumo_diario()
        hoje = date.today()
        esperado = ((hoje - timedelta(days=1)).isoformat(), hoje.isoformat())
        self.assertEqual((rs.call_args.args, pp.call_args.args), (esperado, esperado))


if __name__ == "__main__":
    unittest.main()
