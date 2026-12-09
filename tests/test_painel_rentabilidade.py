"""Painel: rentabilidade por produto (spec 002) e resumo de ontem."""

import unittest
from datetime import date

import src.db as db
import src.repo as repo
from src.painel import blocos
from src.painel.pagina import renderizar_pagina
from tests.base import BancoTemporario

HOJE = date(2026, 10, 31)
OUTUBRO = {"desde": ["2026-10-01"], "ate": ["2026-10-31"]}


def _linha(**extra) -> dict:
    base = {
        "produto_id": "A", "titulo": "Fone", "unidades": 5, "receita": 125.0, "custo": 80.0,
        "lucro_bruto": 45.0, "lucro_por_unidade": 9.0, "ads": 114.44, "lucro_apos_ads": -69.44,
        "acos_pct": 91.6, "acos_maximo_pct": 36.0, "ponto_equilibrio_unidades": 13, "aviso": None,
    }
    base.update(extra)
    return base


def _estoque(**extra) -> dict:
    base = {"produto_id": "A", "comprado": 70, "vendidas": 5, "quantidade": 65,
            "custo_medio": 16.0, "valor_parado": 1040.0, "aviso": None}
    base.update(extra)
    return base


class TestTabelaRentabilidade(unittest.TestCase):
    def test_mostra_lucro_ads_acos_e_equilibrio(self):
        html = blocos.tabela_rentabilidade([_linha()], {"A": _estoque()})
        self.assertIn("R$ 16,00", html)
        self.assertIn(">65<", html)
        self.assertIn("R$ 45,00", html)
        self.assertIn('class="num forte negativo">−R$ 69,44', html)
        self.assertIn("91,6%", html)
        self.assertIn("36,0%", html)
        self.assertIn("13 unid.", html)

    def test_produto_sem_lote_mostra_sem_custo_nunca_zero(self):
        linha = _linha(custo=None, lucro_bruto=None, lucro_apos_ads=None, lucro_por_unidade=None,
                       acos_maximo_pct=None, ponto_equilibrio_unidades=None,
                       aviso="5 venda(s) sem lote de compra: lucro não calculado.")
        estoque = _estoque(comprado=0, quantidade=-5, custo_medio=None, valor_parado=None,
                           aviso="Sem lote de compra cadastrado.")
        html = blocos.tabela_rentabilidade([linha], {"A": estoque})
        self.assertEqual(html.count("sem custo</span>"), 3)  # custo médio, lucro bruto, após ADS
        self.assertNotIn("R$ 0,00", html)
        self.assertIn("Sem lote de compra cadastrado.", html)
        self.assertIn('title="sem lote de compra cadastrado">—', html)

    def test_produto_so_com_ads_mostra_sem_venda(self):
        linha = _linha(unidades=0, receita=0.0, lucro_bruto=None, lucro_apos_ads=None, acos_pct=None,
                       acos_maximo_pct=None, ponto_equilibrio_unidades=None, aviso="Sem vendas no período: só ADS.")
        html = blocos.tabela_rentabilidade([linha], {})
        self.assertEqual(html.count("sem venda</span>"), 2)
        self.assertIn("Sem vendas no período: só ADS.", html)

    def test_titulo_escapado_e_estado_vazio(self):
        html = blocos.tabela_rentabilidade([_linha(titulo="<b>Fone</b>")], {})
        self.assertIn("&lt;b&gt;Fone&lt;/b&gt;", html)
        self.assertIn("Sem vendas nem ADS", blocos.tabela_rentabilidade([], {}))


class TestResumoOntem(unittest.TestCase):
    def test_resumo_igual_ao_log_do_scheduler(self):
        r = {"receita": 49.9, "pedidos": 1, "margem": 14.31, "margem_pct": 28.7,
             "cobertura_custo_pct": 100.0}
        html = blocos.resumo_ontem(r, [{"titulo": "Cabo", "margem": -2.0}], date(2026, 10, 30))
        self.assertIn("30/10/2026", html)
        self.assertIn("R$ 49,90", html)
        self.assertIn("R$ 14,31", html)
        self.assertIn("custo cobre 100,0%", html)
        self.assertIn("1 produto(s)", html)

    def test_dia_sem_vendas(self):
        r = {"receita": 0.0, "pedidos": 0, "margem": 0.0, "margem_pct": None,
             "cobertura_custo_pct": None}
        self.assertIn("sem vendas", blocos.resumo_ontem(r, [], date(2026, 10, 30)))


class TestPaginaComRentabilidade(BancoTemporario):
    def setUp(self):
        super().setUp()
        conn = db.get_connection()
        with conn:
            conn.executescript("""
            INSERT INTO produtos (id,titulo) VALUES ('A','Fone'),('B','Cabo');
            INSERT INTO pedidos (id,data_pedido,status,frete_vendedor,comprador_id) VALUES
                ('1','2026-10-05T10:00:00.000-03:00','paid',13.85,'comprador-secreto'),
                ('2','2026-10-30T10:00:00.000-04:00','paid',0,'comprador-secreto');
            INSERT INTO itens_pedido (pedido_id,produto_id,quantidade,preco_unitario,taxa_ml) VALUES
                ('1','A',1,49.90,5.74), ('2','B',1,30,3);
            INSERT INTO despesas (tipo,descricao,valor,data,produto_id) VALUES
                ('anuncio','ADS do fone',114.44,'2026-10-10','A');
            """)
        conn.close()
        repo.adicionar_compra("A", 70, 16.0, "2026-01-01")

    def test_secao_de_rentabilidade_com_dados_do_banco(self):
        html = renderizar_pagina(OUTUBRO, HOJE)
        self.assertIn("Rentabilidade por produto", html)
        self.assertIn("R$ 14,31", html)  # 49,90 − 5,74 − 13,85 − 16,00
        self.assertIn("−R$ 100,13", html)  # 14,31 − 114,44
        self.assertIn(">69<", html)  # 70 comprados − 1 vendido
        self.assertIn("sem custo</span>", html)  # B sem lote

    def test_resumo_de_ontem_na_pagina(self):
        html = renderizar_pagina(OUTUBRO, HOJE)
        self.assertIn("Ontem <span>30/10/2026</span>", html)
        self.assertIn("R$ 30,00", html)
        self.assertIn('ontem__valor">sem custo<', html)  # B vendeu ontem sem custo: margem não é zero

    def test_sem_dado_sensivel_nem_script_nem_formulario_de_escrita(self):
        html = renderizar_pagina(OUTUBRO, HOJE)
        self.assertNotIn("comprador-secreto", html)
        self.assertNotIn("<script", html)
        self.assertNotIn('method="post"', html.lower())


if __name__ == "__main__":
    unittest.main()
