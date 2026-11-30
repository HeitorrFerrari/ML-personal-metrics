from src.db import get_connection

STATUS_VALIDOS = ("paid",)

TAXA_SQL = "ii.taxa_ml * ii.quantidade"

# margem de um item; vale só quando custo_unitario não é NULL (itens sem custo ficam de fora)
MARGEM_ITEM_SQL = "receita - taxa - frete - custo_unitario * quantidade"

CUSTO_SQL = """
    (SELECT c.custo_unitario FROM custos c
     WHERE c.produto_id = ii.produto_id AND c.vigente_desde <= p.data_pedido
     ORDER BY c.vigente_desde DESC LIMIT 1)
"""


# frete é do pedido; rateia entre os itens proporcionalmente à receita de cada um
FRETE_SQL = """
    p.frete_vendedor * (ii.quantidade * ii.preco_unitario) /
    (SELECT SUM(i2.quantidade * i2.preco_unitario) FROM itens_pedido i2
     WHERE i2.pedido_id = p.id)
"""


def _linhas_cte() -> str:
    """CTE com uma linha por item vendido, já com receita, taxa e custo calculados."""
    marcadores = ",".join("?" * len(STATUS_VALIDOS))
    return f"""
        WITH linhas AS (
            SELECT
                p.id                                 AS pedido_id,
                p.data_pedido                        AS data_pedido,
                ii.produto_id                        AS produto_id,
                pr.titulo                            AS titulo,
                ii.quantidade                        AS quantidade,
                ii.quantidade * ii.preco_unitario    AS receita,
                {TAXA_SQL}                           AS taxa,
                {FRETE_SQL}                          AS frete,
                {CUSTO_SQL}                          AS custo_unitario
            FROM itens_pedido ii
            JOIN pedidos  p  ON p.id  = ii.pedido_id
            JOIN produtos pr ON pr.id = ii.produto_id
            WHERE p.status IN ({marcadores})
              AND p.data_pedido >= ? AND p.data_pedido < ?
        )
    """


def _consultar(sql: str, params: tuple) -> list[dict]:
    conn = get_connection()
    try:
        return [dict(row) for row in conn.execute(sql, params).fetchall()]
    finally:
        conn.close()


def _params(desde: str, ate: str) -> tuple:
    return (*STATUS_VALIDOS, desde, ate)


def resumo(desde: str = "0000", ate: str = "9999") -> dict:
    """KPIs do período [desde, ate). Datas em 'YYYY-MM-DD'.

    Margem considera só itens com custo cadastrado; os demais vão em itens_sem_custo.
    receita_sem_custo e cobertura_custo_pct mostram o tamanho da base que a margem cobre.
    """
    sql = _linhas_cte() + f"""
        SELECT
            COALESCE(SUM(receita), 0)                       AS receita,
            COUNT(DISTINCT pedido_id)                       AS pedidos,
            COALESCE(SUM(quantidade), 0)                    AS unidades,
            COALESCE(SUM(taxa), 0)                          AS taxas,
            COALESCE(SUM(frete), 0)                         AS frete,
            COALESCE(SUM(CASE WHEN custo_unitario IS NOT NULL
                         THEN receita END), 0)              AS receita_com_custo,
            COALESCE(SUM(CASE WHEN custo_unitario IS NULL
                         THEN receita END), 0)              AS receita_sem_custo,
            COALESCE(SUM(CASE WHEN custo_unitario IS NOT NULL
                         THEN {MARGEM_ITEM_SQL} END), 0)    AS margem,
            COALESCE(SUM(custo_unitario IS NULL), 0)        AS itens_sem_custo
        FROM linhas
    """
    r = _consultar(sql, _params(desde, ate))[0]
    r["ticket_medio"] = r["receita"] / r["pedidos"] if r["pedidos"] else 0.0
    r["margem_pct"] = (
        r["margem"] / r["receita_com_custo"] * 100 if r["receita_com_custo"] else None
    )
    r["cobertura_custo_pct"] = (
        r["receita_com_custo"] / r["receita"] * 100 if r["receita"] else None
    )
    return r


def receita_diaria(desde: str = "0000", ate: str = "9999") -> list[dict]:
    sql = _linhas_cte() + """
        SELECT substr(data_pedido, 1, 10) AS dia,
               SUM(receita)               AS receita,
               COUNT(DISTINCT pedido_id)  AS pedidos
        FROM linhas
        GROUP BY dia
        ORDER BY dia
    """
    return _consultar(sql, _params(desde, ate))


def top_produtos(desde: str = "0000", ate: str = "9999", limite: int = 10) -> list[dict]:
    sql = _linhas_cte() + f"""
        SELECT produto_id, titulo,
               SUM(quantidade) AS unidades,
               SUM(receita)    AS receita,
               SUM(CASE WHEN custo_unitario IS NOT NULL
                   THEN {MARGEM_ITEM_SQL} END) AS margem
        FROM linhas
        GROUP BY produto_id, titulo
        ORDER BY receita DESC
        LIMIT ?
    """
    return _consultar(sql, (*_params(desde, ate), limite))


def produtos_prejuizo(desde: str = "0000", ate: str = "9999") -> list[dict]:
    """Produtos com margem < 0 no período, do pior para o melhor.

    Só entram itens com custo cadastrado. Produto sem custo não aparece; lista vazia
    quando não há custo nenhum no período.
    """
    sql = _linhas_cte() + f"""
        SELECT produto_id, titulo,
               SUM(quantidade)          AS unidades,
               SUM(receita)             AS receita,
               SUM({MARGEM_ITEM_SQL})   AS margem
        FROM linhas
        WHERE custo_unitario IS NOT NULL
        GROUP BY produto_id, titulo
        HAVING SUM({MARGEM_ITEM_SQL}) < 0
        ORDER BY margem ASC
    """
    return _consultar(sql, _params(desde, ate))


def lucro_por_venda(desde: str = "0000", ate: str = "9999") -> list[dict]:
    """Uma linha por venda: receita, taxas, frete, custo e lucro.

    Se algum item da venda não tem custo, custo e lucro saem None (nunca 0).
    Não traz comprador_id.
    """
    sql = _linhas_cte() + f"""
        SELECT pedido_id,
               MIN(data_pedido)                                  AS data_pedido,
               SUM(receita)                                      AS receita,
               SUM(taxa)                                         AS taxas,
               SUM(frete)                                        AS frete,
               SUM(CASE WHEN custo_unitario IS NOT NULL
                   THEN custo_unitario * quantidade END)         AS custo_parcial,
               SUM(CASE WHEN custo_unitario IS NOT NULL
                   THEN {MARGEM_ITEM_SQL} END)                   AS lucro_parcial,
               SUM(custo_unitario IS NULL)                       AS itens_sem_custo
        FROM linhas
        GROUP BY pedido_id
        ORDER BY data_pedido DESC, pedido_id
    """
    vendas = _consultar(sql, _params(desde, ate))
    for v in vendas:
        completo = v["itens_sem_custo"] == 0
        v["custo"] = v.pop("custo_parcial") if completo else None
        v["lucro"] = v.pop("lucro_parcial") if completo else None
    return vendas


def lucro_periodo(desde: str = "0000", ate: str = "9999") -> dict:
    """Faturamento → lucro bruto → lucro líquido do período [desde, ate).

    lucro_bruto = margem dos itens com custo. lucro_liquido = lucro_bruto − despesas
    do período (anúncio e outras, por data). Com custo faltando, o valor sai com
    `aviso` e cobertura_custo_pct; não é escondido.
    """
    r = resumo(desde, ate)
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT tipo, COALESCE(SUM(valor), 0) AS total FROM despesas
            WHERE data >= ? AND data < ?
            GROUP BY tipo
            """,
            (desde, ate),
        ).fetchall()
    finally:
        conn.close()

    por_tipo = {"anuncio": 0.0, "outra": 0.0}
    for row in rows:
        por_tipo[row["tipo"]] = row["total"]
    despesas_total = por_tipo["anuncio"] + por_tipo["outra"]

    aviso = None
    if r["itens_sem_custo"] > 0:
        cobertura = r["cobertura_custo_pct"]
        trecho = f"{cobertura:.1f}% da receita" if cobertura is not None else "parte da receita"
        aviso = (
            f"Lucro parcial: {trecho} tem custo cadastrado; "
            f"{r['itens_sem_custo']} item(ns) sem custo ficam fora do lucro bruto."
        )

    return {
        "faturamento": r["receita"],
        "lucro_bruto": r["margem"],
        "despesas_anuncio": por_tipo["anuncio"],
        "despesas_outras": por_tipo["outra"],
        "despesas_total": despesas_total,
        "lucro_liquido": r["margem"] - despesas_total,
        "cobertura_custo_pct": r["cobertura_custo_pct"],
        "itens_sem_custo": r["itens_sem_custo"],
        "aviso": aviso,
    }


def posicao_preco() -> list[dict]:
    """Seu preço mais recente contra o menor e a média dos concorrentes na última coleta."""
    sql = """
        SELECT * FROM (
            SELECT
                pr.id     AS produto_id,
                pr.titulo AS titulo,
                (SELECT preco FROM precos_proprios
                 WHERE produto_id = pr.id ORDER BY coletado_em DESC LIMIT 1) AS meu_preco,
                (SELECT MIN(preco) FROM precos_concorrentes c
                 WHERE c.produto_id = pr.id AND c.coletado_em =
                    (SELECT MAX(coletado_em) FROM precos_concorrentes
                     WHERE produto_id = pr.id)) AS menor_concorrente,
                (SELECT AVG(preco) FROM precos_concorrentes c
                 WHERE c.produto_id = pr.id AND c.coletado_em =
                    (SELECT MAX(coletado_em) FROM precos_concorrentes
                     WHERE produto_id = pr.id)) AS media_concorrentes
            FROM produtos pr
        )
        WHERE meu_preco IS NOT NULL
        ORDER BY titulo
    """
    return _consultar(sql, ())


if __name__ == "__main__":
    print(resumo())
