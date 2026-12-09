"""Spec 002: lotes de compra, kit por anúncio, rentabilidade por venda/produto e simulador."""
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import src.db as db
import src.metrics as m
import src.repo as repo
from tests.base import BancoTemporario

DIA_VENDA = "2026-01-10T10:00:00.000-03:00"


def _pedido(conn, pedido_id, data, status="paid", frete=0.0):
    conn.execute(
        "INSERT INTO pedidos (id, data_pedido, status, frete_vendedor, comprador_id) VALUES (?,?,?,?,?)",
        (pedido_id, data, status, frete, "comprador-x"),
    )


def _item(conn, pedido_id, produto_id, quantidade, preco, taxa=0.0):
    conn.execute(
        """INSERT INTO itens_pedido (pedido_id, produto_id, quantidade, preco_unitario, taxa_ml)
           VALUES (?,?,?,?,?)""",
        (pedido_id, produto_id, quantidade, preco, taxa),
    )


class _Base(BancoTemporario):
    def setUp(self):
        super().setUp()
        self.executar("INSERT INTO produtos (id,titulo) VALUES ('A','Fone'),('B','Cabo')")

    def executar(self, sql, params=()):
        conn = db.get_connection()
        try:
            with conn:
                conn.execute(sql, params)
        finally:
            conn.close()

    def gravar(self, fn):
        conn = db.get_connection()
        try:
            with conn:
                fn(conn)
        finally:
            conn.close()


class TestMigracao(BancoTemporario):  # tarefa 1
    def colunas(self, tabela):
        conn = db.get_connection()
        try:
            return {r["name"] for r in conn.execute(f"PRAGMA table_info({tabela})")}
        finally:
            conn.close()

    def test_tabelas_e_colunas_novas(self):
        self.assertTrue({"produto_id", "data", "quantidade", "custo_unitario"} <= self.colunas("compras"))
        self.assertTrue({"item_id", "produto_id", "unidades_por_venda"} <= self.colunas("anuncios_produto"))
        self.assertIn("produto_id", self.colunas("despesas"))

    def test_init_db_pode_rodar_de_novo(self):
        db.init_db()
        db.init_db()
        self.assertEqual(self.conta("compras"), 0)

    def test_banco_antigo_ganha_produto_id_em_despesas_sem_perder_dados(self):
        with tempfile.TemporaryDirectory() as d:
            caminho = Path(d) / "antigo.db"
            antigo = sqlite3.connect(caminho)
            antigo.executescript("""
                CREATE TABLE despesas (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, tipo TEXT NOT NULL,
                    descricao TEXT NOT NULL, valor REAL NOT NULL, data TEXT NOT NULL,
                    criado_em TEXT NOT NULL DEFAULT (datetime('now')));
                INSERT INTO despesas (tipo, descricao, valor, data) VALUES ('anuncio','ads',10,'2026-01-02');
            """)
            antigo.commit()
            antigo.close()

            with patch.object(db, "DB_PATH", caminho):
                db.init_db()
                conn = db.get_connection()
                linha = conn.execute("SELECT valor, produto_id FROM despesas").fetchone()
                conn.close()
            self.assertEqual((linha["valor"], linha["produto_id"]), (10, None))


class TestLotes(_Base):  # tarefa 2
    def test_lote_de_70_a_16(self):
        repo.adicionar_compra("A", 70, 16.0, "2026-01-01")
        e = repo.estoque_produto("A")
        self.assertEqual((e["quantidade"], e["vendidas"]), (70, 0))
        self.assertEqual(e["custo_medio"], 16.0)
        self.assertEqual(e["valor_parado"], 1120.0)

    def test_estoque_e_70_menos_vendidas(self):
        repo.adicionar_compra("A", 70, 16.0, "2026-01-01")
        self.gravar(lambda c: (_pedido(c, "1", DIA_VENDA), _item(c, "1", "A", 5, 25.0)))
        e = repo.estoque_produto("A")
        self.assertEqual((e["quantidade"], e["vendidas"], e["custo_medio"]), (65, 5, 16.0))

    def test_dois_lotes_usam_media_ponderada_e_sao_reproduziveis(self):
        repo.adicionar_compra("A", 10, 16.0, "2026-01-01")
        repo.adicionar_compra("A", 10, 20.0, "2026-01-05")
        self.gravar(lambda c: (_pedido(c, "1", DIA_VENDA), _item(c, "1", "A", 15, 40.0)))
        primeira = m.rentabilidade_venda()
        segunda = m.rentabilidade_venda()
        self.assertEqual(primeira, segunda)
        self.assertEqual(primeira[0]["custo"], 15 * 18.0)  # (10×16 + 10×20) / 20 = 18
        e = repo.estoque_produto("A")
        self.assertEqual((e["quantidade"], e["custo_medio"]), (5, 18.0))

    def test_media_muda_quando_entra_lote_novo_depois_de_venda(self):
        repo.adicionar_compra("A", 10, 16.0, "2026-01-01")
        self.gravar(lambda c: (_pedido(c, "1", "2026-01-05T10:00:00.000-03:00"),
                               _item(c, "1", "A", 10, 40.0)))
        repo.adicionar_compra("A", 10, 20.0, "2026-01-10")
        self.gravar(lambda c: (_pedido(c, "2", "2026-01-15T10:00:00.000-03:00"),
                               _item(c, "2", "A", 5, 40.0)))
        custos = {v["pedido_id"]: v["custo"] for v in m.rentabilidade_venda()}
        self.assertEqual(custos["1"], 10 * 16.0)
        self.assertEqual(custos["2"], 5 * 20.0)  # estoque era só do lote de 20

    def test_venda_antes_do_lote_fica_sem_custo(self):
        self.gravar(lambda c: (_pedido(c, "1", "2026-01-01T10:00:00.000-03:00"),
                               _item(c, "1", "A", 1, 40.0)))
        repo.adicionar_compra("A", 10, 16.0, "2026-01-05")
        v = m.rentabilidade_venda()[0]
        self.assertIsNone(v["custo"])
        self.assertIsNone(v["lucro"])

    def test_repetir_o_mesmo_lote_nao_duplica(self):
        self.assertTrue(repo.adicionar_compra("A", 70, 16.0, "2026-01-01"))
        self.assertFalse(repo.adicionar_compra("A", 70, 16.0, "2026-01-01"))
        self.assertEqual(self.conta("compras"), 1)

    def test_validacoes(self):
        with self.assertRaises(ValueError):
            repo.adicionar_compra("A", 0, 16.0, "2026-01-01")
        with self.assertRaises(ValueError):
            repo.adicionar_compra("A", 10, -1, "2026-01-01")
        with self.assertRaises(ValueError):
            repo.adicionar_compra("Z", 10, 16.0, "2026-01-01")
        with self.assertRaises(ValueError):
            repo.adicionar_compra("A", 10, 16.0, "01/01/2026")

    def test_listar_compras_em_ordem_de_data(self):
        repo.adicionar_compra("A", 10, 20.0, "2026-01-05")
        repo.adicionar_compra("A", 10, 16.0, "2026-01-01")
        self.assertEqual([c["custo_unitario"] for c in repo.listar_compras("A")], [16.0, 20.0])


class TestKit(_Base):  # tarefa 3
    def test_mapear_e_upsert(self):
        repo.mapear_anuncio("MLB2", "A", 2)
        repo.mapear_anuncio("MLB2", "A", 3)
        self.assertEqual(self.conta("anuncios_produto"), 1)
        conn = db.get_connection()
        unidades = conn.execute("SELECT unidades_por_venda FROM anuncios_produto").fetchone()[0]
        conn.close()
        self.assertEqual(unidades, 3)

    def test_mapear_validacoes(self):
        with self.assertRaises(ValueError):
            repo.mapear_anuncio("MLB2", "A", 4)
        with self.assertRaises(ValueError):
            repo.mapear_anuncio("MLB2", "Z", 1)

    def test_kit_de_2_custa_duas_unidades_e_frete_uma_vez(self):
        self.executar("INSERT INTO produtos (id,titulo) VALUES ('MLB2','Fone kit 2')")
        repo.mapear_anuncio("MLB2", "A", 2)
        repo.adicionar_compra("A", 10, 16.0, "2026-01-01")
        self.gravar(lambda c: (_pedido(c, "1", DIA_VENDA, frete=13.85),
                               _item(c, "1", "MLB2", 1, 99.80, taxa=5.74)))
        v = m.rentabilidade_venda()[0]
        self.assertEqual((v["unidades"], v["custo"]), (2, 32.0))
        self.assertAlmostEqual(v["lucro"], 99.80 - 5.74 - 13.85 - 32.0)
        self.assertEqual(m.resumo()["unidades"], 2)
        self.assertEqual([(p["produto_id"], p["unidades"]) for p in m.top_produtos()], [("A", 2)])

    def test_sem_mapeamento_o_anuncio_e_o_proprio_produto(self):
        self.executar("INSERT INTO produtos (id,titulo) VALUES ('MLB9','Cabo')")
        self.gravar(lambda c: (_pedido(c, "1", DIA_VENDA), _item(c, "1", "MLB9", 1, 30.0)))
        self.assertEqual(m.resumo()["unidades"], 1)


class TestRentabilidade(_Base):  # tarefa 4
    def test_venda_de_49_90_sobra_14_31(self):
        repo.adicionar_compra("A", 10, 16.0, "2026-01-01")
        self.gravar(lambda c: (_pedido(c, "1", DIA_VENDA, frete=13.85),
                               _item(c, "1", "A", 1, 49.90, taxa=5.74)))
        v = m.rentabilidade_venda()[0]
        self.assertAlmostEqual(v["recebido"], 30.31)
        self.assertAlmostEqual(v["lucro"], 14.31)

    def test_produto_sem_lote_tem_lucro_none_e_aviso(self):
        self.gravar(lambda c: (_pedido(c, "1", DIA_VENDA), _item(c, "1", "B", 1, 30.0, taxa=3.0)))
        self.assertIsNone(m.rentabilidade_venda()[0]["lucro"])
        p = m.rentabilidade_produto()[0]
        self.assertEqual(p["produto_id"], "B")
        self.assertIsNone(p["lucro_bruto"])
        self.assertIsNotNone(p["aviso"])

    def test_ads_acos_e_ponto_de_equilibrio(self):
        # lucro bruto de 9,00 por unidade: 49,90 − 5,74 − 13,85 − custo 21,31
        repo.adicionar_compra("A", 10, 21.31, "2026-01-01")
        self.gravar(lambda c: (_pedido(c, "1", DIA_VENDA, frete=13.85),
                               _item(c, "1", "A", 1, 49.90, taxa=5.74)))
        self.executar(
            "INSERT INTO despesas (tipo, descricao, valor, data, produto_id) VALUES (?,?,?,?,?)",
            ("anuncio", "ads Fone", 114.44, "2026-01-15", "A"),
        )
        p = m.rentabilidade_produto()[0]
        self.assertAlmostEqual(p["lucro_por_unidade"], 9.0)
        self.assertAlmostEqual(p["lucro_bruto"], 9.0)
        self.assertAlmostEqual(p["ads"], 114.44)
        self.assertAlmostEqual(p["lucro_apos_ads"], 9.0 - 114.44)
        self.assertEqual(p["ponto_equilibrio_unidades"], 13)  # 114,44 / 9 = 12,7 → 13
        self.assertAlmostEqual(p["acos_maximo_pct"], 9.0 / 49.90 * 100, places=4)
        self.assertAlmostEqual(p["acos_pct"], 114.44 / 49.90 * 100, places=4)

    def test_ads_sem_produto_fica_fora_do_produto_mas_no_total(self):
        repo.adicionar_compra("A", 10, 16.0, "2026-01-01")
        self.gravar(lambda c: (_pedido(c, "1", DIA_VENDA), _item(c, "1", "A", 1, 49.90)))
        self.executar("INSERT INTO despesas (tipo, descricao, valor, data) VALUES ('anuncio','conta',100,'2026-01-15')")
        self.assertEqual(m.rentabilidade_produto()[0]["ads"], 0.0)
        self.assertEqual(m.lucro_periodo()["despesas_total"], 100)

    def test_ads_de_produto_sem_venda_aparece_sem_lucro(self):
        self.executar(
            "INSERT INTO despesas (tipo, descricao, valor, data, produto_id) VALUES (?,?,?,?,?)",
            ("anuncio", "ads Cabo", 50.0, "2026-01-15", "B"),
        )
        p = next(x for x in m.rentabilidade_produto() if x["produto_id"] == "B")
        self.assertIsNone(p["lucro_apos_ads"])
        self.assertEqual(p["ads"], 50.0)
        self.assertIn("Sem vendas", p["aviso"])

    def test_filtro_de_periodo_com_custo_do_historico(self):
        repo.adicionar_compra("A", 10, 16.0, "2026-01-01")
        self.gravar(lambda c: (
            _pedido(c, "1", "2026-01-05T10:00:00.000-03:00"), _item(c, "1", "A", 2, 40.0),
            _pedido(c, "2", DIA_VENDA), _item(c, "2", "A", 3, 40.0),
        ))
        p = m.rentabilidade_produto("2026-01-10", "2026-02-01")[0]
        self.assertEqual(p["unidades"], 3)
        self.assertEqual(p["custo"], 3 * 16.0)

    def test_cancelado_fica_fora(self):
        repo.adicionar_compra("A", 10, 16.0, "2026-01-01")
        self.gravar(lambda c: (_pedido(c, "1", DIA_VENDA, status="cancelled"),
                               _item(c, "1", "A", 1, 49.90)))
        self.assertEqual(m.rentabilidade_venda(), [])
        self.assertEqual(m.rentabilidade_produto(), [])

    def test_saida_sem_comprador(self):
        repo.adicionar_compra("A", 10, 16.0, "2026-01-01")
        self.gravar(lambda c: (_pedido(c, "1", DIA_VENDA), _item(c, "1", "A", 1, 49.90)))
        for linha in m.rentabilidade_venda() + m.rentabilidade_produto():
            self.assertNotIn("comprador_id", linha)


class TestSimulador(unittest.TestCase):  # tarefa 5
    def test_sem_banco(self):
        with patch("src.metrics.get_connection", side_effect=AssertionError("não deve abrir banco")):
            m.simular_preco(49.90, 16.0, 1, taxa=5.74, frete=13.85)

    def test_venda_de_49_90(self):
        r = m.simular_preco(49.90, 16.0, 1, taxa=5.74, frete=13.85)
        self.assertEqual((r["lucro_antes_ads"], r["lucro_depois_ads"]), (14.31, 14.31))

    def test_depois_do_ads_por_pedido(self):
        r = m.simular_preco(49.90, 16.0, 1, taxa=5.74, frete=13.85, ads_por_pedido=3.0)
        self.assertEqual((r["lucro_antes_ads"], r["lucro_depois_ads"]), (14.31, 11.31))

    def test_kit_de_2_custa_duas_unidades_e_frete_uma_vez(self):
        # preço do kit = 2 × 49,90. A spec cita R$ 33,71 para o kit, mas esses dados não o geram;
        # ver os pontos da spec no relatório.
        r = m.simular_preco(99.80, 16.0, 2, taxa=5.74, frete=13.85)
        self.assertEqual((r["custo"], r["lucro_antes_ads"]), (32.0, 48.21))

    def test_entrada_invalida(self):
        with self.assertRaises(ValueError):
            m.simular_preco(49.90, 16.0, 0)
        with self.assertRaises(ValueError):
            m.simular_preco(-1, 16.0, 1)


if __name__ == "__main__":
    unittest.main()
