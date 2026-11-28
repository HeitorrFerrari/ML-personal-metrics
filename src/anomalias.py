"""Anomalias de receita diária por regra estatística simples.

Sem LLM, sem rede, sem escrita no banco. Os números vêm de metrics.receita_diaria().
"""

import logging
from datetime import date, timedelta

from src.metrics import receita_diaria

logger = logging.getLogger(__name__)

JANELA_DIAS = 28
MIN_HISTORICO_DIAS = 7
LIMIAR_PADRAO_PCT = 50


def detectar_anomalias(desde: str, ate: str, limiar_pct: float = LIMIAR_PADRAO_PCT) -> list[dict]:
    """Dias de [desde, ate) cuja receita caiu mais de `limiar_pct`% contra a média dos 28 dias anteriores.

    - Datas em 'YYYY-MM-DD'; `ate` é exclusivo.
    - Dias sem venda dentro do período contam como receita 0. Dias sem venda na janela de
      referência também contam como 0, desde o primeiro dia com venda do histórico.
    - Só avalia um dia se já houver pelo menos MIN_HISTORICO_DIAS desde a primeira venda.
      Com menos que isso, devolve lista vazia.
    - Dia com média de referência 0 não é avaliado (evita divisão por zero).
    """
    inicio = date.fromisoformat(desde)
    fim = date.fromisoformat(ate)
    if fim <= inicio:
        return []

    vendas = receita_diaria("0000", ate)  # histórico completo até `ate`; SQL fica em metrics.py
    if not vendas:
        return []

    por_dia = {date.fromisoformat(r["dia"]): float(r["receita"]) for r in vendas}
    primeiro = min(por_dia)

    anomalias = []
    dia = inicio
    while dia < fim:
        historico = (dia - primeiro).days
        if historico >= MIN_HISTORICO_DIAS:
            janela_inicio = max(primeiro, dia - timedelta(days=JANELA_DIAS))
            dias_janela = [janela_inicio + timedelta(days=i) for i in range((dia - janela_inicio).days)]
            media = sum(por_dia.get(d, 0.0) for d in dias_janela) / len(dias_janela)
            if media > 0:
                receita = por_dia.get(dia, 0.0)
                queda = (media - receita) / media * 100
                if queda > limiar_pct:
                    anomalias.append({
                        "dia": dia.isoformat(),
                        "receita": round(receita, 2),
                        "media_28d": round(media, 2),
                        "queda_pct": round(queda, 1),
                    })
        dia += timedelta(days=1)

    if anomalias:
        logger.info("%d dia(s) com queda de receita acima de %s%% entre %s e %s",
                    len(anomalias), limiar_pct, desde, ate)
    return anomalias
