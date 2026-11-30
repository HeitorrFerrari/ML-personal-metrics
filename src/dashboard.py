"""Renderização do painel em HTML. Só apresenta o que vem de `src.metrics`.

Nenhuma regra de negócio mora aqui: receita, margem, frete e posição de preço
são calculados em `src.metrics`; este módulo apenas formata e desenha.
"""

import re
from datetime import date, timedelta
from html import escape
from pathlib import Path

from src import metrics

CSS_PATH = Path(__file__).resolve().parent / "static" / "dashboard.css"

ATALHOS_DIAS = (7, 30, 90)
DIAS_PADRAO = 30
_DATA_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


# ---------------------------------------------------------------- período

def _data_valida(valor: str | None) -> date | None:
    if not valor or not _DATA_RE.match(valor):
        return None
    try:
        return date.fromisoformat(valor)
    except ValueError:
        return None


def periodo_da_consulta(params: dict[str, list[str]], hoje: date | None = None) -> tuple[date, date]:
    """Converte a query string em (inicio, fim), ambos inclusivos, como o usuário vê.

    Aceita `dias=N` (atalho) ou `desde`/`ate` em YYYY-MM-DD. Valores inválidos
    caem no padrão dos últimos 30 dias.
    """
    hoje = hoje or date.today()
    dias = (params.get("dias") or [""])[0]
    if dias.isdigit() and 1 <= int(dias) <= 3660:
        return hoje - timedelta(days=int(dias) - 1), hoje

    inicio = _data_valida((params.get("desde") or [None])[0])
    fim = _data_valida((params.get("ate") or [None])[0])
    if inicio and fim and inicio <= fim:
        return inicio, fim
    return hoje - timedelta(days=DIAS_PADRAO - 1), hoje


def _intervalo_metrics(inicio: date, fim: date) -> tuple[str, str]:
    """Período [desde, ate) exigido por `src.metrics`, a partir do intervalo inclusivo da UI."""
    return inicio.isoformat(), (fim + timedelta(days=1)).isoformat()


# ---------------------------------------------------------------- formatação

def formatar_brl(valor: float | None) -> str:
    if valor is None:
        return "—"
    sinal = "−" if valor < 0 else ""
    inteiro, centavos = f"{abs(valor):,.2f}".split(".")
    return f"{sinal}R$ {inteiro.replace(',', '.')},{centavos}"


def formatar_inteiro(valor: float | int | None) -> str:
    return f"{int(valor or 0):,}".replace(",", ".")


def formatar_pct(valor: float | None) -> str:
    if valor is None:
        return "—"
    return f"{valor:.1f}%".replace(".", ",")


def _data_br(d: date) -> str:
    return d.strftime("%d/%m/%Y")


# ---------------------------------------------------------------- blocos

def _kpis(r: dict) -> str:
    margem_nota = (
        f"{formatar_pct(r['margem_pct'])} da receita com custo"
        if r["margem_pct"] is not None else "sem custos cadastrados"
    )
    cartoes = [
        ("Receita", formatar_brl(r["receita"]), f"{formatar_inteiro(r['unidades'])} unidades", True),
        ("Pedidos", formatar_inteiro(r["pedidos"]), "pagos no período", False),
        ("Ticket médio", formatar_brl(r["ticket_medio"]), "receita ÷ pedidos", False),
        ("Margem", formatar_brl(r["margem"]), margem_nota, False),
        ("Taxas ML", formatar_brl(r["taxas"]), "tarifas de venda", False),
        ("Frete", formatar_brl(r["frete"]), "pago pelo vendedor", False),
    ]
    itens = "".join(
        f'<div class="cartao kpi{" kpi--destaque" if destaque else ""}">'
        f"<dt>{escape(rotulo)}</dt>"
        f"<dd>{escape(valor)}</dd>"
        f'<dd class="kpi__nota">{escape(nota)}</dd>'
        "</div>"
        for rotulo, valor, nota, destaque in cartoes
    )
    html = f'<section aria-labelledby="t-kpis"><h2 id="t-kpis" class="visualmente-oculto">Indicadores</h2><dl class="kpis">{itens}</dl></section>'
    if r["itens_sem_custo"]:
        html += (
            f'<p class="aviso" role="note">{formatar_inteiro(r["itens_sem_custo"])} '
            "item(ns) vendido(s) sem custo cadastrado ficaram fora da margem.</p>"
        )
    return html


def _grafico_receita(linhas: list[dict], inicio: date, fim: date) -> str:
    por_dia = {l["dia"]: l for l in linhas}
    total_dias = (fim - inicio).days + 1
    if total_dias <= 366:
        # completa os dias sem venda com zero, só para o desenho
        dias = [(inicio + timedelta(days=i)).isoformat() for i in range(total_dias)]
    else:
        dias = sorted(por_dia)

    if not dias or not any(por_dia.get(d, {}).get("receita") for d in dias):
        return '<p class="vazio">Nenhuma venda paga no período.</p>'

    largura, altura = 800, 240
    m_esq, m_dir, m_topo, m_base = 64, 8, 12, 28
    area_l, area_a = largura - m_esq - m_dir, altura - m_topo - m_base
    maximo = max((por_dia.get(d, {}).get("receita") or 0) for d in dias) or 1
    passo = area_l / len(dias)
    largura_barra = max(passo * 0.7, 1)

    partes = []
    for i in range(5):
        valor = maximo * i / 4
        y = m_topo + area_a - area_a * i / 4
        partes.append(f'<line class="grade" x1="{m_esq}" x2="{largura - m_dir}" y1="{y:.1f}" y2="{y:.1f}"/>')
        partes.append(
            f'<text class="eixo" x="{m_esq - 8}" y="{y + 4:.1f}" text-anchor="end">'
            f"{escape(formatar_brl(valor).replace(',00', ''))}</text>"
        )

    rotulos_a_cada = max(1, len(dias) // 8)
    for i, dia in enumerate(dias):
        linha = por_dia.get(dia, {})
        receita = linha.get("receita") or 0
        h = area_a * receita / maximo
        x = m_esq + i * passo + (passo - largura_barra) / 2
        y = m_topo + area_a - h
        dica = f"{dia[8:10]}/{dia[5:7]}: {formatar_brl(receita)} · {formatar_inteiro(linha.get('pedidos'))} pedido(s)"
        partes.append(
            f'<rect class="barra" x="{x:.1f}" y="{y:.1f}" width="{largura_barra:.1f}" '
            f'height="{h:.1f}" rx="2"><title>{escape(dica)}</title></rect>'
        )
        if i % rotulos_a_cada == 0:
            partes.append(
                f'<text class="eixo" x="{x + largura_barra / 2:.1f}" y="{altura - 8}" '
                f'text-anchor="middle">{dia[8:10]}/{dia[5:7]}</text>'
            )

    total = sum((por_dia.get(d, {}).get("receita") or 0) for d in dias)
    descricao = f"Receita diária de {len(dias)} dias, total {formatar_brl(total)}, pico de {formatar_brl(maximo)}."
    return (
        f'<svg class="grafico" viewBox="0 0 {largura} {altura}" role="img" '
        f'aria-label="{escape(descricao)}">{"".join(partes)}</svg>'
    )


def _tabela_top(linhas: list[dict]) -> str:
    if not linhas:
        return '<p class="vazio">Sem produtos vendidos no período.</p>'
    corpo = "".join(
        "<tr>"
        f"<td>{escape(str(l['titulo']))}</td>"
        f'<td class="num">{formatar_inteiro(l["unidades"])}</td>'
        f'<td class="num">{formatar_brl(l["receita"])}</td>'
        f'<td class="num">{formatar_brl(l["margem"])}</td>'
        "</tr>"
        for l in linhas
    )
    return (
        '<div class="tabela-rolagem"><table>'
        '<thead><tr><th scope="col">Produto</th><th scope="col" class="num">Unid.</th>'
        '<th scope="col" class="num">Receita</th><th scope="col" class="num">Margem</th></tr></thead>'
        f"<tbody>{corpo}</tbody></table></div>"
    )


def _selo_preco(meu: float, menor: float | None) -> str:
    if menor is None:
        return '<span class="selo selo--neutro">Sem coleta</span>'
    if meu <= menor:
        return '<span class="selo selo--melhor">Menor preço</span>'
    return '<span class="selo selo--acima">Acima do menor</span>'


def _tabela_precos(linhas: list[dict]) -> str:
    if not linhas:
        return '<p class="vazio">Nenhum preço coletado ainda.</p>'
    corpo = "".join(
        "<tr>"
        f"<td>{escape(str(l['titulo']))}</td>"
        f'<td class="num">{formatar_brl(l["meu_preco"])}</td>'
        f'<td class="num">{formatar_brl(l["menor_concorrente"])}</td>'
        f'<td class="num">{formatar_brl(l["media_concorrentes"])}</td>'
        f"<td>{_selo_preco(l['meu_preco'], l['menor_concorrente'])}</td>"
        "</tr>"
        for l in linhas
    )
    return (
        '<div class="tabela-rolagem"><table>'
        '<thead><tr><th scope="col">Produto</th><th scope="col" class="num">Meu preço</th>'
        '<th scope="col" class="num">Menor</th><th scope="col" class="num">Média</th>'
        '<th scope="col">Posição</th></tr></thead>'
        f"<tbody>{corpo}</tbody></table></div>"
    )


def _cabecalho(inicio: date, fim: date, hoje: date) -> str:
    atalhos = []
    for n in ATALHOS_DIAS:
        atual = fim == hoje and (fim - inicio).days + 1 == n
        marcado = ' aria-current="true"' if atual else ""
        atalhos.append(
            f'<a class="atalho" href="?dias={n}"{marcado} '
            f'aria-label="Últimos {n} dias">{n}d</a>'
        )
    return f"""
<header class="topo">
  <div class="topo__conteudo">
    <div class="marca">
      <span class="marca__icone" aria-hidden="true">
        <svg width="16" height="16" viewBox="0 0 16 16" fill="none"><path d="M2 13V9M6 13V5M10 13V7M14 13V3" stroke="#fff" stroke-width="2" stroke-linecap="round"/></svg>
      </span>
      <span>ML Métricas<small>Painel do vendedor</small></span>
    </div>
    <form class="periodo" method="get" aria-label="Período">
      <nav class="atalhos" aria-label="Atalhos de período">{"".join(atalhos)}</nav>
      <label>De<input type="date" name="desde" value="{inicio.isoformat()}" required></label>
      <label>Até<input type="date" name="ate" value="{fim.isoformat()}" required></label>
      <button class="botao" type="submit">Aplicar</button>
    </form>
  </div>
</header>"""


# ---------------------------------------------------------------- página

def renderizar_pagina(params: dict[str, list[str]] | None = None, hoje: date | None = None) -> str:
    """HTML completo do painel para a query string recebida."""
    hoje = hoje or date.today()
    inicio, fim = periodo_da_consulta(params or {}, hoje)
    desde, ate = _intervalo_metrics(inicio, fim)

    r = metrics.resumo(desde, ate)
    diaria = metrics.receita_diaria(desde, ate)
    top = metrics.top_produtos(desde, ate, limite=10)
    precos = metrics.posicao_preco()

    css = CSS_PATH.read_text(encoding="utf-8")
    periodo_txt = f"{_data_br(inicio)} a {_data_br(fim)}"
    return f"""<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ML Métricas · {escape(periodo_txt)}</title>
<style>{css}</style>
</head>
<body>
{_cabecalho(inicio, fim, hoje)}
<main class="conteudo">
  {_kpis(r)}
  <section class="cartao" aria-labelledby="t-receita">
    <h2 id="t-receita" class="titulo-secao">Receita diária</h2>
    <p class="subtitulo">{escape(periodo_txt)}</p>
    {_grafico_receita(diaria, inicio, fim)}
  </section>
  <div class="duas-colunas">
    <section class="cartao" aria-labelledby="t-top">
      <h2 id="t-top" class="titulo-secao">Produtos mais vendidos</h2>
      <p class="subtitulo">Top 10 por receita no período</p>
      {_tabela_top(top)}
    </section>
    <section class="cartao" aria-labelledby="t-precos">
      <h2 id="t-precos" class="titulo-secao">Posição de preço</h2>
      <p class="subtitulo">Seu preço atual contra a última coleta de concorrentes</p>
      {_tabela_precos(precos)}
    </section>
  </div>
  <footer class="rodape">Vendas consideradas: pedidos pagos. Valores em R$.</footer>
</main>
</body>
</html>"""


def renderizar_erro() -> str:
    css = CSS_PATH.read_text(encoding="utf-8")
    return f"""<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8"><title>ML Métricas · erro</title><style>{css}</style></head>
<body><main class="conteudo"><div class="cartao">
<h1 class="titulo-secao">Não foi possível carregar o painel</h1>
<p class="vazio">Veja o log do servidor para detalhes.</p>
</div></main></body></html>"""
