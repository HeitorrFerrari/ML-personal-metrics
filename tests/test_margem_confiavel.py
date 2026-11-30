"""Lacunas da revisão de feat/backlog-margem-confiavel.

Alguns testes aqui devem FALHAR até o backend corrigir os itens da revisão:
- test_produto_com_custo_parcial_sinaliza_receita_sem_custo
- test_item_com_preco_zero_nao_some_da_margem
- test_frete_pendente_de_pedido_fora_da_janela_e_retentado
"""

import unittest
from unittest.mock import MagicMock, patch

import src.db as db
import src.ingest as ing
import src.metrics as m
import src.ml_client as c
from tests.base import BancoTemporario


def resp(code, body=None, headers=None):
    r = MagicMock()
    r.status_code = code
    r.json.return_value = body if body is not None else {}
    r.headers = headers or {}
    r.text = "corpo"
    return r


class TestMetricasLacunas(BancoTemporario):
    def setUp(self):
        super().setUp()
        conn = db.get_connection()
        conn.executescript("""
        INSERT INTO produtos (id,titulo) VALUES ('A','Fone'),('C','Carregador'),('D','Capa');
        INSERT INTO custos (produto_id,custo_unitario,vigente_desde) VALUES
            ('A',50,'2026-01-01'),
            ('C',200,'2026-10-09');
        """)
        conn.commit()
        conn.close()

    def _pedido(self, pid, data, status, itens, frete=0):
        """itens: lista de (produto_id, quantidade, preco_unitario, taxa_ml)."""
        conn = db.get_connection()
        conn.execute(
            "INSERT INTO pedidos (id,data_pedido,status,comprador_id,frete_vendedor) "
            "VALUES (?,?,?,?,?)",
            (pid, data, status, "x", frete),
        )
        for produto, qtd, preco, taxa in itens:
            conn.execute(
                "INSERT INTO itens_pedido (pedido_id,produto_id,quantidade,preco_unitario,taxa_ml) "
                "VALUES (?,?,?,?,?)",
                (pid, produto, qtd, preco, taxa),
            )
        conn.commit()
        conn.close()

    def test_pedido_nao_pago_fica_fora(self):
        self._pedido("4", "2026-10-07T10:00:00.000-03:00", "payment_required",
                     [("A", 1, 100, 10)])
        r = m.resumo("2026-10-01", "2026-11-01")
        self.assertEqual((r["receita"], r["pedidos"]), (0, 0))

    def test_produto_com_custo_parcial_sinaliza_receita_sem_custo(self):
        # C tem custo só a partir de 2026-10-09: o pedido de 10-07 fica sem custo.
        self._pedido("4", "2026-10-07T10:00:00.000-03:00", "paid", [("C", 1, 100, 10)])
        self._pedido("5", "2026-10-09T10:00:00.000-03:00", "paid", [("C", 1, 100, 10)])
        lista = m.produtos_prejuizo("2026-10-01", "2026-11-01")
        entrada = next(p for p in lista if p["produto_id"] == "C")
        self.assertEqual(entrada["margem"], -110)  # margem só da parte com custo
        sinalizados = [v for k, v in entrada.items() if "sem_custo" in k]
        self.assertTrue(
            any(v in (1, 100) for v in sinalizados),
            f"produto com custo parcial não sinaliza o que ficou sem custo: {entrada}",
        )

    def test_item_com_preco_zero_nao_some_da_margem(self):
        # Pedido com receita 0: o frete precisa ser rateado e a margem não pode sumir.
        self._pedido("6", "2026-11-02T10:00:00.000-03:00", "paid",
                     [("A", 1, 0, 0)], frete=10)
        r = m.resumo("2026-11-01", "2026-12-01")
        self.assertEqual(r["frete"], 10)
        self.assertEqual(r["margem"], -60)  # 0 - 0 - 10 (frete) - 50 (custo)


class TestFreteRetentativaLacunas(BancoTemporario):
    PEDIDO = {
        "id": 1001,
        "date_created": "2026-11-18T10:00:00.000-03:00",
        "status": "paid",
        "total_amount": 200.0,
        "buyer": {"id": 77},
        "shipping": {"id": 555},
        "order_items": [{
            "item": {"id": "MLB1", "title": "Fone", "seller_sku": "S1", "category_id": "C"},
            "quantity": 2, "unit_price": 100.0, "sale_fee": 12.0,
        }],
    }

    def _sync(self, pedidos, frete_mock):
        with patch.object(ing, "get_me", return_value={"id": 5}), \
             patch.object(ing, "get_orders", return_value=iter(pedidos)), \
             patch.object(ing, "get_frete_vendedor", frete_mock):
            ing.sync_pedidos()

    def _frete_no_banco(self):
        conn = db.get_connection()
        try:
            return conn.execute(
                "SELECT frete_vendedor, frete_pendente FROM pedidos WHERE id = '1001'"
            ).fetchone()
        finally:
            conn.close()

    def test_frete_pendente_de_pedido_fora_da_janela_e_retentado(self):
        # Sync 1: frete falha e o pedido fica pendente.
        self._sync([self.PEDIDO], MagicMock(side_effect=RuntimeError("indisponível")))
        self.assertEqual(tuple(self._frete_no_banco()), (0, 1))

        # Sync 2: o ML não devolve mais o pedido (fora da janela de 7 dias do get_orders).
        frete = MagicMock(return_value=12.0)
        self._sync([], frete)

        frete.assert_called_once_with(555, 5)
        self.assertEqual(tuple(self._frete_no_banco()), (12.0, 0))


class TestClienteMLLacunas(unittest.TestCase):
    def setUp(self):
        for alvo in (
            patch.object(c, "get_access_token", return_value="t"),
            patch.object(c.time, "sleep"),
        ):
            alvo.start()
            self.addCleanup(alvo.stop)

    def _sessao(self, *respostas):
        p = patch.object(c._session, "get", side_effect=list(respostas))
        m = p.start()
        self.addCleanup(p.stop)
        return m

    def test_400_nao_repete(self):
        m = self._sessao(resp(400))
        with self.assertRaises(RuntimeError):
            c.get("/x")
        self.assertEqual(m.call_count, 1)

    def test_paginacao_para_exatamente_no_total(self):
        paginas = [
            {"results": [1, 2], "paging": {"total": 4}},
            {"results": [3, 4], "paging": {"total": 4}},
        ]
        with patch.object(c, "get", side_effect=paginas) as g:
            self.assertEqual(list(c.get_paginated("/y", limit=2)), [1, 2, 3, 4])
        self.assertEqual(g.call_count, 2)


if __name__ == "__main__":
    unittest.main()
