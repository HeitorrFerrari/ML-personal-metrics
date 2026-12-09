import unittest
from unittest.mock import patch

import requests

import src.db as db
import src.ingest as ing
from tests.base import BancoTemporario

PEDIDO = {
    "id": 1001,
    "date_created": "2026-10-01T10:00:00.000-03:00",
    "status": "paid",
    "total_amount": 200.0,
    "buyer": {"id": 77},
    "order_items": [{
        "item": {"id": "MLB1", "title": "Fone", "seller_sku": "S1", "category_id": "C"},
        "quantity": 2, "unit_price": 100.0, "sale_fee": 12.0,
    }],
}


def sync(pedidos):
    with patch.object(ing, "get_me", return_value={"id": 5}), \
         patch.object(ing, "get_orders", return_value=iter(pedidos)) as go:
        n = ing.sync_pedidos()
    return n, go.call_args.kwargs["desde"]


class TestPedidos(BancoTemporario):
    def test_primeira_sync_sem_filtro_de_data(self):
        n, desde = sync([PEDIDO])
        self.assertEqual((n, desde), (1, None))

    def test_idempotente_e_atualiza_status(self):
        sync([PEDIDO])
        sync([dict(PEDIDO, status="cancelled")])
        self.assertEqual(
            [self.conta(t) for t in ("pedidos", "itens_pedido", "produtos", "sync_state")],
            [1, 1, 1, 1],
        )
        conn = db.get_connection()
        self.assertEqual(conn.execute("SELECT status FROM pedidos").fetchone()[0], "cancelled")
        conn.close()

    def test_sale_fee_ausente_vira_zero_com_aviso(self):
        pedido = dict(PEDIDO, order_items=[dict(PEDIDO["order_items"][0], sale_fee=None)])
        with self.assertLogs("src.ingest", "WARNING") as cm:
            sync([pedido])
        conn = db.get_connection()
        try:
            taxa = conn.execute("SELECT taxa_ml FROM itens_pedido").fetchone()[0]
        finally:
            conn.close()
        self.assertEqual(taxa, 0)
        self.assertIn("taxa ML vazia", cm.output[0])

    def test_segunda_sync_recua_a_janela_de_reprocesso(self):
        sync([PEDIDO])
        _, desde = sync([PEDIDO])
        self.assertIsNotNone(desde)

    def test_falha_no_meio_nao_grava_nada(self):
        quebrado = dict(PEDIDO, id=2, order_items=[{"item": {"id": "X"}}])  # sem quantity
        with self.assertRaises(KeyError):
            sync([PEDIDO, quebrado])
        self.assertEqual((self.conta("pedidos"), self.conta("sync_state")), (0, 0))


class TestFrete(BancoTemporario):
    def frete(self):
        conn = db.get_connection()
        try:
            return conn.execute("SELECT frete_vendedor FROM pedidos").fetchone()[0]
        finally:
            conn.close()

    def sync_com_frete(self, pedido, **kw):
        with patch.object(ing, "get_frete_vendedor", **kw) as gf:
            sync([pedido])
        return gf

    def test_grava_frete_do_vendedor(self):
        gf = self.sync_com_frete(dict(PEDIDO, shipping={"id": 9}), return_value=24.45)
        self.assertEqual(self.frete(), 24.45)
        gf.assert_called_once_with(9, 5)

    def test_sem_envio_ou_cancelado_nao_consulta(self):
        gf = self.sync_com_frete(PEDIDO, return_value=1)
        gf2 = self.sync_com_frete(dict(PEDIDO, id=2, status="cancelled", shipping={"id": 9}), return_value=1)
        self.assertEqual((gf.call_count, gf2.call_count, self.frete()), (0, 0, 0))

    def test_falha_no_frete_nao_derruba_a_sync(self):
        self.sync_com_frete(dict(PEDIDO, shipping={"id": 9}), side_effect=RuntimeError("404"))
        self.assertEqual((self.conta("pedidos"), self.frete()), (1, 0))

    def pendente(self):
        conn = db.get_connection()
        try:
            return conn.execute("SELECT frete_pendente FROM pedidos").fetchone()[0]
        finally:
            conn.close()

    def test_erro_de_conexao_no_frete_nao_derruba_a_sync(self):
        # B1: requests.RequestException (timeout/conexão) não é RuntimeError
        with self.assertLogs("src.ingest", level="WARNING"):
            self.sync_com_frete(dict(PEDIDO, shipping={"id": 9}),
                                side_effect=requests.ConnectionError("sem rede"))
        conn = db.get_connection()
        sync_ok = conn.execute("SELECT COUNT(*) FROM sync_state").fetchone()[0]
        conn.close()
        self.assertEqual((self.conta("pedidos"), self.frete(), self.pendente(), sync_ok), (1, 0, 1, 1))

    def test_reexecucao_com_falha_no_frete_e_idempotente(self):
        for _ in range(2):
            self.sync_com_frete(dict(PEDIDO, shipping={"id": 9}),
                                side_effect=requests.Timeout("lento"))
        self.assertEqual(
            [self.conta(t) for t in ("pedidos", "itens_pedido", "produtos")], [1, 1, 1]
        )
        self.assertEqual((self.frete(), self.pendente()), (0, 1))

    def test_pedido_sem_mudanca_nao_consulta_frete_de_novo(self):  # B2
        pedido = dict(PEDIDO, shipping={"id": 9})
        with patch.object(ing, "get_frete_vendedor", return_value=24.45) as gf:
            sync([pedido])
            sync([pedido])
        self.assertEqual((gf.call_count, self.frete(), self.pendente()), (1, 24.45, 0))

    def test_frete_zero_gera_aviso(self):
        with self.assertLogs("src.ingest", "WARNING") as cm:
            self.sync_com_frete(dict(PEDIDO, shipping={"id": 9}), return_value=0)
        self.assertIn("frete do vendedor zero", cm.output[0])

    def test_mudanca_de_status_consulta_frete_de_novo(self):  # B2
        pedido = dict(PEDIDO, shipping={"id": 9})
        with patch.object(ing, "get_frete_vendedor", return_value=24.45) as gf:
            sync([pedido])
            sync([dict(pedido, status="partially_refunded")])
        self.assertEqual(gf.call_count, 2)

    def test_frete_falho_fica_pendente_e_e_retentado(self):  # B2
        pedido = dict(PEDIDO, shipping={"id": 9})
        with patch.object(ing, "get_frete_vendedor",
                          side_effect=[requests.ConnectionError("x"), 24.45]) as gf:
            sync([pedido])
            self.assertEqual((self.frete(), self.pendente()), (0, 1))
            sync([pedido])
        self.assertEqual((gf.call_count, self.frete(), self.pendente()), (2, 24.45, 0))

    def test_log_informa_fretes_pendentes(self):  # B2
        pedido = dict(PEDIDO, shipping={"id": 9})
        with patch.object(ing, "get_frete_vendedor", side_effect=RuntimeError("404")):
            with self.assertLogs("src.ingest", level="INFO") as cm:
                sync([pedido])
        self.assertTrue(any("sincronizados" in l and "fretes pendentes: 1" in l for l in cm.output))

    def test_banco_antigo_ganha_coluna_frete_pendente(self):  # B2
        conn = db.get_connection()
        conn.execute("ALTER TABLE pedidos DROP COLUMN frete_pendente")
        conn.commit()
        conn.close()
        db.init_db()
        conn = db.get_connection()
        colunas = {r["name"] for r in conn.execute("PRAGMA table_info(pedidos)")}
        conn.close()
        self.assertIn("frete_pendente", colunas)


ANUNCIO = {"id": "MLB1", "title": "Fone", "seller_custom_field": "S1",
           "category_id": "C", "price": 99.9}


def sync_anuncios(ids, itens):
    with patch.object(ing, "get_me", return_value={"id": 5}), \
         patch.object(ing, "get_user_items", return_value=iter(ids)), \
         patch.object(ing, "get_items", return_value=itens):
        return ing.sync_anuncios()


class TestAnuncios(BancoTemporario):
    def test_grava_produto_e_historico_de_preco(self):
        sync_anuncios(["MLB1"], [ANUNCIO])
        sync_anuncios(["MLB1"], [dict(ANUNCIO, price=89.9)])
        self.assertEqual((self.conta("produtos"), self.conta("precos_proprios")), (1, 2))

    def test_anuncio_que_sumiu_fica_inativo(self):
        sync_anuncios(["MLB1"], [ANUNCIO])
        sync_anuncios([], [])
        conn = db.get_connection()
        self.assertEqual(conn.execute("SELECT ativo FROM produtos").fetchone()[0], 0)
        conn.close()

    def test_sku_nao_e_apagado_por_anuncio_sem_sku(self):
        sync_anuncios(["MLB1"], [ANUNCIO])
        sync_anuncios(["MLB1"], [dict(ANUNCIO, seller_custom_field=None)])
        conn = db.get_connection()
        self.assertEqual(conn.execute("SELECT sku FROM produtos").fetchone()[0], "S1")
        conn.close()


if __name__ == "__main__":
    unittest.main()
