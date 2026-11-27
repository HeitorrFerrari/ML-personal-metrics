"""Mostra o schema do banco, contagem de linhas e período coberto. Só leitura, sem dados de cliente.

Uso (na raiz do repositório):
    python -I .agents/skills/ai-engineer/scripts/schema_snapshot.py [caminho/do/app.db]
"""
import sqlite3
import sys
from pathlib import Path

PADRAO = Path.cwd() / "data" / "app.db"


def main() -> int:
    caminho = Path(sys.argv[1]) if len(sys.argv) > 1 else PADRAO
    if not caminho.exists():
        print(f"Banco não encontrado em {caminho}. Rode `python -m src.db` para criar.")
        return 1

    conn = sqlite3.connect(f"file:{caminho}?mode=ro", uri=True)
    try:
        tabelas = [r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )]
        for t in tabelas:
            total = conn.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
            colunas = [f"{c[1]} {c[2]}" for c in conn.execute(f'PRAGMA table_info("{t}")')]
            print(f"{t} ({total} linhas)")
            print("   " + ", ".join(colunas))

        if "pedidos" in tabelas:
            ini, fim, dias = conn.execute(
                "SELECT MIN(data_pedido), MAX(data_pedido), COUNT(DISTINCT substr(data_pedido,1,10)) "
                "FROM pedidos WHERE status = 'paid'"
            ).fetchone()
            print(f"\npedidos pagos: {ini} até {fim} ({dias} dias com venda)")
            for status, n in conn.execute("SELECT status, COUNT(*) FROM pedidos GROUP BY status"):
                print(f"   status {status}: {n}")

        if "produtos" in tabelas and "custos" in tabelas:
            sem_custo = conn.execute(
                "SELECT COUNT(*) FROM produtos p WHERE NOT EXISTS "
                "(SELECT 1 FROM custos c WHERE c.produto_id = p.id)"
            ).fetchone()[0]
            print(f"\nprodutos sem custo cadastrado: {sem_custo}")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
