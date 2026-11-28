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

    def test_poucos_dias_com_venda_na_janela_nao_sinaliza(self):
        # 4 dias com venda na janela (mínimo é 5): queda de 80% não basta
        self.vender({**serie("2026-10-01", 4, 100), "2026-10-05": 20})
        self.assertEqual(detectar_anomalias("2026-10-05", "2026-10-06"), [])

    def test_exatamente_cinco_dias_com_venda_sinaliza(self):
        self.vender({**serie("2026-10-01", 5, 100), "2026-10-06": 20})
        self.assertEqual(
            detectar_anomalias("2026-10-06", "2026-10-07"),
            [{"dia": "2026-10-06", "receita": 20.0, "media_28d": 100.0, "queda_pct": 80.0}],
        )

    def test_dia_sem_venda_sai_da_comparacao(self):
        # 10-29 não tem venda: não é avaliado, então não vira "queda de 100%"
        vendas = {**serie("2026-10-01", 28, 100), "2026-10-30": 100}
        self.vender(vendas)
        self.assertEqual(detectar_anomalias("2026-10-29", "2026-10-31"), [])

    def test_dia_sem_venda_na_janela_nao_puxa_media_para_zero(self):
        # janela de 10-11 tem só 7 dias com venda, todos a 100: média deve ser 100, não diluída por zeros
        vendas = {f"2026-10-{d:02d}": 100.0 for d in (1, 5, 6, 7, 8, 9, 10)}
        vendas["2026-10-11"] = 20.0
        self.vender(vendas)
        self.assertEqual(
            detectar_anomalias("2026-10-11", "2026-10-12"),
            [{"dia": "2026-10-11", "receita": 20.0, "media_28d": 100.0, "queda_pct": 80.0}],
        )

    def test_sem_receita_na_janela_nao_divide_por_zero(self):
        self.vender(serie("2026-10-01", 7, 100))
        # janela de 28 dias antes de 2026-11-15 não tem venda
        self.assertEqual(detectar_anomalias("2026-11-15", "2026-11-16"), [])

    def test_periodo_vazio_ou_sem_vendas(self):
        self.assertEqual(detectar_anomalias("2026-10-10", "2026-10-10"), [])
        self.assertEqual(detectar_anomalias("2026-10-01", "2026-11-01"), [])

    def test_usa_receita_diaria_e_nao_escreve_no_banco(self):
        valores = {**serie("2026-10-01", 7, 100), "2026-10-08": 20}
        linhas = [{"dia": d, "receita": v, "pedidos": 1} for d, v in valores.items()]
        antes = self.conta("pedidos")
        with patch("src.anomalias.receita_diaria", return_value=linhas) as mock_rd:
            r = detectar_anomalias("2026-10-08", "2026-10-09")
        mock_rd.assert_called_once_with("0000", "2026-10-09")
        self.assertEqual([a["dia"] for a in r], ["2026-10-08"])
        self.assertEqual(self.conta("pedidos"), antes)


if __name__ == "__main__":
    unittest.main()
