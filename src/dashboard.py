"""Fachada compatível: o painel agora mora em `src.painel`.

Mantida para `app.py` e para quem já importava `src.dashboard`.
"""

from src.painel.formato import formatar_brl, formatar_inteiro, formatar_pct
from src.painel.pagina import CSS_PATH, renderizar_erro, renderizar_pagina
from src.painel.periodo import ATALHOS_DIAS, DIAS_PADRAO, periodo_da_consulta
from src.painel.periodo import intervalo_metrics as _intervalo_metrics

__all__ = [
    "ATALHOS_DIAS",
    "CSS_PATH",
    "DIAS_PADRAO",
    "_intervalo_metrics",
    "formatar_brl",
    "formatar_inteiro",
    "formatar_pct",
    "periodo_da_consulta",
    "renderizar_erro",
    "renderizar_pagina",
]
