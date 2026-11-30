"""Blocos de HTML do painel. Recebem dados prontos de `src.metrics` e só desenham."""

from datetime import date
from html import escape

from src.painel.formato import (
    data_br,
    dia_mes,
    formatar_brl,
    formatar_inteiro,
    formatar_pct,
    formatar_variacao,
    variacao_pct,
)
from src.painel.periodo import ATALHOS_DIAS, total_dias

MAX_QUEDAS_LISTADAS = 5


def _titulo_secao(numero: str, id_: str, texto: str, apoio: str = "") -> str:
    apoio_html = f'<p class="secao__apoio">{escape(apoio)}</p>' if apoio else ""
    return (
        '<header class="secao__cabeca">'
        f'<h2 id="{id_}" class="secao__titulo"><span class="secao__num" aria-hidden="true">{numero}</span>'
        f"{escape(texto)}</h2>{apoio_html}</header>"
    )


def _delta(atual: float | None, anterior: float | None) -> str:
    """Selo de variação contra o período anterior; vazio quando não há base."""
    v = variacao_pct(atual, anterior)
    if v is None:
        return '<span class="delta delta--neutro">sem base anterior</span>'
    if round(v, 1) == 0:
        return '<span class="delta delta--neutro">estável</span>'
    classe, seta = ("delta--alta", "▲") if v > 0 else ("delta--baixa", "▼")
    return (
        f'<span class="delta {classe}"><span aria-hidden="true">{seta}</span> {formatar_variacao(v)}'
        '<span class="visualmente-oculto"> contra o período anterior</span></span>'
    )


# ---------------------------------------------------------------- topo

def cabecalho(inicio: date, fim: date, hoje: date) -> str:
    atalhos = []
    for n in ATALHOS_DIAS:
        atual = fim == hoje and total_dias(inicio, fim) == n
        marcado = ' aria-current="true"' if atual else ""
        atalhos.append(
            f'<a class="atalho" href="?dias={n}"{marcado} aria-label="Últimos {n} dias">{n}d</a>'
        )
    return f"""
<header class="topo">
  <div class="topo__faixa">
    <a class="marca" href="./" aria-label="ML Métricas, início">
      <span class="marca__selo" aria-hidden="true">ML</span>
      <span class="marca__nome">Métricas<span class="marca__sub">Livro-razão do vendedor</span></span>
    </a>
    <form class="periodo" method="get" aria-label="Período">
      <nav class="atalhos" aria-label="Atalhos de período">{"".join(atalhos)}</nav>
      <div class="periodo__datas">
        <label>De<input type="date" name="desde" value="{inicio.isoformat()}" required></label>
        <label>Até<input type="date" name="ate" value="{fim.isoformat()}" required></label>
        <button class="botao" type="submit">Aplicar</button>
      </div>
    </form>
  </div>
</header>"""


def linha_periodo(inicio: date, fim: date, hoje: date) -> str:
    dias = total_dias(inicio, fim)
    return (
        '<div class="regua" role="presentation">'
        f'<span>Período <strong>{data_br(inicio)} — {data_br(fim)}</strong></span>'
        f"<span>{formatar_inteiro(dias)} {'dia' if dias == 1 else 'dias'}</span>"
        f'<span class="regua__fim">Gerado em {data_br(hoje)}</span>'
        "</div>"
    )


# ---------------------------------------------------------------- herói e KPIs

def heroi(r: dict, anterior: dict | None, periodo_ant_txt: str) -> str:
    receita_ant = anterior["receita"] if anterior else None
    comparacao = (
        f'{_delta(r["receita"], receita_ant)}'
        f'<span class="heroi__ref">vs. {formatar_brl(receita_ant)} em {escape(periodo_ant_txt)}</span>'
        if anterior else ""
    )
    pedidos = formatar_inteiro(r["pedidos"])
    return f"""
<section class="heroi" aria-labelledby="t-heroi">
  <h2 id="t-heroi" class="rotulo">Receita do período</h2>
  <p class="heroi__valor">{escape(formatar_brl(r["receita"]))}</p>
  <div class="heroi__lado">
    <p class="heroi__comparacao">{comparacao}</p>
    <p class="heroi__nota"><strong>{formatar_inteiro(r["unidades"])}</strong> unidades em
      <strong>{pedidos}</strong> {"pedido pago" if r["pedidos"] == 1 else "pedidos pagos"}</p>
  </div>
</section>"""


def faixa_kpis(r: dict, anterior: dict | None) -> str:
    ant = anterior or {}
    receita = r["receita"] or 0

    def fatia(valor: float) -> str:
        return f"{formatar_pct(valor / receita * 100)} da receita" if receita else "sem receita no período"

    if r["margem_pct"] is not None:
        nota_margem = (
            f"{formatar_pct(r['margem_pct'])} da receita com custo · "
            f"custo cobre {formatar_pct(r['cobertura_custo_pct'])} da receita"
        )
    else:
        nota_margem = "sem custos cadastrados"

    celulas = [
        ("Pedidos", formatar_inteiro(r["pedidos"]), "pagos no período", _delta(r["pedidos"], ant.get("pedidos")) if anterior else ""),
        ("Ticket médio", formatar_brl(r["ticket_medio"]), "receita ÷ pedidos", _delta(r["ticket_medio"], ant.get("ticket_medio")) if anterior else ""),
        ("Margem", formatar_brl(r["margem"]), nota_margem, _delta(r["margem"], ant.get("margem")) if anterior else ""),
        ("Taxas ML", formatar_brl(r["taxas"]), fatia(r["taxas"]), ""),
        ("Frete", formatar_brl(r["frete"]), f"pago pelo vendedor · {fatia(r['frete'])}", ""),
    ]
    itens = []
    for rotulo, valor, nota, delta in celulas:
        delta_html = f'<dd class="kpi__delta">{delta}</dd>' if delta else ""
        itens.append(
            '<div class="kpi">'
            f'<dt class="rotulo">{escape(rotulo)}</dt>'
            f'<dd class="kpi__valor">{escape(valor)}</dd>'
            f'<dd class="kpi__nota">{escape(nota)}</dd>'
            f"{delta_html}</div>"
        )
    return (
        '<section class="faixa" aria-labelledby="t-kpis">'
        '<h2 id="t-kpis" class="visualmente-oculto">Indicadores</h2>'
        f'<dl class="kpis">{"".join(itens)}</dl></section>'
    )


# ---------------------------------------------------------------- alertas

def alertas(r: dict, quedas: list[dict] | None, prejuizo: list[dict]) -> str:
    """Faixa preta com o que pede ação. `quedas=None` significa que a detecção não rodou."""
    itens = []
    if r["itens_sem_custo"]:
        receita_sem = formatar_brl(r["receita_sem_custo"])
        parte = formatar_pct(100 - r["cobertura_custo_pct"]) if r["cobertura_custo_pct"] is not None else "—"
        itens.append(
            '<li class="alerta"><span class="alerta__tipo">Custo</span>'
            f'<p>{formatar_inteiro(r["itens_sem_custo"])} item(ns) vendido(s) sem custo cadastrado ficaram fora da margem '
            f"— {receita_sem} de receita ({parte} do período).</p></li>"
        )
    for p in prejuizo:
        itens.append(
            '<li class="alerta"><span class="alerta__tipo">Prejuízo</span>'
            f'<p><strong>{escape(str(p["titulo"]))}</strong>: margem de {formatar_brl(p["margem"])} '
            f'em {formatar_inteiro(p["unidades"])} unid. ({formatar_brl(p["receita"])} de receita).</p></li>'
        )
    for q in (quedas or [])[:MAX_QUEDAS_LISTADAS]:
        itens.append(
            '<li class="alerta"><span class="alerta__tipo">Queda</span>'
            f'<p><strong>{dia_mes(q["dia"])}</strong>: {formatar_brl(q["receita"])}, '
            f'{formatar_pct(q["queda_pct"])} abaixo da média de 28 dias ({formatar_brl(q["media_28d"])}).</p></li>'
        )
    conta = len(prejuizo) + len(quedas or []) + (1 if r["itens_sem_custo"] else 0)
    if quedas and len(quedas) > MAX_QUEDAS_LISTADAS:
        itens.append(
            f'<li class="alerta alerta--mais"><p>e mais {len(quedas) - MAX_QUEDAS_LISTADAS} dia(s) '
            "com queda, destacados em preto no gráfico.</p></li>"
        )

    aviso_quedas = "Quedas diárias só são analisadas em períodos de até 1 ano."
    if not itens:
        nota = "Sem quedas de receita, produtos no prejuízo ou itens sem custo no período."
        if quedas is None:
            nota = f"Sem produtos no prejuízo ou itens sem custo. {aviso_quedas}"
        return f'<p class="tranquilo" role="status">{escape(nota)}</p>'
    if quedas is None:
        itens.append(f'<li class="alerta alerta--mais"><p>{escape(aviso_quedas)}</p></li>')

    return (
        '<section class="alertas" aria-labelledby="t-alertas">'
        f'<h2 id="t-alertas" class="alertas__titulo">Atenção <span class="alertas__conta">{conta}</span></h2>'
        f'<ul class="alertas__lista">{"".join(itens)}</ul></section>'
    )


# ---------------------------------------------------------------- tabelas

def _rolagem(rotulo: str, tabela: str) -> str:
    # tabindex permite rolar a tabela pelo teclado quando ela é mais larga que a tela
    return f'<div class="tabela-rolagem" role="region" aria-label="{escape(rotulo)}" tabindex="0">{tabela}</div>'


def tabela_top(linhas: list[dict], receita_total: float) -> str:
    if not linhas:
        return '<p class="vazio">Sem produtos vendidos no período.</p>'
    corpo = []
    for i, l in enumerate(linhas, start=1):
        parte = (l["receita"] or 0) / receita_total * 100 if receita_total else 0
        margem = l["margem"]
        classe_margem = "num negativo" if margem is not None and margem < 0 else "num"
        titulo_margem = "" if margem is not None else ' title="sem custo cadastrado"'
        corpo.append(
            "<tr>"
            f'<td class="pos">{i:02d}</td>'
            f"<td class=\"produto\">{escape(str(l['titulo']))}</td>"
            f'<td class="num">{formatar_inteiro(l["unidades"])}</td>'
            f'<td class="num"><span class="valor-com-barra">{formatar_brl(l["receita"])}'
            f'<span class="parte" style="--parte:{parte:.1f}%" aria-hidden="true"></span></span></td>'
            f'<td class="num">{formatar_pct(parte)}</td>'
            f'<td class="{classe_margem}"{titulo_margem}>{formatar_brl(margem)}</td>'
            "</tr>"
        )
    tabela = (
        '<table><thead><tr><th scope="col" class="pos">#</th><th scope="col">Produto</th>'
        '<th scope="col" class="num">Unid.</th><th scope="col" class="num">Receita</th>'
        '<th scope="col" class="num">Parte</th><th scope="col" class="num">Margem</th></tr></thead>'
        f"<tbody>{''.join(corpo)}</tbody></table>"
    )
    return _rolagem("Produtos mais vendidos", tabela)


def _selo_preco(meu: float, menor: float | None) -> str:
    if menor is None:
        return '<span class="selo selo--neutro">Sem coleta</span>'
    if meu <= menor:
        return '<span class="selo selo--melhor">Menor preço</span>'
    return '<span class="selo selo--acima">Acima do menor</span>'


def tabela_precos(linhas: list[dict]) -> str:
    if not linhas:
        return '<p class="vazio">Nenhum preço coletado ainda.</p>'
    corpo = "".join(
        "<tr>"
        f"<td class=\"produto\">{escape(str(l['titulo']))}</td>"
        f'<td class="num forte">{formatar_brl(l["meu_preco"])}</td>'
        f'<td class="num">{formatar_brl(l["menor_concorrente"])}</td>'
        f'<td class="num">{formatar_brl(l["media_concorrentes"])}</td>'
        f'<td class="num">{formatar_variacao(variacao_pct(l["meu_preco"], l["menor_concorrente"]))}</td>'
        f"<td>{_selo_preco(l['meu_preco'], l['menor_concorrente'])}</td>"
        "</tr>"
        for l in linhas
    )
    tabela = (
        '<table><thead><tr><th scope="col">Produto</th><th scope="col" class="num">Meu preço</th>'
        '<th scope="col" class="num">Menor</th><th scope="col" class="num">Média</th>'
        '<th scope="col" class="num">vs. menor</th><th scope="col">Posição</th></tr></thead>'
        f"<tbody>{corpo}</tbody></table>"
    )
    return _rolagem("Posição de preço", tabela)


def secao(numero: str, id_: str, titulo: str, apoio: str, conteudo: str, classe: str = "") -> str:
    return (
        f'<section class="secao {classe}" aria-labelledby="{id_}">'
        f"{_titulo_secao(numero, id_, titulo, apoio)}{conteudo}</section>"
    )
