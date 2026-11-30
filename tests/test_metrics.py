import unittest

import src.db as db
import src.metrics as m
from tests.base import BancoTemporario


class TestMetrics(BancoTemporario):
    def setUp(self):
        super().setUp()
        conn = db.get_connection()
        conn.executescript("""
        INSERT INTO produtos (id,titulo) VALUES ('A','Fone'),('B','Cabo');
        INSERT INTO custos (produto_id,custo_unitario,vigente_desde) VALUES
            ('A',50,'2026-01-01'),('A',60,'2026-10-01');
        INSERT INTO pedidos (id,data_pedido,status,comprador_id) VALUES
            ('1','2026-09-20T10:00:00.000-03:00','paid','x'),
            ('2','2026-10-05T10:00:00.000-03:00','paid','x'),
            ('3','2026-10-06T10:00:00.000-03:00','cancelled','x');
        INSERT INTO itens_pedido (pedido_id,produto_id,quantidade,preco_unitario,taxa_ml) VALUES
            ('1','A',1,100,10), ('2','A',2,100,10), ('2','B',1,30,3), ('3','A',5,100,10);
        INSERT INTO precos_proprios (produto_id,preco,coletado_em) VALUES ('A',100,'2026-10-05');
        INSERT INTO precos_concorrentes (produto_id,concorrente_id,preco,coletado_em) VALUES
            ('A','M1',90,'2026-10-01'),('A','M2',80,'2026-10-05'),('A','M3',120,'2026-10-05');
        """)
        conn.commit()
        conn.close()

    def test_resumo(self):
        r = m.resumo()
        self.assertEqual((r["receita"], r["pedidos"], r["unidades"]), (330, 2, 4))
        self.assertEqual(r["ticket_medio"], 165)
        self.assertEqual(r["itens_sem_custo"], 1)

    def test_margem_usa_o_custo_da_data_da_venda(self):
        # (100-10-50) + (200-20-2*60) = 40 + 60
        self.assertEqual(m.resumo()["margem"], 100)

    def test_frete_e_rateado_e_abate_da_margem(self):
        conn = db.get_connection()
        conn.execute("UPDATE pedidos SET frete_vendedor = 26 WHERE id = '2'")  # A=200, B=30
        conn.commit()
        conn.close()
        r = m.resumo()
        self.assertEqual(r["frete"], 26)
        # frete de A no pedido 2 = 26 * 200/230; B sem custo fica fora da margem
        self.assertAlmostEqual(r["margem"], 100 - 26 * 200 / 230)

    def test_cancelado_fica_fora(self):
        self.assertEqual(m.resumo("2026-10-06", "2026-10-07")["receita"], 0)

    def test_filtro_de_periodo(self):
        self.assertEqual(m.resumo("2026-10-01", "2026-10-31")["receita"], 230)

    def test_periodo_vazio_nao_divide_por_zero(self):
        r = m.resumo("2030-01-01", "2030-02-01")
        self.assertEqual((r["ticket_medio"], r["margem_pct"]), (0, None))

    def test_top_produtos_ordena_por_receita(self):
        self.assertEqual([p["produto_id"] for p in m.top_produtos()], ["A", "B"])

    def test_receita_diaria(self):
        self.assertEqual([d["dia"] for d in m.receita_diaria()], ["2026-09-20", "2026-10-05"])

    def test_posicao_usa_so_a_ultima_coleta(self):
        p = m.posicao_preco()[0]
        self.assertEqual((p["menor_concorrente"], p["media_concorrentes"]), (80, 100))

    def test_cobertura_de_custo(self):  # B3
        r = m.resumo()
        # com custo: A (100 + 200); sem custo: B (30)
        self.assertEqual((r["receita_com_custo"], r["receita_sem_custo"]), (300, 30))
        self.assertAlmostEqual(r["cobertura_custo_pct"], 300 / 330 * 100)

    def test_cobertura_sem_vendas_e_none(self):  # B3
        r = m.resumo("2030-01-01", "2030-02-01")
        self.assertEqual((r["receita_sem_custo"], r["cobertura_custo_pct"]), (0, None))

    def _inserir_prejuizo(self):
        conn = db.get_connection()
        conn.executescript("""
        INSERT INTO produtos (id,titulo) VALUES ('E','Caro'),('C','Caixa');
        INSERT INTO custos (produto_id,custo_unitario,vigente_desde) VALUES
            ('E',300,'2026-01-01'),('C',100,'2026-01-01');
        INSERT INTO itens_pedido (pedido_id,produto_id,quantidade,preco_unitario,taxa_ml) VALUES
            ('1','E',1,100,0), ('2','C',1,50,5), ('1','B',1,1,0);
        """)
        conn.close()

    def test_produtos_prejuizo_ordena_pior_primeiro(self):  # B4
        self._inserir_prejuizo()
        lista = m.produtos_prejuizo()
        # E: 100 - 300 = -200; C: 50 - 5 - 100 = -55; A tem margem positiva; B não tem custo
        self.assertEqual([(p["produto_id"], p["margem"]) for p in lista], [("E", -200), ("C", -55)])

    def test_produtos_prejuizo_respeita_periodo(self):  # B4
        self._inserir_prejuizo()
        self.assertEqual([p["produto_id"] for p in m.produtos_prejuizo("2026-10-01", "2026-10-31")], ["C"])

    def test_produtos_prejuizo_periodo_vazio(self):  # B4
        self.assertEqual(m.produtos_prejuizo("2030-01-01", "2030-02-01"), [])

    def _despesas(self):
        import src.repo as repo

        repo.adicionar_despesa("anuncio", 30, "2026-10-10", "Product Ads outubro")
        repo.adicionar_despesa("outra", 20, "2026-10-15", "Embalagem")
        repo.adicionar_despesa("outra", 25, "2026-11-01", "Fora do período")

    def test_lucro_por_venda_custo_e_lucro_so_com_custo_completo(self):  # etapa 4
        vendas = m.lucro_por_venda()
        self.assertEqual([v["pedido_id"] for v in vendas], ["2", "1"])  # mais recente primeiro
        pedido1, pedido2 = vendas[1], vendas[0]
        # pedido 1: A 100 − taxa 10 − custo 50 = 40
        self.assertEqual((pedido1["receita"], pedido1["custo"], pedido1["lucro"]), (100, 50, 40))
        # pedido 2 tem B sem custo: custo e lucro saem None, nunca 0
        self.assertEqual((pedido2["receita"], pedido2["custo"], pedido2["lucro"]), (230, None, None))
        self.assertNotIn("comprador_id", pedido1)

    def test_lucro_por_venda_com_todos_os_custos(self):  # etapa 4
        import src.repo as repo

        repo.adicionar_custo("B", 10, "2026-01-01")
        pedido2 = m.lucro_por_venda("2026-10-01", "2026-10-31")[0]
        # A: 200 − 20 − 120 = 60; B: 30 − 3 − 10 = 17
        self.assertEqual((pedido2["custo"], pedido2["lucro"]), (130, 77))

    def test_lucro_periodo_desconta_despesas_e_avisa_cobertura_parcial(self):  # etapa 4
        self._despesas()
        p = m.lucro_periodo("2026-10-01", "2026-10-31")
        self.assertEqual((p["faturamento"], p["lucro_bruto"]), (230, 60))  # só A tem custo em outubro
        self.assertEqual((p["despesas_anuncio"], p["despesas_outras"]), (30, 20))
        self.assertEqual(p["lucro_liquido"], 10)  # 60 − 50
        self.assertLess(p["cobertura_custo_pct"], 100)
        self.assertIn("Lucro parcial", p["aviso"])

    def test_lucro_periodo_sem_aviso_com_cobertura_total(self):  # etapa 4
        import src.repo as repo

        self._despesas()
        repo.adicionar_custo("B", 10, "2026-01-01")
        p = m.lucro_periodo()
        self.assertEqual((p["faturamento"], p["lucro_bruto"]), (330, 117))
        self.assertEqual(p["despesas_total"], 75)  # inclui a de 2026-11-01
        self.assertEqual(p["lucro_liquido"], 42)
        self.assertEqual((p["cobertura_custo_pct"], p["aviso"]), (100.0, None))

    def test_lucro_periodo_sem_vendas_e_sem_erro(self):  # etapa 4
        p = m.lucro_periodo("2030-01-01", "2030-02-01")
        self.assertEqual((p["faturamento"], p["lucro_liquido"], p["cobertura_custo_pct"]), (0, 0, None))


class TestPrejuizoSemCusto(BancoTemporario):
    def test_sem_custo_cadastrado_devolve_lista_vazia(self):  # B4
        conn = db.get_connection()
        conn.executescript("""
        INSERT INTO produtos (id,titulo) VALUES ('X','Sem custo');
        INSERT INTO pedidos (id,data_pedido,status,comprador_id) VALUES
            ('1','2026-10-01T10:00:00.000-03:00','paid','x');
        INSERT INTO itens_pedido (pedido_id,produto_id,quantidade,preco_unitario,taxa_ml) VALUES
            ('1','X',1,10,5);
        """)
        conn.close()
        self.assertEqual(m.produtos_prejuizo(), [])
        self.assertEqual(m.resumo()["cobertura_custo_pct"], 0.0)


if __name__ == "__main__":
    unittest.main()
