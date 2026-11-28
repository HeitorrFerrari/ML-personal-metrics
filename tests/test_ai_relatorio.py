import os
import unittest
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, patch

import src.db as db
from src.ai import cliente as modulo_cliente
from src.ai import relatorio
from tests.base import BancoTemporario


def _resposta(stop: str, texto: str = "") -> NS:
    blocos = [NS(type="text", text=texto)] if texto else []
    return NS(stop_reason=stop, content=blocos,
              usage=NS(input_tokens=10, output_tokens=5))


class TestRelatorioSemIA(BancoTemporario):
    """Texto montado em Python. Banco temporário, sem rede."""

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
        """)
        conn.commit()
        conn.close()

    def test_numeros_do_relatorio_vem_do_metrics(self):
        texto = relatorio.gerar()
        self.assertIn("Relatório de vendas, todo o histórico.", texto)
        self.assertIn("Receita: R$ 330,00 em 2 pedidos e 4 unidades.", texto)
        self.assertIn("Ticket médio: R$ 165,00.", texto)
        self.assertIn("Margem: R$ 100,00 (33,3% sobre a receita com custo).", texto)
        self.assertIn("Cobertura de custo: 90,9% da receita.", texto)
        self.assertIn("Melhor dia: 2026-10-05, com R$ 230,00.", texto)
        self.assertIn("Última venda paga no banco: 2026-10-05.", texto)

    def test_aviso_de_margem_parcial_quando_falta_custo(self):
        texto = relatorio.gerar()
        self.assertIn("Atenção: margem parcial.", texto)
        self.assertIn("Itens vendidos sem custo cadastrado: 1.", texto)  # Cabo

    def test_margem_nd_quando_nenhum_item_tem_custo(self):
        conn = db.get_connection()
        conn.execute("DELETE FROM custos")
        conn.commit()
        conn.close()
        texto = relatorio.gerar()
        self.assertIn("Margem: n/d, nenhum item do período tem custo cadastrado.", texto)
        self.assertNotIn("R$ 0,00 (", texto)

    def test_sem_aviso_quando_todo_item_tem_custo(self):
        conn = db.get_connection()
        conn.execute("INSERT INTO custos (produto_id,custo_unitario,vigente_desde) "
                     "VALUES ('B',10,'2026-01-01')")
        conn.commit()
        conn.close()
        self.assertNotIn("margem parcial", relatorio.gerar())

    def test_lista_produto_com_prejuizo(self):
        conn = db.get_connection()
        conn.execute("INSERT INTO custos (produto_id,custo_unitario,vigente_desde) "
                     "VALUES ('B',40,'2026-01-01')")
        conn.commit()
        conn.close()
        texto = relatorio.gerar()
        # Cabo: 30 - 3 taxa - 40 custo = -13
        self.assertIn("Produtos com prejuízo (só itens com custo):", texto)
        self.assertIn("- Cabo: margem R$ -13,00", texto)

    def test_periodo_sem_venda(self):
        texto = relatorio.gerar("2026-01-01", "2026-01-02")
        self.assertIn("Nenhuma venda paga no período.", texto)
        self.assertNotIn("Receita:", texto)

    def test_data_invertida_e_recusada(self):
        with self.assertRaises(ValueError):
            relatorio.gerar("2026-10-05", "2026-10-05")

    def test_sem_ia_nao_cria_cliente(self):
        with patch("src.ai.relatorio.cliente") as cli:
            relatorio.gerar()
        cli.assert_not_called()


class TestRedacaoComIA(BancoTemporario):
    """Chamada de redação com cliente mockado. Nenhuma chamada real."""

    def setUp(self):
        super().setUp()
        conn = db.get_connection()
        conn.executescript("""
        INSERT INTO produtos (id,titulo) VALUES ('A','Fone');
        INSERT INTO pedidos (id,data_pedido,status,comprador_id) VALUES
            ('1','2026-10-05T10:00:00.000-03:00','paid','SEGREDO-COMPRADOR');
        INSERT INTO itens_pedido (pedido_id,produto_id,quantidade,preco_unitario,taxa_ml) VALUES
            ('1','A',1,100,10);
        """)
        conn.commit()
        conn.close()

    def test_envia_so_o_texto_calculado_e_devolve_a_redacao(self):
        falso = MagicMock()
        falso.messages.create.return_value = _resposta("end_turn", "Redação pronta.")
        with patch("src.ai.relatorio.cliente", return_value=falso), \
                patch.dict(os.environ, {"ML_AI_MODEL": ""}):
            saida = relatorio.gerar(com_ia=True)

        self.assertEqual(saida, "Redação pronta.")
        kwargs = falso.messages.create.call_args.kwargs
        self.assertEqual(kwargs["model"], "claude-opus-5-5")
        enviado = kwargs["messages"][0]["content"]
        self.assertIn("Receita: R$ 100,00", enviado)
        self.assertNotIn("SEGREDO-COMPRADOR", enviado)
        self.assertNotIn("comprador", enviado)

    def test_recusa_levanta_erro(self):
        falso = MagicMock()
        falso.messages.create.return_value = _resposta("refusal")
        with patch("src.ai.relatorio.cliente", return_value=falso):
            with self.assertRaises(RuntimeError):
                relatorio.gerar(com_ia=True)

    def test_max_tokens_levanta_erro(self):
        falso = MagicMock()
        falso.messages.create.return_value = _resposta("max_tokens", "cortado")
        with patch("src.ai.relatorio.cliente", return_value=falso):
            with self.assertRaises(RuntimeError):
                relatorio.gerar(com_ia=True)


class TestCliente(unittest.TestCase):
    def test_modelo_padrao_e_troca_por_env(self):
        with patch.dict(os.environ, {"ML_AI_MODEL": ""}):
            self.assertEqual(modulo_cliente.modelo(), "claude-opus-5-5")
        with patch.dict(os.environ, {"ML_AI_MODEL": "claude-haiku-5-5"}):
            self.assertEqual(modulo_cliente.modelo(), "claude-haiku-5-5")


if __name__ == "__main__":
    unittest.main()
