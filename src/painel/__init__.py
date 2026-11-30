"""Painel HTML do vendedor, renderizado no servidor e sem JavaScript.

- `periodo`: query string -> intervalo inclusivo -> [desde, ate) de `src.metrics`.
- `formato`: números e datas em pt-BR.
- `grafico`: receita diária em SVG.
- `blocos`: pedaços de HTML (topo, herói, KPIs, alertas, tabelas).
- `pagina`: coleta os dados e monta a página.

Nenhuma regra de negócio mora aqui; tudo vem de `src.metrics` e `src.anomalias`.
"""

from src.painel.pagina import renderizar_erro, renderizar_pagina

__all__ = ["renderizar_erro", "renderizar_pagina"]
