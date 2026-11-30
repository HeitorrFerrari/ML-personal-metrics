"""Gráfico de receita diária em SVG puro (sem JavaScript; o CSP bloqueia scripts)."""

from datetime import date, timedelta
from html import escape

from src.painel.formato import dia_mes, formatar_brl, formatar_brl_curto, formatar_inteiro

LARGURA, ALTURA = 800, 260
# margem esquerda cabe rótulos como "R$ 999,9 mil" em 9px mono sem cortar o "R"
M_ESQ, M_DIR, M_TOPO, M_BASE = 80, 8, 16, 28
LIMITE_DIAS_COMPLETOS = 366
ATRASO_MAXIMO_BARRAS = 60  # barras além disso entram juntas, para a animação não se arrastar


def _dias_do_grafico(por_dia: dict, inicio: date, fim: date) -> list[str]:
    total = (fim - inicio).days + 1
    if total <= LIMITE_DIAS_COMPLETOS:
        # completa os dias sem venda com zero, só para o desenho
        return [(inicio + timedelta(days=i)).isoformat() for i in range(total)]
    return sorted(por_dia)


def grafico_receita(linhas: list[dict], inicio: date, fim: date, dias_queda: set[str] | None = None) -> str:
    """Barras de receita por dia, com linha de média e destaque nos dias de queda."""
    dias_queda = dias_queda or set()
    por_dia = {l["dia"]: l for l in linhas}
    dias = _dias_do_grafico(por_dia, inicio, fim)
    receitas = [(por_dia.get(d, {}).get("receita") or 0) for d in dias]

    if not dias or not any(receitas):
        return '<p class="vazio">Nenhuma venda paga no período.</p>'

    area_l = LARGURA - M_ESQ - M_DIR
    area_a = ALTURA - M_TOPO - M_BASE
    maximo = max(receitas) or 1
    passo = area_l / len(dias)
    largura_barra = max(passo * 0.62, 1)
    base_y = M_TOPO + area_a

    partes = []
    for i in range(1, 5):
        y = base_y - area_a * i / 4
        partes.append(f'<line class="grade" x1="{M_ESQ}" x2="{LARGURA - M_DIR}" y1="{y:.1f}" y2="{y:.1f}"/>')
        partes.append(
            f'<text class="eixo" x="{M_ESQ - 8}" y="{y + 4:.1f}" text-anchor="end">'
            f"{escape(formatar_brl_curto(maximo * i / 4))}</text>"
        )

    rotulos_a_cada = max(1, len(dias) // 8)
    for i, (dia, receita) in enumerate(zip(dias, receitas)):
        h = area_a * receita / maximo
        x = M_ESQ + i * passo + (passo - largura_barra) / 2
        classe = "barra barra--queda" if dia in dias_queda else "barra"
        pedidos = formatar_inteiro(por_dia.get(dia, {}).get("pedidos"))
        dica = f"{dia_mes(dia)}: {formatar_brl(receita)} · {pedidos} pedido(s)"
        if dia in dias_queda:
            dica += " · queda de receita"
        partes.append(
            f'<rect class="{classe}" style="--i:{min(i, ATRASO_MAXIMO_BARRAS)}" x="{x:.1f}" '
            f'y="{base_y - h:.1f}" width="{largura_barra:.1f}" height="{h:.1f}">'
            f"<title>{escape(dica)}</title></rect>"
        )
        if i % rotulos_a_cada == 0:
            partes.append(
                f'<text class="eixo" x="{x + largura_barra / 2:.1f}" y="{ALTURA - 8}" '
                f'text-anchor="middle">{dia_mes(dia)}</text>'
            )

    total = sum(receitas)
    media = total / len(dias)
    y_media = base_y - area_a * media / maximo
    partes.append(f'<line class="base" x1="{M_ESQ}" x2="{LARGURA - M_DIR}" y1="{base_y}" y2="{base_y}"/>')
    partes.append(
        f'<line class="media" x1="{M_ESQ}" x2="{LARGURA - M_DIR}" y1="{y_media:.1f}" y2="{y_media:.1f}"/>'
        f'<text class="media__rotulo" x="{LARGURA - M_DIR}" y="{y_media - 6:.1f}" text-anchor="end">'
        f"média {escape(formatar_brl_curto(media))}/dia</text>"
    )

    descricao = (
        f"Receita diária de {len(dias)} dias, total {formatar_brl(total)}, "
        f"média de {formatar_brl(media)} por dia, pico de {formatar_brl(maximo)}."
    )
    if dias_queda:
        descricao += f" {len(dias_queda)} dia(s) com queda destacada(s)."
    return (
        f'<svg class="grafico" viewBox="0 0 {LARGURA} {ALTURA}" role="img" '
        f'aria-label="{escape(descricao)}">{"".join(partes)}</svg>'
    )
