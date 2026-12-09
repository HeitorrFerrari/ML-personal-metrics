"""Dados que são seus, não do ML: custos dos produtos e despesas do período."""
import logging
from datetime import date

from src.db import get_connection
from src.metrics import historico_vendas, simular_estoque

log = logging.getLogger(__name__)

TIPOS_DESPESA = ("anuncio", "outra")
UNIDADES_VALIDAS = (1, 2, 3)  # 1 = unitário; 2 ou 3 = kit


def adicionar_compra(
    produto_id: str, quantidade: int, custo_unitario: float, data: str | None = None
) -> bool:
    """Registra um lote de compra ('YYYY-MM-DD', padrão: hoje). Só INSERT.

    Idempotente: o mesmo lote (produto, data, quantidade e custo) não cria linha nova e
    devolve False. Para corrigir, registre um lote novo com os valores certos.
    """
    if not isinstance(quantidade, int) or isinstance(quantidade, bool) or quantidade <= 0:
        raise ValueError("quantidade do lote deve ser um inteiro maior que zero")
    if custo_unitario < 0:
        raise ValueError("custo_unitario não pode ser negativo")
    data = data or date.today().isoformat()
    date.fromisoformat(data)

    conn = get_connection()
    try:
        with conn:
            existe = conn.execute("SELECT 1 FROM produtos WHERE id = ?", (produto_id,)).fetchone()
            if not existe:
                raise ValueError(f"Produto {produto_id} não existe")
            cur = conn.execute(
                """
                INSERT INTO compras (produto_id, data, quantidade, custo_unitario)
                VALUES (?, ?, ?, ?)
                ON CONFLICT (produto_id, data, quantidade, custo_unitario) DO NOTHING
                """,
                (produto_id, data, quantidade, custo_unitario),
            )
        if cur.rowcount == 0:
            log.info("lote de %s em %s já existe; nada gravado", produto_id, data)
            return False
        log.info("lote de %s: %d unid. a %.2f em %s gravado", produto_id, quantidade, custo_unitario, data)
        return True
    finally:
        conn.close()


def listar_compras(produto_id: str) -> list[dict]:
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT id, data, quantidade, custo_unitario FROM compras
            WHERE produto_id = ? ORDER BY data, id
            """,
            (produto_id,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def estoque_produto(produto_id: str) -> dict:
    """Quanto entrou, quanto saiu, quanto sobra e o custo médio atual do produto.

    quantidade = unidades compradas − unidades vendidas (kit conta as unidades reais).
    custo_medio = média ponderada dos lotes (ver metrics.simular_estoque).
    valor_parado = quantidade × custo médio: dinheiro preso no estoque.
    """
    conn = get_connection()
    try:
        compras = [dict(r) for r in conn.execute(
            "SELECT id, produto_id, data, quantidade, custo_unitario FROM compras WHERE produto_id = ?",
            (produto_id,),
        ).fetchall()]
    finally:
        conn.close()

    vendas = [v for v in historico_vendas() if v["produto_id"] == produto_id]
    _, medias = simular_estoque(compras, vendas)

    comprado = sum(c["quantidade"] for c in compras)
    vendidas = sum(v["quantidade"] for v in vendas)
    quantidade = comprado - vendidas
    custo_medio = medias.get(produto_id)
    valor_parado = (
        quantidade * custo_medio if quantidade > 0 and custo_medio is not None else None
    )

    aviso = None
    if comprado == 0:
        aviso = "Sem lote de compra cadastrado."
    elif quantidade < 0:
        aviso = f"Vendas passam dos lotes cadastrados em {-quantidade} unidade(s)."
    return {
        "produto_id": produto_id,
        "comprado": comprado,
        "vendidas": vendidas,
        "quantidade": quantidade,
        "custo_medio": custo_medio,
        "valor_parado": valor_parado,
        "aviso": aviso,
    }


def mapear_anuncio(item_id: str, produto_id: str, unidades_por_venda: int = 1) -> None:
    """Liga um anúncio (MLB) a um produto do estoque. Upsert: trocar o vínculo sobrescreve.

    Kit de 2 ou 3 = unidades_por_venda 2 ou 3. O vínculo é lido na hora de calcular,
    então vale também para as vendas já feitas.
    """
    if not item_id or not item_id.strip():
        raise ValueError("item_id é obrigatório")
    if unidades_por_venda not in UNIDADES_VALIDAS:
        raise ValueError(f"unidades_por_venda deve ser um de {UNIDADES_VALIDAS}")

    conn = get_connection()
    try:
        with conn:
            existe = conn.execute("SELECT 1 FROM produtos WHERE id = ?", (produto_id,)).fetchone()
            if not existe:
                raise ValueError(f"Produto {produto_id} não existe")
            conn.execute(
                """
                INSERT INTO anuncios_produto (item_id, produto_id, unidades_por_venda)
                VALUES (?, ?, ?)
                ON CONFLICT(item_id) DO UPDATE SET
                    produto_id         = excluded.produto_id,
                    unidades_por_venda = excluded.unidades_por_venda
                """,
                (item_id.strip(), produto_id, unidades_por_venda),
            )
        log.info("anúncio %s ligado a %s (%d unid. por venda)", item_id, produto_id, unidades_por_venda)
    finally:
        conn.close()


def adicionar_custo(produto_id: str, custo_unitario: float, vigente_desde: str | None = None) -> bool:
    """Registra um custo a partir de `vigente_desde` ('YYYY-MM-DD', padrão: hoje).

    Não sobrescreve o histórico: um custo novo vale da data dele em diante, e as
    vendas anteriores continuam usando o custo da época.

    Idempotente: repetir o mesmo produto, custo e vigência não cria linha nova
    (devolve False). Mesma vigência com custo diferente é erro, para você corrigir
    de forma explícita; não sobrescrevemos em silêncio.
    """
    if custo_unitario < 0:
        raise ValueError("custo_unitario não pode ser negativo")

    vigente_desde = vigente_desde or date.today().isoformat()
    date.fromisoformat(vigente_desde)

    conn = get_connection()
    try:
        with conn:
            existe = conn.execute(
                "SELECT 1 FROM produtos WHERE id = ?", (produto_id,)
            ).fetchone()
            if not existe:
                raise ValueError(f"Produto {produto_id} não existe")

            mesma_vigencia = conn.execute(
                "SELECT custo_unitario FROM custos WHERE produto_id = ? AND vigente_desde = ?",
                (produto_id, vigente_desde),
            ).fetchone()
            if mesma_vigencia:
                if mesma_vigencia["custo_unitario"] == custo_unitario:
                    log.info("custo de %s em %s já existe; nada gravado", produto_id, vigente_desde)
                    return False
                raise ValueError(
                    f"Produto {produto_id} já tem custo em {vigente_desde} "
                    f"({mesma_vigencia['custo_unitario']}); use outra data de vigência"
                )

            conn.execute(
                "INSERT INTO custos (produto_id, custo_unitario, vigente_desde) VALUES (?, ?, ?)",
                (produto_id, custo_unitario, vigente_desde),
            )
        log.info("custo de %s gravado (vigente desde %s)", produto_id, vigente_desde)
        return True
    finally:
        conn.close()


def adicionar_despesa(tipo: str, valor: float, data: str, descricao: str) -> int:
    """Lança uma despesa do período (`anuncio` ou `outra`). Só INSERT: correção = nova linha.

    `data` é 'YYYY-MM-DD'. Devolve o id da despesa criada.
    """
    if tipo not in TIPOS_DESPESA:
        raise ValueError(f"tipo deve ser um de {TIPOS_DESPESA}")
    if not valor > 0:
        raise ValueError("valor da despesa deve ser maior que zero")
    if not descricao.strip():
        raise ValueError("descricao é obrigatória")
    date.fromisoformat(data)

    conn = get_connection()
    try:
        with conn:
            cur = conn.execute(
                "INSERT INTO despesas (tipo, descricao, valor, data) VALUES (?, ?, ?, ?)",
                (tipo, descricao.strip(), valor, data),
            )
        log.info("despesa %s de %.2f em %s gravada", tipo, valor, data)
        return cur.lastrowid
    finally:
        conn.close()


def listar_despesas(desde: str = "0000", ate: str = "9999") -> list[dict]:
    """Despesas com data em [desde, ate), em ordem de data."""
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT id, tipo, descricao, valor, data FROM despesas
            WHERE data >= ? AND data < ?
            ORDER BY data, id
            """,
            (desde, ate),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def listar_produtos_sem_custo() -> list[dict]:
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT p.id, p.titulo, p.sku
            FROM produtos p
            WHERE NOT EXISTS (SELECT 1 FROM custos c WHERE c.produto_id = p.id)
            ORDER BY p.titulo
            """
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def listar_custos(produto_id: str) -> list[dict]:
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT custo_unitario, vigente_desde FROM custos
            WHERE produto_id = ? ORDER BY vigente_desde DESC
            """,
            (produto_id,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


if __name__ == "__main__":
    import sys

    from src.log import configurar_logging

    configurar_logging()
    if len(sys.argv) >= 6 and sys.argv[1] == "despesa":
        # python -m src.repo despesa <anuncio|outra> <valor> <AAAA-MM-DD> <descrição...>
        id_criado = adicionar_despesa(sys.argv[2], float(sys.argv[3]), sys.argv[4], " ".join(sys.argv[5:]))
        print(f"Despesa {id_criado} registrada")
    elif len(sys.argv) >= 3:
        gravou = adicionar_custo(sys.argv[1], float(sys.argv[2]), *sys.argv[3:4])
        print(f"Custo de {sys.argv[1]} " + ("registrado" if gravou else "já existia; nada gravado"))
    else:
        sem_custo = listar_produtos_sem_custo()
        print(f"{len(sem_custo)} produtos sem custo")
        for p in sem_custo:
            print(f"  {p['id']}  {p['titulo']}")
        print("\nUso: python -m src.repo <produto_id> <custo> [AAAA-MM-DD]")
        print("     python -m src.repo despesa <anuncio|outra> <valor> <AAAA-MM-DD> <descrição>")
