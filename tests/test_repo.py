import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import src.db as db
import src.repo as repo
from tests.base import BancoTemporario


class TestCustos(BancoTemporario):
    def setUp(self):
        super().setUp()
        conn = db.get_connection()
        conn.execute("INSERT INTO produtos (id,titulo) VALUES ('A','Fone')")
        conn.commit()
        conn.close()

    def test_sem_custo_ate_cadastrar(self):
        self.assertEqual([p["id"] for p in repo.listar_produtos_sem_custo()], ["A"])
        repo.adicionar_custo("A", 50, "2026-01-01")
        self.assertEqual(repo.listar_produtos_sem_custo(), [])

    def test_historico_e_preservado(self):
        repo.adicionar_custo("A", 50, "2026-01-01")
        repo.adicionar_custo("A", 60, "2026-10-01")
        self.assertEqual([c["custo_unitario"] for c in repo.listar_custos("A")], [60, 50])

    def test_produto_inexistente(self):
        with self.assertRaisesRegex(ValueError, "não existe"):
            repo.adicionar_custo("ZZZ", 10)

    def test_valida_custo_e_data(self):
        with self.assertRaises(ValueError):
            repo.adicionar_custo("A", -1)
        with self.assertRaises(ValueError):
            repo.adicionar_custo("A", 10, "01/10/2026")
        self.assertEqual(self.conta("custos"), 0)

    def test_reexecutar_mesmo_custo_nao_cria_linha(self):  # etapa 2
        self.assertTrue(repo.adicionar_custo("A", 10, "2026-11-01"))
        self.assertFalse(repo.adicionar_custo("A", 10, "2026-11-01"))
        self.assertEqual(self.conta("custos"), 1)

    def test_mesma_vigencia_com_valor_diferente_nao_sobrescreve(self):  # etapa 2
        repo.adicionar_custo("A", 10, "2026-11-01")
        with self.assertRaisesRegex(ValueError, "já tem custo"):
            repo.adicionar_custo("A", 12, "2026-11-01")
        self.assertEqual([c["custo_unitario"] for c in repo.listar_custos("A")], [10])

    def test_custo_vale_a_partir_da_vigencia_nas_vendas(self):  # etapa 2, critério 1
        import src.metrics as m

        conn = db.get_connection()
        conn.executescript("""
        INSERT INTO pedidos (id,data_pedido,status,comprador_id) VALUES
            ('9','2026-11-05T10:00:00.000-03:00','paid','x');
        INSERT INTO itens_pedido (pedido_id,produto_id,quantidade,preco_unitario,taxa_ml) VALUES
            ('9','A',1,30,3);
        """)
        conn.close()
        repo.adicionar_custo("A", 10.0, "2026-11-01")
        self.assertEqual(repo.listar_custos("A")[0]["custo_unitario"], 10.0)
        venda = m.lucro_por_venda("2026-11-01", "2026-12-01")[0]
        self.assertEqual((venda["custo"], venda["lucro"]), (10, 17))


class TestDespesas(BancoTemporario):
    def test_lanca_e_lista_por_periodo(self):  # etapa 3
        repo.adicionar_despesa("anuncio", 30, "2026-10-10", "Product Ads outubro")
        repo.adicionar_despesa("outra", 20, "2026-11-01", "Embalagem")
        lista = repo.listar_despesas("2026-10-01", "2026-11-01")  # fim exclusivo
        self.assertEqual([(d["tipo"], d["valor"], d["data"]) for d in lista],
                         [("anuncio", 30, "2026-10-10")])

    def test_valida_entrada_e_nao_grava(self):  # etapa 3
        casos = [
            dict(tipo="frete", valor=10, data="2026-10-10", descricao="x"),
            dict(tipo="anuncio", valor=0, data="2026-10-10", descricao="x"),
            dict(tipo="anuncio", valor=-5, data="2026-10-10", descricao="x"),
            dict(tipo="anuncio", valor=10, data="10/10/2026", descricao="x"),
            dict(tipo="outra", valor=10, data="2026-10-10", descricao="  "),
        ]
        for caso in casos:
            with self.assertRaises(ValueError):
                repo.adicionar_despesa(**caso)
        self.assertEqual(self.conta("despesas"), 0)

    def test_cada_lancamento_e_uma_linha_nova(self):  # etapa 3: só INSERT
        repo.adicionar_despesa("outra", 20, "2026-10-10", "Embalagem")
        repo.adicionar_despesa("outra", 20, "2026-10-10", "Embalagem")
        self.assertEqual(self.conta("despesas"), 2)


class TestMigracao(unittest.TestCase):
    def test_banco_antigo_ganha_colunas_novas(self):
        with tempfile.TemporaryDirectory() as d, \
             patch.object(db, "DB_PATH", Path(d) / "antigo.db"):
            conn = sqlite3.connect(db.DB_PATH)
            conn.execute("CREATE TABLE pedidos (id TEXT PRIMARY KEY, data_pedido TEXT NOT NULL, "
                         "status TEXT NOT NULL, comprador_id TEXT)")
            conn.commit()
            conn.close()

            db.init_db()
            db.init_db()  # idempotente

            conn = db.get_connection()
            colunas = {r["name"] for r in conn.execute("PRAGMA table_info(pedidos)")}
            conn.close()
            self.assertTrue({"valor_total", "frete_vendedor"} <= colunas)


if __name__ == "__main__":
    unittest.main()
