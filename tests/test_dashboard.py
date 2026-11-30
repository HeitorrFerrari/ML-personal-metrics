import unittest
from datetime import date

import src.dashboard as d
import src.db as db
from tests.base import BancoTemporario

HOJE = date(2026, 10, 10)


class TestFormatacao(unittest.TestCase):
    def test_brl(self):
        self.assertEqual(d.formatar_brl(1234.5), "R$ 1.234,50")
        self.assertEqual(d.formatar_brl(-10), "−R$ 10,00")
        self.assertEqual(d.formatar_brl(None), "—")

    def test_inteiro_e_pct(self):
        self.assertEqual(d.formatar_inteiro(12345), "12.345")
        self.assertEqual(d.formatar_pct(12.345), "12,3%")
        self.assertEqual(d.formatar_pct(None), "—")


class TestPeriodo(unittest.TestCase):
    def test_padrao_ultimos_30_dias(self):
        self.assertEqual(d.periodo_da_consulta({}, HOJE), (date(2026, 9, 11), HOJE))

    def test_atalho_dias(self):
        self.assertEqual(d.periodo_da_consulta({"dias": ["7"]}, HOJE), (date(2026, 10, 4), HOJE))

    def test_datas_explicitas(self):
        p = {"desde": ["2026-10-01"], "ate": ["2026-10-05"]}
        self.assertEqual(d.periodo_da_consulta(p, HOJE), (date(2026, 10, 1), date(2026, 10, 5)))

    def test_entrada_invalida_cai_no_padrao(self):
        for p in ({"desde": ["x'; DROP"], "ate": ["2026-10-05"]},
                  {"desde": ["2026-10-09"], "ate": ["2026-10-01"]},
                  {"dias": ["-3"]}):
            self.assertEqual(d.periodo_da_consulta(p, HOJE), (date(2026, 9, 11), HOJE))

    def test_fim_inclusivo_vira_ate_exclusivo(self):
        self.assertEqual(
            d._intervalo_metrics(date(2026, 10, 1), date(2026, 10, 5)),
            ("2026-10-01", "2026-10-06"),
        )


class TestPagina(BancoTemporario):
    def setUp(self):
        super().setUp()
        conn = db.get_connection()
        conn.executescript("""
        INSERT INTO produtos (id,titulo) VALUES ('A','Fone <b>'),('B','Cabo');
        INSERT INTO custos (produto_id,custo_unitario,vigente_desde) VALUES ('A',50,'2026-01-01');
        INSERT INTO pedidos (id,data_pedido,status,comprador_id) VALUES
            ('1','2026-10-05T10:00:00.000-03:00','paid','x'),
            ('2','2026-10-06T10:00:00.000-03:00','cancelled','x');
        INSERT INTO itens_pedido (pedido_id,produto_id,quantidade,preco_unitario,taxa_ml) VALUES
            ('1','A',2,100,10), ('1','B',1,30,3), ('2','A',5,100,10);
        INSERT INTO precos_proprios (produto_id,preco,coletado_em) VALUES ('A',100,'2026-10-05');
        INSERT INTO precos_concorrentes (produto_id,concorrente_id,preco,coletado_em) VALUES
            ('A','M2',80,'2026-10-05');
        """)
        conn.commit()
        conn.close()

    def test_renderiza_kpis_do_metrics(self):
        html = d.renderizar_pagina({"desde": ["2026-10-01"], "ate": ["2026-10-10"]}, HOJE)
        self.assertIn("R$ 230,00", html)          # receita só do pedido pago
        self.assertIn("Acima do menor", html)     # 100 contra 80
        self.assertIn("sem custo cadastrado", html)
        self.assertIn('class="barra"', html)

    def test_titulo_e_escapado(self):
        html = d.renderizar_pagina({}, HOJE)
        self.assertIn("Fone &lt;b&gt;", html)
        self.assertNotIn("Fone <b>", html)

    def test_periodo_sem_vendas(self):
        html = d.renderizar_pagina({"desde": ["2025-01-01"], "ate": ["2025-01-31"]}, HOJE)
        self.assertIn("Nenhuma venda paga no período.", html)
        self.assertIn("R$ 0,00", html)


if __name__ == "__main__":
    unittest.main()
