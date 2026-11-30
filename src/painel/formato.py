"""Formatação pt-BR para a tela. Nada de regra de negócio aqui."""

from datetime import date


def formatar_brl(valor: float | None) -> str:
    if valor is None:
        return "—"
    sinal = "−" if valor < 0 else ""
    inteiro, centavos = f"{abs(valor):,.2f}".split(".")
    return f"{sinal}R$ {inteiro.replace(',', '.')},{centavos}"


def formatar_brl_curto(valor: float) -> str:
    """Rótulo compacto para eixos: R$ 850, R$ 1,2 mil, R$ 3,4 mi."""
    absoluto = abs(valor)
    sinal = "−" if valor < 0 else ""
    if absoluto >= 1_000_000:
        return f"{sinal}R$ {absoluto / 1_000_000:.1f} mi".replace(".", ",")
    if absoluto >= 1_000:
        return f"{sinal}R$ {absoluto / 1_000:.1f} mil".replace(".", ",")
    return f"{sinal}R$ {absoluto:.0f}"


def formatar_inteiro(valor: float | int | None) -> str:
    return f"{int(valor or 0):,}".replace(",", ".")


def formatar_pct(valor: float | None) -> str:
    if valor is None:
        return "—"
    return f"{valor:.1f}%".replace(".", ",")


def formatar_variacao(valor: float | None) -> str:
    """Variação com sinal explícito: +12,3% / −4,0% / 0,0%."""
    if valor is None:
        return "—"
    if round(valor, 1) == 0:
        return "0,0%"
    sinal = "+" if valor > 0 else "−"
    return f"{sinal}{abs(valor):.1f}%".replace(".", ",")


def variacao_pct(atual: float | None, anterior: float | None) -> float | None:
    """Variação percentual de apresentação; None quando não há base de comparação."""
    if atual is None or not anterior:
        return None
    return (atual - anterior) / abs(anterior) * 100


def data_br(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def dia_mes(dia_iso: str) -> str:
    """'2026-10-05' -> '05/10'."""
    return f"{dia_iso[8:10]}/{dia_iso[5:7]}"
