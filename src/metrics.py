import math
import sqlite3

from src.db import get_connection

STATUS_VALIDOS = ("paid",)

TAXA_SQL = "ii.taxa_ml * ii.quantidade"

# margem de um item; vale só quando custo_unitario não é NULL (itens sem custo ficam de fora)
MARGEM_ITEM_SQL = "receita - taxa - frete - custo_unitario * quantidade"

# anúncio vendido -> produto do estoque. Sem mapeamento, o próprio anúncio é o produto.
PRODUTO_SQL = "COALESCE(am.produto_id, ii.produto_id)"
UNIDADES_SQL = "COALESCE(am.unidades_por_venda, 1)"  # kit de 2 ou 3 = 2 ou 3 unidades por venda

CUSTO_SQL = f"""
    (SELECT c.custo_unitario FROM custos c
     WHERE c.produto_id = {PRODUTO_SQL} AND c.vigente_desde <= p.data_pedido
     ORDER BY c.vigente_desde DESC LIMIT 1)
"""


# frete é do pedido; rateia entre os itens proporcionalmente à receita de cada um
FRETE_SQL = """
    p.frete_vendedor * (ii.quantidade * ii.preco_unitario) /
    (SELECT SUM(i2.quantidade * i2.preco_unitario) FROM itens_pedido i2
     WHERE i2.pedido_id = p.id)
"""


def _linhas_cte() -> str:
    """CTE com uma linha por item vendido, já com receita, taxa e custo calculados.

    `item_id` é o anúncio vendido; `produto_id` e `quantidade` já vêm do mapeamento
    anuncios_produto (quantidade = unidades reais do estoque, kit incluso).
    """
    marcadores = ",".join("?" * len(STATUS_VALIDOS))
    return f"""
        WITH linhas AS (
            SELECT
                p.id                                 AS pedido_id,
                p.data_pedido                        AS data_pedido,
                ii.produto_id                        AS item_id,
                {PRODUTO_SQL}                        AS produto_id,
                pr.titulo                            AS titulo,
                ii.quantidade * {UNIDADES_SQL}       AS quantidade,
                ii.quantidade * ii.preco_unitario    AS receita,
                {TAXA_SQL}                           AS taxa,
                {FRETE_SQL}                          AS frete,
                {CUSTO_SQL}                          AS custo_unitario
            FROM itens_pedido ii
            JOIN pedidos  p  ON p.id  = ii.pedido_id
            LEFT JOIN anuncios_produto am ON am.item_id = ii.produto_id
            JOIN produtos pr ON pr.id = {PRODUTO_SQL}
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


# ---- rentabilidade por produto (spec 002) ---------------------------------------------
# Custo aqui = custo médio ponderado dos lotes (tabela compras), não a tabela custos.
# Cada bloco lê as duas por motivos diferentes; esta seção só usa compras.


def _historico_vendas(conn: sqlite3.Connection) -> list[dict]:
    """Todas as vendas pagas, sem filtro de período: o custo médio depende do passado."""
    sql = _linhas_cte() + "SELECT pedido_id, item_id, produto_id, quantidade, data_pedido FROM linhas"
    return [dict(r) for r in conn.execute(sql, (*STATUS_VALIDOS, "0000", "9999")).fetchall()]


def historico_vendas() -> list[dict]:
    conn = get_connection()
    try:
        return _historico_vendas(conn)
    finally:
        conn.close()


def simular_estoque(compras: list[dict], vendas: list[dict]) -> tuple[dict, dict]:
    """Custo médio ponderado do estoque, na ordem em que as coisas aconteceram. Puro.

    - Compra: média = (saldo × média + qtd × custo) / (saldo + qtd).
    - Venda: sai ao custo médio do momento. No mesmo dia, a compra conta antes da venda.
    - Venda acima do saldo: as unidades sem lote ficam sem custo (None) e o saldo zera.

    Devolve (custo por venda {(pedido_id, item_id): custo_unitario ou None},
             custo médio final {produto_id: média ou None}).
    """
    eventos = []
    for c in compras:
        # (dia, ordem: compra 0 / venda 1, instante, id da compra, pedido, item, registro)
        eventos.append((str(c["data"])[:10], 0, "", int(c["id"]), "", "", c))
    for v in vendas:
        eventos.append((
            str(v["data_pedido"])[:10], 1, str(v["data_pedido"]), 0,
            str(v["pedido_id"]), str(v["item_id"]), v,
        ))
    eventos.sort(key=lambda e: e[:6])

    saldo: dict[str, int] = {}
    media: dict[str, float | None] = {}
    custos: dict[tuple[str, str], float | None] = {}
    for _dia, ordem, _instante, _cid, pedido, item, reg in eventos:
        produto = str(reg["produto_id"])
        s = saldo.get(produto, 0)
        a = media.get(produto)
        if ordem == 0:
            q = int(reg["quantidade"])
            custo = float(reg["custo_unitario"])
            a = custo if s <= 0 else (s * a + q * custo) / (s + q)
            saldo[produto] = s + q
            media[produto] = a
        else:
            n = int(reg["quantidade"])
            if a is not None and s >= n:
                custos[(pedido, item)] = a
                saldo[produto] = s - n
            else:
                custos[(pedido, item)] = None
                saldo[produto] = 0
    return custos, media


def _preparar_custo_lote(conn: sqlite3.Connection) -> None:
    """Grava na conexão o custo de lote de cada venda (tabela temporária custo_lote)."""
    conn.execute(
        """
        CREATE TEMP TABLE IF NOT EXISTS custo_lote (
            pedido_id       TEXT NOT NULL,
            item_id         TEXT NOT NULL,
            custo_unitario  REAL,
            PRIMARY KEY (pedido_id, item_id)
        )
        """
    )
    conn.execute("DELETE FROM temp.custo_lote")
    compras = [dict(r) for r in conn.execute(
        "SELECT id, produto_id, data, quantidade, custo_unitario FROM compras"
    ).fetchall()]
    custos, _ = simular_estoque(compras, _historico_vendas(conn))
    conn.executemany(
        "INSERT INTO temp.custo_lote (pedido_id, item_id, custo_unitario) VALUES (?, ?, ?)",
        [(pedido, item, custo) for (pedido, item), custo in custos.items()],
    )


def _linhas_lote_cte() -> str:
    """Mesmas linhas de _linhas_cte(), com custo_unitario trocado pelo custo do lote.

    Exige _preparar_custo_lote() na mesma conexão. MARGEM_ITEM_SQL vale sem mudança.
    """
    return _linhas_cte() + """,
        linhas_lote AS (
            SELECT l.pedido_id, l.data_pedido, l.item_id, l.produto_id, l.titulo,
                   l.quantidade, l.receita, l.taxa, l.frete,
                   cl.custo_unitario AS custo_unitario
            FROM linhas l
            LEFT JOIN temp.custo_lote cl
                   ON cl.pedido_id = l.pedido_id AND cl.item_id = l.item_id
        )
    """


def _consultar_com_lotes(sql_final: str, desde: str, ate: str) -> list[dict]:
    conn = get_connection()
    try:
        _preparar_custo_lote(conn)
        rows = conn.execute(_linhas_lote_cte() + sql_final, _params(desde, ate)).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def rentabilidade_venda(desde: str = "0000", ate: str = "9999") -> list[dict]:
    """Uma linha por venda (pedido × anúncio) em [desde, ate).

    recebido = preço pago − tarifa ML − frete do vendedor (vem do pedido, nunca digitado).
    custo = custo médio do lote no dia da venda × unidades. Sem lote cobrindo a venda,
    custo e lucro saem None, nunca 0. Não traz comprador_id.
    """
    sql = f"""
        SELECT pedido_id, item_id, produto_id, titulo, data_pedido,
               quantidade                                           AS unidades,
               receita, taxa, frete,
               receita - taxa - frete                               AS recebido,
               CASE WHEN custo_unitario IS NOT NULL
                    THEN custo_unitario * quantidade END            AS custo,
               CASE WHEN custo_unitario IS NOT NULL
                    THEN {MARGEM_ITEM_SQL} END                      AS lucro
        FROM linhas_lote
        ORDER BY data_pedido DESC, pedido_id, item_id
    """
    return _consultar_com_lotes(sql, desde, ate)


def _ads_por_produto(desde: str, ate: str) -> dict[str, float]:
    """ADS atribuído a produto (despesas.produto_id) em [desde, ate). ADS sem produto fica de fora."""
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT produto_id, SUM(valor) AS total FROM despesas
            WHERE tipo = 'anuncio' AND produto_id IS NOT NULL AND data >= ? AND data < ?
            GROUP BY produto_id
            """,
            (desde, ate),
        ).fetchall()
        return {r["produto_id"]: r["total"] for r in rows}
    finally:
        conn.close()


def _titulos() -> dict[str, str]:
    return {p["id"]: p["titulo"] for p in _consultar("SELECT id, titulo FROM produtos", ())}


def _montar_produto(v: dict, ads: float) -> dict:
    vendeu = v["unidades"] > 0
    sem_custo = v["itens_sem_custo"] > 0
    completo = vendeu and not sem_custo
    unid_c = v["unidades_com_custo"]

    # por unidade, só com as vendas que têm lote; base do ponto de equilíbrio e do ACOS máximo
    lucro_por_unidade = v["lucro_parcial"] / unid_c if unid_c else None
    preco_medio = v["receita_com_custo"] / unid_c if unid_c else None
    lpu_ok = lucro_por_unidade is not None and lucro_por_unidade > 0

    lucro_bruto = v["lucro_parcial"] if completo else None
    avisos = []
    if not vendeu:
        avisos.append("Sem vendas no período: só ADS.")
    elif sem_custo:
        avisos.append(
            f"{v['itens_sem_custo']} venda(s) sem lote de compra: lucro não calculado. "
            "Cadastre o lote deste produto."
        )
    if lucro_por_unidade is not None and not lpu_ok:
        avisos.append("Lucro por unidade não é positivo: o ADS não se paga.")

    return {
        "produto_id": v["produto_id"],
        "titulo": v["titulo"],
        "unidades": v["unidades"],
        "receita": v["receita"],
        "custo": v["custo_parcial"] if completo else None,
        "lucro_bruto": lucro_bruto,
        "lucro_por_unidade": lucro_por_unidade,
        "ads": ads,
        "lucro_apos_ads": lucro_bruto - ads if lucro_bruto is not None else None,
        "acos_pct": ads / v["receita"] * 100 if v["receita"] > 0 else None,
        "acos_maximo_pct": lucro_por_unidade / preco_medio * 100 if lpu_ok and preco_medio else None,
        "ponto_equilibrio_unidades": math.ceil(round(ads / lucro_por_unidade, 6)) if lpu_ok else None,
        "aviso": " ".join(avisos) or None,
    }


def rentabilidade_produto(desde: str = "0000", ate: str = "9999") -> list[dict]:
    """Lucro por produto em [desde, ate), com ADS atribuído ao produto.

    - lucro_bruto = Σ margem dos itens (custo do lote). None se algum item não tem lote.
    - lucro_apos_ads = lucro_bruto − ADS do produto no período.
    - acos_pct = ADS ÷ receita. acos_maximo_pct = lucro por unidade ÷ preço médio.
    - ponto_equilibrio_unidades = ADS ÷ lucro por unidade, arredondado para cima.
    Produto com ADS e sem venda no período aparece com lucro None.
    """
    sql = f"""
        SELECT produto_id,
               MAX(titulo)                                                    AS titulo,
               SUM(quantidade)                                                AS unidades,
               SUM(receita)                                                   AS receita,
               SUM(CASE WHEN custo_unitario IS NOT NULL THEN receita END)     AS receita_com_custo,
               SUM(CASE WHEN custo_unitario IS NOT NULL THEN quantidade END)  AS unidades_com_custo,
               SUM(CASE WHEN custo_unitario IS NOT NULL
                   THEN custo_unitario * quantidade END)                      AS custo_parcial,
               SUM(CASE WHEN custo_unitario IS NOT NULL
                   THEN {MARGEM_ITEM_SQL} END)                                AS lucro_parcial,
               SUM(custo_unitario IS NULL)                                    AS itens_sem_custo
        FROM linhas_lote
        GROUP BY produto_id
        ORDER BY receita DESC
    """
    ads = _ads_por_produto(desde, ate)
    titulos = _titulos()

    resultado = [_montar_produto(v, ads.pop(v["produto_id"], 0.0))
                 for v in _consultar_com_lotes(sql, desde, ate)]
    zero = {"unidades": 0, "receita": 0.0, "receita_com_custo": 0.0, "unidades_com_custo": 0,
            "custo_parcial": 0.0, "lucro_parcial": 0.0, "itens_sem_custo": 0}
    for produto_id, valor in ads.items():
        vazio = {**zero, "produto_id": produto_id, "titulo": titulos.get(produto_id, produto_id)}
        resultado.append(_montar_produto(vazio, valor))
    return resultado


def simular_preco(
    preco: float,
    custo_unitario: float,
    unidades_por_venda: int = 1,
    taxa: float = 0.0,
    frete: float = 0.0,
    ads_por_pedido: float = 0.0,
) -> dict:
    """Lucro de UM pedido, antes e depois de ADS por pedido. Puro: não lê nem grava banco.

    `preco` é o que o comprador paga pelo pedido (para kit, o preço do kit).
    lucro = preco − taxa − frete − custo_unitario × unidades_por_venda.
    """
    if preco < 0 or custo_unitario < 0 or taxa < 0 or frete < 0 or ads_por_pedido < 0:
        raise ValueError("valores não podem ser negativos")
    if not isinstance(unidades_por_venda, int) or unidades_por_venda < 1:
        raise ValueError("unidades_por_venda deve ser um inteiro maior que zero")

    recebido = preco - taxa - frete
    custo = custo_unitario * unidades_por_venda
    antes = recebido - custo
    return {
        "recebido": round(recebido, 2),
        "custo": round(custo, 2),
        "lucro_antes_ads": round(antes, 2),
        "lucro_depois_ads": round(antes - ads_por_pedido, 2),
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
