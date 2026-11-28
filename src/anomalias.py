"""Anomalias de receita diária por regra estatística simples.

Sem LLM, sem rede, sem escrita no banco. Os números vêm de metrics.receita_diaria().
"""

import logging
from datetime import date, timedelta

from src.metrics import receita_diaria

logger = logging.getLogger(__name__)

JANELA_DIAS = 28
MIN_DIAS_COM_VENDA = 5
LIMIAR_PADRAO_PCT = 50


def detectar_anomalias(desde: str, ate: str, limiar_pct: float = LIMIAR_PADRAO_PCT) -> list[dict]:
    """Dias de [desde, ate) cuja receita caiu mais de `limiar_pct`% contra a média dos dias com venda dos 28 dias anteriores.

    - Datas em 'YYYY-MM-DD'; `ate` é exclusivo.
    - Dia sem venda sai da comparação: não é avaliado e não entra na média como zero.
    - Só avalia um dia se houver pelo menos MIN_DIAS_COM_VENDA dias com venda na janela de
      referência. Com menos que isso, não emite alerta.
    - Média de referência 0 não é avaliada (evita divisão por zero).
    """
    inicio = date.fromisoformat(desde)
    fim = date.fromisoformat(ate)
    if fim <= inicio:
        return []

    vendas = receita_diaria("0000", ate)  # histórico completo até `ate`; SQL fica em metrics.py
    if not vendas:
        return []

    por_dia = {date.fromisoformat(r["dia"]): float(r["receita"]) for r in vendas}

    anomalias = []
    dia = inicio
    while dia < fim:
        if dia in por_dia:
            referencia = [
                por_dia[d]
                for d in (dia - timedelta(days=i) for i in range(1, JANELA_DIAS + 1))
                if d in por_dia
            ]
            if len(referencia) >= MIN_DIAS_COM_VENDA:
                media = sum(referencia) / len(referencia)
                if media > 0:
                    receita = por_dia[dia]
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
