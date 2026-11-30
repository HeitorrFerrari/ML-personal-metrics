"""Página completa do painel: coleta os dados em `src.metrics` e monta o HTML."""

from datetime import date
from html import escape
from pathlib import Path

from src import metrics
from src.anomalias import detectar_anomalias
from src.painel import blocos
from src.painel.formato import data_br
from src.painel.grafico import grafico_receita
from src.painel.periodo import intervalo_metrics, periodo_anterior, periodo_da_consulta, total_dias

CSS_PATH = Path(__file__).resolve().parent.parent / "static" / "dashboard.css"

# a detecção de quedas percorre dia a dia; acima disso o custo não compensa no painel
MAX_DIAS_ANOMALIAS = 366

LEGENDA_GRAFICO = (
    '<p class="legenda"><span class="legenda__item legenda__item--venda">receita do dia</span>'
    '<span class="legenda__item legenda__item--media">média do período</span>'
    '<span class="legenda__item legenda__item--queda">queda &gt; 50% vs. 28 dias</span></p>'
)


def _css() -> str:
    return CSS_PATH.read_text(encoding="utf-8")


def coletar_dados(inicio: date, fim: date) -> dict:
    """Tudo o que a página mostra, vindo só de `src.metrics` e `src.anomalias`."""
    desde, ate = intervalo_metrics(inicio, fim)
    try:
        ant_inicio, ant_fim = periodo_anterior(inicio, fim)
        anterior = metrics.resumo(*intervalo_metrics(ant_inicio, ant_fim))
    except OverflowError:  # período começando perto de 0001-01-01
        ant_inicio = ant_fim = None
        anterior = None
    quedas = detectar_anomalias(desde, ate) if total_dias(inicio, fim) <= MAX_DIAS_ANOMALIAS else None
    return {
        "resumo": metrics.resumo(desde, ate),
        "anterior": anterior,
        "periodo_anterior": (ant_inicio, ant_fim),
        "diaria": metrics.receita_diaria(desde, ate),
        "top": metrics.top_produtos(desde, ate, limite=10),
        "prejuizo": metrics.produtos_prejuizo(desde, ate),
        "precos": metrics.posicao_preco(),
        "quedas": quedas,
    }


def _documento(titulo: str, corpo: str) -> str:
    return f"""<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light">
<title>{escape(titulo)}</title>
<style>{_css()}</style>
</head>
<body>
<a class="pular" href="#conteudo">Pular para o conteúdo</a>
{corpo}
</body>
</html>"""


def renderizar_pagina(params: dict[str, list[str]] | None = None, hoje: date | None = None) -> str:
    """HTML completo do painel para a query string recebida."""
    hoje = hoje or date.today()
    inicio, fim = periodo_da_consulta(params or {}, hoje)
    d = coletar_dados(inicio, fim)
    r = d["resumo"]

    periodo_txt = f"{data_br(inicio)} a {data_br(fim)}"
    ant_inicio, ant_fim = d["periodo_anterior"]
    periodo_ant_txt = f"{data_br(ant_inicio)} a {data_br(ant_fim)}" if ant_inicio else ""
    dias_queda = {q["dia"] for q in d["quedas"] or []}

    svg = grafico_receita(d["diaria"], inicio, fim, dias_queda)
    if svg.startswith("<svg"):
        conteudo_grafico = (
            '<div class="grafico-rolagem" role="region" aria-label="Gráfico de receita diária" tabindex="0">'
            f"{svg}</div>{LEGENDA_GRAFICO}"
        )
    else:
        conteudo_grafico = svg  # estado vazio, sem legenda
    grafico = blocos.secao(
        "01", "t-receita", "Receita diária", periodo_txt, conteudo_grafico,
        "secao--grafico",
    )
    top = blocos.secao(
        "02", "t-top", "Produtos mais vendidos", "Top 10 por receita no período",
        blocos.tabela_top(d["top"], r["receita"]),
    )
    precos = blocos.secao(
        "03", "t-precos", "Posição de preço", "Seu preço atual contra a última coleta de concorrentes",
        blocos.tabela_precos(d["precos"]),
    )

    corpo = f"""{blocos.cabecalho(inicio, fim, hoje)}
<main id="conteudo" class="folha">
  {blocos.linha_periodo(inicio, fim, hoje)}
  {blocos.heroi(r, d["anterior"], periodo_ant_txt)}
  {blocos.faixa_kpis(r, d["anterior"])}
  {blocos.alertas(r, d["quedas"], d["prejuizo"])}
  {grafico}
  <div class="duas-colunas">{top}{precos}</div>
  <footer class="colofao">
    <p>Venda = pedido pago. Margem = receita − taxa ML − frete rateado − custo vigente na data do pedido;
    só itens com custo cadastrado entram. Variações comparam com o período anterior de mesmo tamanho.</p>
    <p>Dados locais do último sync. Valores em R$.</p>
  </footer>
</main>"""
    return _documento(f"ML Métricas · {periodo_txt}", corpo)


def renderizar_erro() -> str:
    corpo = """<main id="conteudo" class="folha folha--erro">
  <section class="secao">
    <h1 class="erro__titulo">Não foi possível carregar o painel</h1>
    <p class="vazio">Veja o log do servidor para detalhes.</p>
    <p><a class="botao" href="./">Tentar de novo</a></p>
  </section>
</main>"""
    return _documento("ML Métricas · erro", corpo)
