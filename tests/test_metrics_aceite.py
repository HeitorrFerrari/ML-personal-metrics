import unittest

import src.db as db
import src.metrics as m
from tests.base import BancoTemporario


class TestCriteriosDeAceiteMetricas(BancoTemporario):
    """Critérios de aceite de src/metrics.py que test_metrics.py não cobria."""

    def setUp(self):
        super().setUp()
        conn = db.get_connection()
        conn.executescript("""
        INSERT INTO produtos (id,titulo) VALUES ('A','Fone'),('B','Cabo');
        INSERT INTO custos (produto_id,custo_unitario,vigente_desde) VALUES
            ('A',50,'2026-01-01');
        INSERT INTO pedidos (id,data_pedido,status,frete_vendedor,comprador_id) VALUES
            ('1','2026-09-20T10:00:00.000-03:00','paid',0,'x'),
            ('2','2026-10-05T10:00:00.000-03:00','paid',0,'x');
        INSERT INTO itens_pedido (pedido_id,produto_id,quantidade,preco_unitario,taxa_ml) VALUES
            ('1','A',1,100,10), ('2','A',2,100,10), ('2','B',1,30,3);
        """)
        conn.commit()
        conn.close()

    def _executar(self, sql, params=()):
        conn = db.get_connection()
        try:
            conn.execute(sql, params)
            conn.commit()
        finally:
            conn.close()

    # Base: receita 330; margem = (100-10-50) + (200-20-100) = 40 + 80 = 120; B sem custo.

    def test_pedido_nao_pago_fica_fora(self):
        self._executar(
            "INSERT INTO pedidos (id,data_pedido,status,comprador_id) VALUES "
            "('4','2026-10-07T10:00:00.000-03:00','payment_required','x')"
        )
        self._executar(
            "INSERT INTO itens_pedido (pedido_id,produto_id,quantidade,preco_unitario,taxa_ml) "
            "VALUES ('4','A',1,500,0)"
        )
        self.assertEqual(m.resumo()["receita"], 330)

    def test_periodo_inclui_desde_e_exclui_ate(self):
        self._executar(
            "INSERT INTO pedidos (id,data_pedido,status,comprador_id) VALUES "
            "('4','2026-10-06T00:00:00.000-03:00','paid','x')"
        )
        self._executar(
            "INSERT INTO itens_pedido (pedido_id,produto_id,quantidade,preco_unitario,taxa_ml) "
            "VALUES ('4','A',1,500,0)"
        )
        # pedido 2 (05/10) entra com desde=05/10; pedido 4 (06/10) fica de fora com ate=06/10
        self.assertEqual(m.resumo("2026-10-05", "2026-10-06")["receita"], 230)
        # pedido 4 entra quando é a data inicial
        self.assertEqual(m.resumo("2026-10-06", "2026-10-07")["receita"], 500)

    def test_custo_vale_a_partir_do_proprio_dia(self):
        # novo custo de A (70) vigente em 05/10: o pedido 2 desse dia usa 70, não 50
        self._executar(
            "INSERT INTO custos (produto_id,custo_unitario,vigente_desde) VALUES ('A',70,'2026-10-05')"
        )
        # pedido 1: 100-10-50 = 40; pedido 2: 200-20-2*70 = 40
        self.assertEqual(m.resumo()["margem"], 80)

    def test_custo_nao_vale_antes_da_data_de_vigencia(self):
        self._executar("INSERT INTO produtos (id,titulo) VALUES ('C','Capa')")
        self._executar(
            "INSERT INTO custos (produto_id,custo_unitario,vigente_desde) VALUES ('C',10,'2026-10-01')"
        )
        self._executar(
            "INSERT INTO pedidos (id,data_pedido,status,comprador_id) VALUES "
            "('5','2026-09-30T10:00:00.000-03:00','paid','x')"
        )
        self._executar(
            "INSERT INTO itens_pedido (pedido_id,produto_id,quantidade,preco_unitario,taxa_ml) "
            "VALUES ('5','C',1,40,4)"
        )
        # B (sem custo, da base) + C (venda de 30/09, antes da vigência do custo de 01/10)
        self.assertEqual(m.resumo()["itens_sem_custo"], 2)

    def test_frete_rateado_soma_o_frete_do_pedido(self):
        # B passa a ter custo 0 para entrar na margem; frete 26 do pedido 2 rateia 200/230 e 30/230
        self._executar("UPDATE pedidos SET frete_vendedor = 26 WHERE id = '2'")
        self._executar(
            "INSERT INTO custos (produto_id,custo_unitario,vigente_desde) VALUES ('B',0,'2026-01-01')"
        )
        # pedido 1: 40; pedido 2: A 200-20-100-26*200/230 + B 30-3-0-26*30/230 = 80 + 27 - 26
        self.assertAlmostEqual(m.resumo()["margem"], 40 + 80 + 27 - 26)


if __name__ == "__main__":
    unittest.main()
