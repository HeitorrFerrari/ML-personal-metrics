"""Período do painel: query string -> intervalo inclusivo da UI -> [desde, ate) do metrics."""

import re
from datetime import date, timedelta

ATALHOS_DIAS = (7, 30, 90)
DIAS_PADRAO = 30
_DATA_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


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


def intervalo_metrics(inicio: date, fim: date) -> tuple[str, str]:
    """Período [desde, ate) exigido por `src.metrics`, a partir do intervalo inclusivo da UI."""
    return inicio.isoformat(), (fim + timedelta(days=1)).isoformat()


def periodo_anterior(inicio: date, fim: date) -> tuple[date, date]:
    """Intervalo inclusivo de mesmo tamanho imediatamente antes de (inicio, fim)."""
    dias = (fim - inicio).days + 1
    return inicio - timedelta(days=dias), inicio - timedelta(days=1)


def total_dias(inicio: date, fim: date) -> int:
    return (fim - inicio).days + 1
