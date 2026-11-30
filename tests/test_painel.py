import unittest
from datetime import date, timedelta

import src.db as db
from src.painel import blocos, formato, periodo
from src.painel.grafico import grafico_receita
from src.painel.pagina import renderizar_erro, renderizar_pagina
from tests.base import BancoTemporario

HOJE = date(2026, 10, 10)


class TestFormatoNovo(unittest.TestCase):
    def test_brl_curto(self):
        self.assertEqual(formato.formatar_brl_curto(850), "R$ 850")
        self.assertEqual(formato.formatar_brl_curto(1234), "R$ 1,2 mil")
        self.assertEqual(formato.formatar_brl_curto(3_400_000), "R$ 3,4 mi")

    def test_variacao(self):
        self.assertEqual(formato.variacao_pct(120, 100), 20)
        self.assertIsNone(formato.variacao_pct(10, 0))
        self.assertIsNone(formato.variacao_pct(None, 10))
        self.assertEqual(formato.formatar_variacao(12.34), "+12,3%")
        self.assertEqual(formato.formatar_variacao(-4), "−4,0%")
        self.assertEqual(formato.formatar_variacao(0.01), "0,0%")

    def test_periodo_anterior_tem_o_mesmo_tamanho(self):
        self.assertEqual(
            periodo.periodo_anterior(date(2026, 10, 1), date(2026, 10, 10)),
            (date(2026, 9, 21), date(2026, 9, 30)),
        )


class TestGrafico(unittest.TestCase):
    def test_dia_de_queda_e_destacado(self):
        linhas = [{"dia": "2026-10-01", "receita": 100, "pedidos": 1},
                  {"dia": "2026-10-02", "receita": 10, "pedidos": 1}]
        svg = grafico_receita(linhas, date(2026, 10, 1), date(2026, 10, 2), {"2026-10-02"})
        self.assertEqual(svg.count('class="barra"'), 1)
        self.assertEqual(svg.count('class="barra barra--queda"'), 1)
        self.assertIn('class="media"', svg)
        self.assertIn("1 dia(s) com queda", svg)


class TestAlertas(unittest.TestCase):
    RESUMO = {"itens_sem_custo": 0, "receita_sem_custo": 0, "cobertura_custo_pct": 100}

    def test_sem_alertas_mostra_status_tranquilo(self):
        html = blocos.alertas(self.RESUMO, [], [])
        self.assertIn('class="tranquilo"', html)
        self.assertNotIn('class="alertas"', html)

    def test_quedas_alem_do_limite_sao_resumidas(self):
        quedas = [{"dia": f"2026-10-{i:02d}", "receita": 1, "media_28d": 100, "queda_pct": 99}
                  for i in range(1, 9)]
        html = blocos.alertas(self.RESUMO, quedas, [])
        self.assertEqual(html.count("Queda</span>"), blocos.MAX_QUEDAS_LISTADAS)
        self.assertIn("e mais 3 dia(s)", html)

    def test_prejuizo_tem_titulo_escapado(self):
        p = [{"titulo": "<i>X", "margem": -12, "unidades": 2, "receita": 50}]
        html = blocos.alertas(self.RESUMO, [], p)
        self.assertIn("&lt;i&gt;X", html)
        self.assertIn("−R$ 12,00", html)


class TestPaginaCompleta(BancoTemporario):
    def setUp(self):
        super().setUp()
        conn = db.get_connection()
        with conn:
            conn.executescript("""
            INSERT INTO produtos (id,titulo) VALUES ('A','Fone'),('B','Cabo');
            INSERT INTO custos (produto_id,custo_unitario,vigente_desde) VALUES ('B',40,'2026-01-01');
            INSERT INTO precos_proprios (produto_id,preco,coletado_em) VALUES ('A',100,'2026-10-05');
            INSERT INTO precos_concorrentes (produto_id,concorrente_id,preco,coletado_em) VALUES
                ('A','M2',80,'2026-10-05');
            """)
            # 28 dias de R$ 100 seguidos de um dia de R$ 10 (queda de 90%); dados fictícios
            d0 = date(2026, 9, 1)
            for i in range(29):
                dia = (d0 + timedelta(days=i)).isoformat()
                valor = 10 if i == 28 else 100
                conn.execute("INSERT INTO pedidos (id,data_pedido,status,comprador_id) VALUES (?,?,?,?)",
                             (f"P{i}", f"{dia}T10:00:00.000-03:00", "paid", "teste"))
                conn.execute("INSERT INTO itens_pedido (pedido_id,produto_id,quantidade,preco_unitario,taxa_ml)"
                             " VALUES (?,?,?,?,?)", (f"P{i}", "A", 1, valor, 0))
            # produto B vendido abaixo do custo
            conn.execute("INSERT INTO pedidos (id,data_pedido,status,comprador_id) VALUES "
                         "('Q','2026-09-29T11:00:00.000-03:00','paid','teste')")
            conn.execute("INSERT INTO itens_pedido (pedido_id,produto_id,quantidade,preco_unitario,taxa_ml)"
                         " VALUES ('Q','B',1,30,3)")
        conn.close()

    def test_queda_prejuizo_e_comparacao(self):
        html = renderizar_pagina({"desde": ["2026-09-29"], "ate": ["2026-09-29"]}, HOJE)
        self.assertIn("Queda</span>", html)
        self.assertIn("barra--queda", html)
        self.assertIn("Prejuízo</span>", html)
        self.assertIn("−R$ 13,00", html)  # 30 − 3 − 40
        self.assertIn("delta--baixa", html)  # R$ 40 contra R$ 100 no dia anterior
        self.assertIn("+25,0%", html)  # 100 contra menor 80
        self.assertNotIn("<script", html)

    def test_periodo_longo_nao_quebra(self):
        html = renderizar_pagina({"desde": ["0001-01-01"], "ate": ["0001-01-02"]}, HOJE)
        self.assertIn("Nenhuma venda paga no período.", html)
        html = renderizar_pagina({"dias": ["900"]}, HOJE)
        self.assertIn("só são analisadas em períodos de até 1 ano", html)

    def test_pagina_de_erro(self):
        html = renderizar_erro()
        self.assertIn("Não foi possível carregar o painel", html)
        self.assertNotIn("<script", html)


if __name__ == "__main__":
    unittest.main()
