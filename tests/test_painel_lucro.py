"""Painel: lucro líquido, cascata, gastos e lucro por venda (spec 001)."""

import unittest
from datetime import date

import src.db as db
import src.repo as repo
from src.painel import blocos, grafico
from src.painel.pagina import renderizar_pagina
from tests.base import BancoTemporario

HOJE = date(2026, 10, 31)


def _lucro(**extra) -> dict:
    base = {
        "faturamento": 330.0, "lucro_bruto": 60.0, "despesas_anuncio": 30.0, "despesas_outras": 20.0,
        "despesas_total": 50.0, "lucro_liquido": 10.0, "cobertura_custo_pct": 69.7,
        "itens_sem_custo": 1, "aviso": "Lucro parcial: 69.7% da receita tem custo cadastrado; 1 item(ns) sem custo.",
    }
    base.update(extra)
    return base


class TestCascata(unittest.TestCase):
    def test_etapas_fecham_no_lucro_liquido(self):
        etapas = blocos.etapas_cascata(_lucro(), receita_sem_custo=100.0)
        rotulos = [e["rotulo"] for e in etapas]
        self.assertEqual(rotulos, ["Faturamento", "Receita sem custo cadastrado", "Taxas ML, frete e custo",
                                   "Lucro bruto", "Anúncios", "Outras despesas", "Lucro líquido"])
        valores = {e["rotulo"]: e["valor"] for e in etapas}
        self.assertEqual(valores["Taxas ML, frete e custo"], -170.0)  # 330 − 100 − 60
        # cada saída desce do nível anterior; o fim das saídas bate com os totais do backend
        self.assertEqual(etapas[2]["ate"], 60.0)
        self.assertEqual(etapas[5]["ate"], 10.0)
        self.assertEqual(etapas[-1]["valor"], 10.0)

    def test_sem_receita_sem_custo_nao_mostra_a_etapa(self):
        etapas = blocos.etapas_cascata(_lucro(aviso=None, itens_sem_custo=0), receita_sem_custo=0)
        self.assertNotIn("Receita sem custo cadastrado", [e["rotulo"] for e in etapas])

    def test_despesa_zero_nao_vira_menos_zero(self):
        html = blocos.cascata(_lucro(despesas_outras=0.0, despesas_total=30.0), 100.0)
        self.assertNotIn("−0,0%", html)
        self.assertNotIn("-0,0%", html)

    def test_lucro_negativo_em_preto_com_seta(self):
        html = blocos.cascata(_lucro(lucro_liquido=-25.0), 100.0)
        self.assertIn("cascata__barra--final-negativo", html)
        self.assertIn('class="num forte negativo">−R$ 25,00', html)

    def test_aviso_de_cobertura_aparece(self):
        html = blocos.cascata(_lucro(), 100.0)
        self.assertIn("cascata__aviso", html)
        self.assertIn("Lucro parcial", html)

    def test_periodo_vazio(self):
        vazio = _lucro(faturamento=0, lucro_bruto=0, despesas_anuncio=0, despesas_outras=0,
                       despesas_total=0, lucro_liquido=0, cobertura_custo_pct=None, aviso=None)
        self.assertIn("Sem vendas pagas nem despesas", blocos.cascata(vazio, 0))


class TestGastosEVendas(unittest.TestCase):
    def test_despesas_escapadas_e_totais(self):
        despesas = [{"id": 1, "tipo": "anuncio", "descricao": "<b>Ads</b>", "valor": 30.0, "data": "2026-10-10"}]
        html = blocos.tabela_despesas(despesas, _lucro())
        self.assertIn("&lt;b&gt;Ads&lt;/b&gt;", html)
        self.assertNotIn("<b>Ads", html)
        self.assertIn("10/10/2026", html)
        self.assertIn("Total de despesas", html)
        self.assertIn("R$ 50,00", html)

    def test_sem_despesas_ensina_o_lancamento(self):
        html = blocos.tabela_despesas([], _lucro())
        self.assertIn("Nenhuma despesa lançada", html)
        self.assertIn("python -m src.repo despesa", html)

    def test_venda_sem_custo_nunca_mostra_zero(self):
        vendas = [{"pedido_id": "9", "data_pedido": "2026-10-05T10:00:00.000-04:00", "receita": 30.0,
                   "taxas": 3.0, "frete": 0.0, "custo": None, "lucro": None, "itens_sem_custo": 1}]
        html = blocos.tabela_vendas(vendas)
        self.assertIn("sem custo</span>", html)
        self.assertIn('title="item sem custo cadastrado">—', html)

    def test_venda_com_prejuizo_e_resto_em_details(self):
        vendas = [{"pedido_id": str(i), "data_pedido": "2026-10-05T10:00:00.000-03:00", "receita": 10.0,
                   "taxas": 1.0, "frete": 0.0, "custo": 12.0, "lucro": -3.0, "itens_sem_custo": 0}
                  for i in range(blocos.MAX_VENDAS_TOTAL + 5)]
        html = blocos.tabela_vendas(vendas)
        self.assertIn('class="num forte negativo">−R$ 3,00', html)
        self.assertIn(f"Ver mais {blocos.MAX_VENDAS_TOTAL - blocos.MAX_VENDAS_VISIVEIS} venda(s)", html)
        self.assertIn("Mostrando 200 de 205 vendas", html)


class TestHeroiEAlertas(unittest.TestCase):
    RESUMO = {"receita": 330.0, "pedidos": 2, "unidades": 4, "itens_sem_custo": 0,
              "receita_sem_custo": 0, "cobertura_custo_pct": 100}

    def test_heroi_mostra_lucro_parcial(self):
        html = blocos.heroi(self.RESUMO, None, "", _lucro(), None)
        self.assertIn("Lucro líquido", html)
        self.assertIn("R$ 10,00", html)
        self.assertIn("Parcial</span>", html)
        self.assertIn("custo cobre 69,7% da receita", html)

    def test_heroi_sem_aviso_nao_marca_parcial(self):
        html = blocos.heroi(self.RESUMO, None, "", _lucro(aviso=None, itens_sem_custo=0), None)
        self.assertNotIn("Parcial</span>", html)

    def test_alerta_de_lucro_negativo(self):
        html = blocos.alertas(self.RESUMO, [], [], _lucro(lucro_liquido=-5.0))
        self.assertIn("Lucro</span>", html)
        self.assertIn('alertas__conta">1<', html)


class TestEixoDoGrafico(unittest.TestCase):
    def test_margem_esquerda_cabe_o_rotulo_mais_longo(self):
        # 9px de fonte mono ≈ 5,5px por caractere; "R$ 999,9 mil" precisa caber antes do eixo
        self.assertGreaterEqual(grafico.M_ESQ - 8, len("R$ 999,9 mil") * 5.5)


class TestPaginaComLucro(BancoTemporario):
    def setUp(self):
        super().setUp()
        conn = db.get_connection()
        with conn:
            conn.executescript("""
            INSERT INTO produtos (id,titulo) VALUES ('A','Fone'),('B','Cabo');
            INSERT INTO pedidos (id,data_pedido,status,frete_vendedor,comprador_id) VALUES
                ('1','2026-10-05T10:00:00.000-03:00','paid',0,'comprador-secreto'),
                ('2','2026-10-06T10:00:00.000-04:00','paid',0,'comprador-secreto');
            INSERT INTO itens_pedido (pedido_id,produto_id,quantidade,preco_unitario,taxa_ml) VALUES
                ('1','A',1,100,10), ('2','A',2,100,10), ('2','B',1,30,3);
            """)
        conn.close()
        repo.adicionar_custo("A", 50, "2026-01-01")
        repo.adicionar_despesa("anuncio", 30, "2026-10-10", "Product Ads <outubro>")
        repo.adicionar_despesa("outra", 20, "2026-10-15", "Embalagem")
        repo.adicionar_despesa("outra", 99, "2026-11-01", "Fora do período")

    def test_lucro_e_gastos_do_periodo(self):
        html = renderizar_pagina({"desde": ["2026-10-01"], "ate": ["2026-10-31"]}, HOJE)
        # lucro bruto: A 300 − 30 − 150 = 120; despesas 50; líquido 70 (B sem custo fica fora)
        self.assertIn("R$ 70,00", html)
        self.assertIn("lucro bruto R$ 120,00", html)
        self.assertIn("Product Ads &lt;outubro&gt;", html)
        self.assertNotIn("Fora do período", html)
        self.assertIn("Parcial</span>", html)
        self.assertIn("sem custo</span>", html)  # pedido 2 tem B sem custo
        self.assertIn("Do faturamento ao lucro líquido", html)

    def test_sem_dado_sensivel_nem_script_nem_formulario_de_escrita(self):
        html = renderizar_pagina({"desde": ["2026-10-01"], "ate": ["2026-10-31"]}, HOJE)
        self.assertNotIn("comprador-secreto", html)
        self.assertNotIn("<script", html)
        self.assertNotIn('method="post"', html.lower())


if __name__ == "__main__":
    unittest.main()
