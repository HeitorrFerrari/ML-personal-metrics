import unittest
from datetime import date, timedelta
from unittest.mock import patch

import src.db as db
from src.anomalias import detectar_anomalias
from tests.base import BancoTemporario


def serie(inicio: str, dias: int, valor: float) -> dict:
    """{dia: valor} para `dias` dias consecutivos a partir de `inicio`."""
    d0 = date.fromisoformat(inicio)
    return {(d0 + timedelta(days=i)).isoformat(): valor for i in range(dias)}


class TestDetectarAnomalias(BancoTemporario):
    def setUp(self):
        super().setUp()
        conn = db.get_connection()
        conn.execute("INSERT INTO produtos (id,titulo) VALUES ('A','Produto de teste')")
        conn.commit()
        conn.close()

    def vender(self, vendas: dict):
        """Um pedido pago por dia, com o valor informado. Dados fictícios."""
        conn = db.get_connection()
        try:
            with conn:
                for dia, valor in vendas.items():
                    pid = f"P{dia}"
                    conn.execute(
                        "INSERT INTO pedidos (id,data_pedido,status,comprador_id) VALUES (?,?,?,?)",
                        (pid, f"{dia}T10:00:00.000-03:00", "paid", "teste"),
                    )
                    conn.execute(
                        "INSERT INTO itens_pedido (pedido_id,produto_id,quantidade,preco_unitario,taxa_ml)"
                        " VALUES (?,?,?,?,?)",
                        (pid, "A", 1, valor, 0),
                    )
        finally:
            conn.close()

    def test_queda_forte_e_sinalizada(self):
        self.vender({**serie("2026-10-01", 28, 100), "2026-10-29": 20})
        self.assertEqual(
            detectar_anomalias("2026-10-29", "2026-10-30"),
            [{"dia": "2026-10-29", "receita": 20.0, "media_28d": 100.0, "queda_pct": 80.0}],
        )

    def test_queda_pequena_nao_sinaliza(self):
        self.vender({**serie("2026-10-01", 28, 100), "2026-10-29": 60})  # queda de 40%
        self.assertEqual(detectar_anomalias("2026-10-29", "2026-10-30"), [])

    def test_limiar_e_parametro(self):
        self.vender({**serie("2026-10-01", 28, 100), "2026-10-29": 20})  # queda de 80%
        self.assertEqual(detectar_anomalias("2026-10-29", "2026-10-30", limiar_pct=90), [])
        self.assertEqual(len(detectar_anomalias("2026-10-29", "2026-10-30", limiar_pct=79)), 1)

    def test_pouco_historico_nao_sinaliza(self):
        self.vender(serie("2026-10-01", 5, 100))  # só 5 dias de histórico
        self.assertEqual(detectar_anomalias("2026-10-06", "2026-10-08"), [])

    def test_exatamente_sete_dias_de_historico_sinaliza(self):
        self.vender(serie("2026-10-01", 7, 100))
        self.assertEqual(
            detectar_anomalias("2026-10-08", "2026-10-09"),
            [{"dia": "2026-10-08", "receita": 0.0, "media_28d": 100.0, "queda_pct": 100.0}],
        )

    def test_dia_sem_venda_dentro_do_periodo_conta_como_zero(self):
        vendas = {**serie("2026-10-01", 28, 100), "2026-10-30": 100}  # 10-29 sem venda
        self.vender(vendas)
        r = detectar_anomalias("2026-10-29", "2026-10-31")
        self.assertEqual([a["dia"] for a in r], ["2026-10-29"])
        self.assertEqual(r[0]["receita"], 0.0)

    def test_sem_receita_na_janela_nao_divide_por_zero(self):
        self.vender(serie("2026-10-01", 7, 100))
        # janela de 28 dias antes de 2026-11-15 não tem venda
        self.assertEqual(detectar_anomalias("2026-11-15", "2026-11-16"), [])

    def test_periodo_vazio_ou_sem_vendas(self):
        self.assertEqual(detectar_anomalias("2026-10-10", "2026-10-10"), [])
        self.assertEqual(detectar_anomalias("2026-10-01", "2026-11-01"), [])

    def test_usa_receita_diaria_e_nao_escreve_no_banco(self):
        linhas = [{"dia": d, "receita": v, "pedidos": 1} for d, v in serie("2026-10-01", 7, 100).items()]
        antes = self.conta("pedidos")
        with patch("src.anomalias.receita_diaria", return_value=linhas) as mock_rd:
            r = detectar_anomalias("2026-10-08", "2026-10-09")
        mock_rd.assert_called_once_with("0000", "2026-10-09")
        self.assertEqual([a["dia"] for a in r], ["2026-10-08"])
        self.assertEqual(self.conta("pedidos"), antes)


if __name__ == "__main__":
    unittest.main()
