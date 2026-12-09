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

def _classe_valor(valor: float | None, base: str) -> str:
    """Valor negativo leva `negativo` (preto com ▼); a paleta não tem vermelho."""
    return f"{base} negativo" if valor is not None and valor < 0 else base


def _cobertura_txt(cobertura: float | None) -> str:
    return f"custo cobre {formatar_pct(cobertura)} da receita" if cobertura is not None else "sem receita no período"


def heroi(r: dict, anterior: dict | None, periodo_ant_txt: str,
          lucro: dict | None = None, lucro_ant: dict | None = None) -> str:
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
  {_heroi_lucro(lucro, lucro_ant) if lucro else ""}
</section>"""


def _heroi_lucro(lucro: dict, lucro_ant: dict | None) -> str:
    """Lucro líquido logo abaixo da receita, com a conta que o produz e o aviso de cobertura."""
    liquido = lucro["lucro_liquido"]
    delta = _delta(liquido, lucro_ant["lucro_liquido"]) if lucro_ant else ""
    parcial = ""
    if lucro["aviso"]:
        parcial = (
            '<p class="lucro__parcial"><span class="lucro__selo">Parcial</span>'
            f'{escape(_cobertura_txt(lucro["cobertura_custo_pct"]))}; '
            f'{formatar_inteiro(lucro["itens_sem_custo"])} item(ns) sem custo ficam fora.</p>'
        )
    return f"""<div class="heroi__lucro">
    <h3 class="rotulo">Lucro líquido</h3>
    <p class="{_classe_valor(liquido, "lucro__valor")}">{escape(formatar_brl(liquido))}</p>
    <div class="lucro__conta">
      <p class="lucro__equacao">lucro bruto {escape(formatar_brl(lucro["lucro_bruto"]))}
        <span aria-hidden="true">−</span><span class="visualmente-oculto">menos</span>
        despesas {escape(formatar_brl(lucro["despesas_total"]))}</p>
      {f'<p class="lucro__delta">{delta}</p>' if delta else ""}
      {parcial}
    </div>
  </div>"""


def faixa_kpis(r: dict, anterior: dict | None, lucro: dict | None = None) -> str:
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
        ("Lucro bruto", formatar_brl(r["margem"]), f"margem · {nota_margem}", _delta(r["margem"], ant.get("margem")) if anterior else ""),
        ("Taxas ML", formatar_brl(r["taxas"]), fatia(r["taxas"]), ""),
        ("Frete", formatar_brl(r["frete"]), f"pago pelo vendedor · {fatia(r['frete'])}", ""),
    ]
    if lucro is not None:
        celulas.append((
            "Despesas", formatar_brl(lucro["despesas_total"]),
            f"anúncios {formatar_brl(lucro['despesas_anuncio'])} · outras {formatar_brl(lucro['despesas_outras'])}",
            "",
        ))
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

def alertas(r: dict, quedas: list[dict] | None, prejuizo: list[dict], lucro: dict | None = None) -> str:
    """Faixa preta com o que pede ação. `quedas=None` significa que a detecção não rodou."""
    itens = []
    negativo = lucro is not None and lucro["lucro_liquido"] < 0
    if negativo:
        itens.append(
            '<li class="alerta"><span class="alerta__tipo">Lucro</span>'
            f'<p>Lucro líquido de <strong>{formatar_brl(lucro["lucro_liquido"])}</strong> no período: '
            f'{formatar_brl(lucro["despesas_total"])} em despesas contra '
            f'{formatar_brl(lucro["lucro_bruto"])} de lucro bruto.</p></li>'
        )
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
    conta = len(prejuizo) + len(quedas or []) + (1 if r["itens_sem_custo"] else 0) + (1 if negativo else 0)
    if quedas and len(quedas) > MAX_QUEDAS_LISTADAS:
        itens.append(
            f'<li class="alerta alerta--mais"><p>e mais {len(quedas) - MAX_QUEDAS_LISTADAS} dia(s) '
            "com queda, destacados em preto no gráfico.</p></li>"
        )

    aviso_quedas = "Quedas diárias só são analisadas em períodos de até 1 ano."
    if not itens:
        nota = "Sem quedas de receita, prejuízo ou itens sem custo no período."
        if quedas is None:
            nota = f"Sem prejuízo ou itens sem custo. {aviso_quedas}"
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


# ---------------------------------------------------------------- lucro e gastos

MAX_VENDAS_VISIVEIS = 15
MAX_VENDAS_TOTAL = 200
ROTULO_TIPO_DESPESA = {"anuncio": "Anúncio", "outra": "Outra"}


def _menos(valor: float) -> float:
    """Saída da cascata com sinal negativo, sem gerar −0,0 quando o valor é zero."""
    return -valor or 0.0


def etapas_cascata(lucro: dict, receita_sem_custo: float) -> list[dict]:
    """Etapas do faturamento ao lucro líquido, só com números de `lucro_periodo`/`resumo`.

    Taxas, frete e custo aparecem juntos: `lucro_periodo` não separa esses valores para a
    base com custo, e os totais de `resumo` incluem itens sem custo (não fecharia a conta).
    A etapa é a diferença de apresentação entre o que entrou e o lucro bruto.
    """
    faturamento = lucro["faturamento"] or 0
    bruto = lucro["lucro_bruto"] or 0
    etapas = [{"rotulo": "Faturamento", "nota": "pedidos pagos", "valor": faturamento, "tipo": "total"}]
    if receita_sem_custo:
        etapas.append({
            "rotulo": "Receita sem custo cadastrado", "nota": "fica fora do lucro até cadastrar o custo",
            "valor": _menos(receita_sem_custo), "tipo": "fora",
        })
    etapas += [
        {"rotulo": "Taxas ML, frete e custo", "nota": "dos itens com custo cadastrado",
         "valor": _menos(faturamento - receita_sem_custo - bruto), "tipo": "saida"},
        {"rotulo": "Lucro bruto", "nota": "receita − taxa − frete rateado − custo", "valor": bruto, "tipo": "total"},
        {"rotulo": "Anúncios", "nota": "despesas lançadas", "valor": _menos(lucro["despesas_anuncio"]), "tipo": "saida"},
        {"rotulo": "Outras despesas", "nota": "despesas lançadas", "valor": _menos(lucro["despesas_outras"]), "tipo": "saida"},
        {"rotulo": "Lucro líquido", "nota": "lucro bruto − despesas", "valor": lucro["lucro_liquido"], "tipo": "final"},
    ]
    # posição de cada barra: totais partem do zero, saídas descem a partir do nível anterior
    nivel = 0.0
    for e in etapas:
        if e["tipo"] in ("total", "final"):
            e["de"], e["ate"] = 0.0, e["valor"]
            nivel = e["valor"]
        else:
            e["de"], e["ate"] = nivel, nivel + e["valor"]
            nivel = e["ate"]
    return etapas


def cascata(lucro: dict, receita_sem_custo: float) -> str:
    """Tabela-cascata: cada linha tem a barra da etapa, o valor e a parte do faturamento."""
    faturamento = lucro["faturamento"] or 0
    if not faturamento and not lucro["despesas_total"]:
        return '<p class="vazio">Sem vendas pagas nem despesas no período.</p>'

    etapas = etapas_cascata(lucro, receita_sem_custo)
    pontos = [0.0] + [v for e in etapas for v in (e["de"], e["ate"])]
    menor, maior = min(pontos), max(pontos)
    escala = (maior - menor) or 1.0

    def pos(v: float) -> float:
        return (v - menor) / escala * 100

    linhas = []
    for e in etapas:
        ini, fim = sorted((pos(e["de"]), pos(e["ate"])))
        tipo = e["tipo"]
        if tipo == "final" and e["valor"] < 0:
            tipo = "final-negativo"
        eh_total = e["tipo"] in ("total", "final")
        classe_valor = _classe_valor(e["valor"], "num forte") if eh_total else "num"
        parte = formatar_pct(e["valor"] / faturamento * 100) if faturamento else "—"
        cabeca = "th" if eh_total else "td"
        sinal = "" if eh_total else '<span aria-hidden="true">− </span><span class="visualmente-oculto">menos </span>'
        escopo = ' scope="row"' if eh_total else ""
        linhas.append(
            f'<tr class="cascata__linha cascata__linha--{e["tipo"]}">'
            f'<{cabeca}{escopo} class="cascata__etapa">'
            f'<span class="cascata__rotulo">{sinal}{escape(e["rotulo"])}</span>'
            f'<span class="cascata__nota">{escape(e["nota"])}</span>'
            f'<span class="cascata__trilho" style="--zero:{pos(0):.2f}%" aria-hidden="true">'
            f'<span class="cascata__barra cascata__barra--{tipo}" style="--ini:{ini:.2f}%;--tam:{fim - ini:.2f}%"></span>'
            f"</span></{cabeca}>"
            f'<td class="{classe_valor}">{escape(formatar_brl(e["valor"]))}</td>'
            f'<td class="num cascata__parte">{parte}</td>'
            "</tr>"
        )
    aviso = f'<p class="cascata__aviso" role="note">{escape(lucro["aviso"])}</p>' if lucro["aviso"] else ""
    tabela = (
        '<table class="cascata"><caption class="visualmente-oculto">Do faturamento ao lucro líquido</caption>'
        '<thead><tr><th scope="col">Etapa</th><th scope="col" class="num">Valor</th>'
        '<th scope="col" class="num">% fat.</th></tr></thead>'
        f"<tbody>{''.join(linhas)}</tbody></table>"
    )
    return aviso + _rolagem("Do faturamento ao lucro líquido", tabela)


def tabela_despesas(despesas: list[dict], lucro: dict) -> str:
    """Despesas lançadas no período, com o total por categoria no rodapé."""
    if not despesas:
        return (
            '<p class="vazio">Nenhuma despesa lançada no período.<br>'
            'Lance pelo terminal: <code>python -m src.repo despesa anuncio 120 2026-11-05 Product Ads</code></p>'
        )
    corpo = "".join(
        "<tr>"
        f'<td class="num data">{escape(data_br(date.fromisoformat(d["data"])))}</td>'
        f'<td><span class="selo selo--{"melhor" if d["tipo"] == "anuncio" else "neutro"}">'
        f'{escape(ROTULO_TIPO_DESPESA.get(d["tipo"], str(d["tipo"])))}</span></td>'
        f'<td class="descricao">{escape(str(d["descricao"]))}</td>'
        f'<td class="num">{formatar_brl(d["valor"])}</td>'
        "</tr>"
        for d in despesas
    )
    rodape = (
        f'<tr><th scope="row" colspan="3">Anúncios</th><td class="num">{formatar_brl(lucro["despesas_anuncio"])}</td></tr>'
        f'<tr><th scope="row" colspan="3">Outras</th><td class="num">{formatar_brl(lucro["despesas_outras"])}</td></tr>'
        f'<tr class="total"><th scope="row" colspan="3">Total de despesas</th>'
        f'<td class="num forte">{formatar_brl(lucro["despesas_total"])}</td></tr>'
    )
    tabela = (
        '<table class="despesas"><thead><tr><th scope="col" class="num">Data</th><th scope="col">Tipo</th>'
        '<th scope="col">Descrição</th><th scope="col" class="num">Valor</th></tr></thead>'
        f"<tbody>{corpo}</tbody><tfoot>{rodape}</tfoot></table>"
    )
    return _rolagem("Gastos do período", tabela)


def _linhas_vendas(vendas: list[dict]) -> str:
    linhas = []
    for v in vendas:
        dia = str(v["data_pedido"])[:10]
        custo = v["custo"]
        lucro = v["lucro"]
        dica_custo = "" if custo is not None else ' title="item sem custo cadastrado"'
        if lucro is None:
            celula_lucro = '<td class="num"><span class="selo selo--neutro">sem custo</span></td>'
        else:
            celula_lucro = f'<td class="{_classe_valor(lucro, "num forte")}">{formatar_brl(lucro)}</td>'
        linhas.append(
            "<tr>"
            f'<td class="num data">{escape(data_br(date.fromisoformat(dia)))}</td>'
            f'<td class="pedido">{escape(str(v["pedido_id"]))}</td>'
            f'<td class="num">{formatar_brl(v["receita"])}</td>'
            f'<td class="num">{formatar_brl(v["taxas"])}</td>'
            f'<td class="num">{formatar_brl(v["frete"])}</td>'
            f'<td class="num"{dica_custo}>{formatar_brl(custo)}</td>'
            f"{celula_lucro}"
            "</tr>"
        )
    return "".join(linhas)


def _tabela_vendas(vendas: list[dict]) -> str:
    return (
        '<table class="vendas"><thead><tr><th scope="col" class="num">Data</th><th scope="col">Pedido</th>'
        '<th scope="col" class="num">Receita</th><th scope="col" class="num">Taxas</th>'
        '<th scope="col" class="num">Frete</th><th scope="col" class="num">Custo</th>'
        '<th scope="col" class="num">Lucro</th></tr></thead>'
        f"<tbody>{_linhas_vendas(vendas)}</tbody></table>"
    )


def tabela_vendas(vendas: list[dict]) -> str:
    """Lucro por venda: as mais recentes à vista, o resto num <details> (sem JavaScript)."""
    if not vendas:
        return '<p class="vazio">Nenhuma venda paga no período.</p>'
    visiveis = vendas[:MAX_VENDAS_VISIVEIS]
    resto = vendas[MAX_VENDAS_VISIVEIS:MAX_VENDAS_TOTAL]
    html = _rolagem("Lucro por venda", _tabela_vendas(visiveis))
    if resto:
        cortadas = len(vendas) - MAX_VENDAS_TOTAL
        nota = (
            f'<p class="vendas__corte">Mostrando {formatar_inteiro(MAX_VENDAS_TOTAL)} de '
            f"{formatar_inteiro(len(vendas))} vendas; reduza o período para ver as demais.</p>"
            if cortadas > 0 else ""
        )
        html += (
            f'<details class="mais"><summary>Ver mais {formatar_inteiro(len(resto))} venda(s)</summary>'
            f'{_rolagem("Lucro por venda, demais vendas", _tabela_vendas(resto))}{nota}</details>'
        )
    return html


def secao(numero: str, id_: str, titulo: str, apoio: str, conteudo: str, classe: str = "") -> str:
    return (
        f'<section class="secao {classe}" aria-labelledby="{id_}">'
        f"{_titulo_secao(numero, id_, titulo, apoio)}{conteudo}</section>"
    )


# ---------------------------------------------------------------- resumo de ontem

def resumo_ontem(r: dict, prejuizo: list[dict], ontem: date) -> str:
    """O mesmo resumo diário que o scheduler loga, para o dia anterior a hoje."""
    if r["cobertura_custo_pct"] is None:
        cobertura = "sem vendas"
    else:
        cobertura = f"custo cobre {formatar_pct(r['cobertura_custo_pct'])}"
    # vendeu e nada tinha custo: margem não é R$ 0,00, é desconhecida
    margem = "sem custo" if r["pedidos"] and r["margem_pct"] is None else formatar_brl(r["margem"])
    celulas = [
        ("Receita", formatar_brl(r["receita"])),
        ("Pedidos", formatar_inteiro(r["pedidos"])),
        ("Margem", margem),
        ("Cobertura", cobertura),
        ("Em prejuízo", f"{formatar_inteiro(len(prejuizo))} produto(s)"),
    ]
    itens = "".join(
        f'<div class="ontem__item"><dt class="rotulo">{escape(rotulo)}</dt>'
        f'<dd class="ontem__valor">{escape(valor)}</dd></div>'
        for rotulo, valor in celulas
    )
    return (
        '<section class="ontem" aria-labelledby="t-ontem">'
        f'<h2 id="t-ontem" class="ontem__titulo">Ontem <span>{data_br(ontem)}</span></h2>'
        f'<dl class="ontem__lista">{itens}</dl></section>'
    )


# ---------------------------------------------------------------- rentabilidade por produto

COLUNAS_RENTABILIDADE = (
    "Unid.", "Receita", "Estoque", "Custo médio", "Lucro bruto",
    "ADS", "Lucro após ADS", "ACOS", "ACOS máx.", "Equilíbrio",
)


def _sem_valor(texto: str) -> str:
    """Célula de lucro/custo ausente: selo explícito, nunca R$ 0,00."""
    return f'<td class="num"><span class="selo selo--neutro">{escape(texto)}</span></td>'


def _celula_lucro(valor: float | None, vendeu: bool) -> str:
    if valor is None:
        return _sem_valor("sem custo" if vendeu else "sem venda")
    return f'<td class="{_classe_valor(valor, "num forte")}">{formatar_brl(valor)}</td>'


def _celula_estoque(est: dict | None) -> str:
    if not est or not est["comprado"]:
        return '<td class="num" title="sem lote de compra cadastrado">—</td>'
    return f'<td class="{_classe_valor(est["quantidade"], "num")}">{formatar_inteiro(est["quantidade"])}</td>'


def _celula_custo_medio(est: dict | None) -> str:
    if not est or est["custo_medio"] is None:
        return _sem_valor("sem custo")
    return f'<td class="num">{formatar_brl(est["custo_medio"])}</td>'


def _celula_produto(l: dict, est: dict | None) -> str:
    avisos = [a for a in (l["aviso"], (est or {}).get("aviso")) if a]
    notas = "".join(f'<span class="rentab__aviso">{escape(a)}</span>' for a in avisos)
    return f'<td class="produto">{escape(str(l["titulo"]))}{notas}</td>'


def _equilibrio(unidades: int | None) -> str:
    if unidades is None:
        return "—"
    return f"{formatar_inteiro(unidades)} unid."


def _linha_rentabilidade(l: dict, est: dict | None) -> str:
    vendeu = l["unidades"] > 0
    return (
        "<tr>"
        f"{_celula_produto(l, est)}"
        f'<td class="num">{formatar_inteiro(l["unidades"])}</td>'
        f'<td class="num">{formatar_brl(l["receita"])}</td>'
        f"{_celula_estoque(est)}{_celula_custo_medio(est)}"
        f'{_celula_lucro(l["lucro_bruto"], vendeu)}'
        f'<td class="num">{formatar_brl(l["ads"])}</td>'
        f'{_celula_lucro(l["lucro_apos_ads"], vendeu)}'
        f'<td class="num">{formatar_pct(l["acos_pct"])}</td>'
        f'<td class="num">{formatar_pct(l["acos_maximo_pct"])}</td>'
        f'<td class="num">{_equilibrio(l["ponto_equilibrio_unidades"])}</td>'
        "</tr>"
    )


def tabela_rentabilidade(linhas: list[dict], estoques: dict[str, dict]) -> str:
    """Rentabilidade por produto (spec 002): dados de `rentabilidade_produto` e `estoque_produto`."""
    if not linhas:
        return '<p class="vazio">Sem vendas nem ADS por produto no período.</p>'
    corpo = "".join(_linha_rentabilidade(l, estoques.get(l["produto_id"])) for l in linhas)
    cabeca = '<th scope="col">Produto</th>' + "".join(
        f'<th scope="col" class="num">{escape(t)}</th>' for t in COLUNAS_RENTABILIDADE
    )
    tabela = (
        f'<table class="rentab"><thead><tr>{cabeca}</tr></thead>'
        f"<tbody>{corpo}</tbody></table>"
    )
    return _rolagem("Rentabilidade por produto", tabela)
