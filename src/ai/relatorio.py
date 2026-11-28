"""Relatório de vendas do período.

Os números vêm de src/metrics.py; o texto é montado em Python, sem LLM. Com `--redigir`,
uma única chamada ao modelo reescreve o texto pronto, sem trocar nenhum valor.

Uso: python -m src.ai.relatorio [desde] [ate] [--redigir]
Datas em 'YYYY-MM-DD', `ate` exclusivo. Sem datas, usa todo o histórico.
"""

import argparse
import logging
from datetime import date

from src import metrics
from src.ai.cliente import cliente, modelo
from src.log import configurar_logging

logger = logging.getLogger(__name__)

TOP_N = 5
TODO_O_HISTORICO = ("0000", "9999")

PROMPT_REDACAO = """Você redige um relatório curto de vendas em português do Brasil.
Receberá um texto já calculado. Regras:
- Não invente, não recalcule e não some números; copie os valores exatamente como estão.
- Se houver um aviso sobre margem parcial, mantenha o aviso.
- No máximo 12 linhas, sem títulos em markdown."""


def _validar(desde: str, ate: str) -> None:
    if (desde, ate) == TODO_O_HISTORICO:
        return
    inicio, fim = date.fromisoformat(desde), date.fromisoformat(ate)
    if fim <= inicio:
        raise ValueError("`ate` precisa ser depois de `desde`")


def coletar(desde: str = "0000", ate: str = "9999") -> dict:
    """Reúne os números do período. Só lê o banco, via src/metrics.py."""
    _validar(desde, ate)
    dias = metrics.receita_diaria(desde, ate)
    return {
        "desde": desde,
        "ate": ate,
        "resumo": metrics.resumo(desde, ate),
        "top_produtos": metrics.top_produtos(desde, ate, TOP_N),
        "prejuizo": metrics.produtos_prejuizo(desde, ate),
        "melhor_dia": max(dias, key=lambda d: d["receita"]) if dias else None,
        "ultimo_dia": dias[-1]["dia"] if dias else None,
    }


def _brl(valor: float) -> str:
    texto = f"{valor:,.2f}"  # 1,234.56 -> 1.234,56
    return "R$ " + texto.replace(",", "_").replace(".", ",").replace("_", ".")


def _pct(valor: float | None) -> str:
    return "n/d" if valor is None else f"{valor:.1f}%".replace(".", ",")


def montar_texto(dados: dict) -> str:
    r = dados["resumo"]
    periodo = (
        "todo o histórico"
        if (dados["desde"], dados["ate"]) == TODO_O_HISTORICO
        else f"de {dados['desde']} até {dados['ate']} (sem incluir esta data)"
    )
    linhas = [f"Relatório de vendas, {periodo}."]

    if r["pedidos"] == 0:
        linhas.append("Nenhuma venda paga no período.")
        return "\n".join(linhas)

    if r["receita_com_custo"] > 0:
        margem = f"Margem: {_brl(r['margem'])} ({_pct(r['margem_pct'])} sobre a receita com custo)."
    else:
        margem = "Margem: n/d, nenhum item do período tem custo cadastrado."
    linhas += [
        f"Receita: {_brl(r['receita'])} em {r['pedidos']} pedidos e {r['unidades']} unidades.",
        f"Ticket médio: {_brl(r['ticket_medio'])}.",
        f"Taxas do ML: {_brl(r['taxas'])}. Frete: {_brl(r['frete'])}.",
        margem,
        f"Cobertura de custo: {_pct(r['cobertura_custo_pct'])} da receita.",
    ]
    if r["itens_sem_custo"] > 0:
        linhas.append(
            f"Atenção: margem parcial. Itens vendidos sem custo cadastrado: "
            f"{r['itens_sem_custo']}. Eles ficaram fora do cálculo de margem."
        )

    if dados["melhor_dia"]:
        d = dados["melhor_dia"]
        linhas.append(f"Melhor dia: {d['dia']}, com {_brl(d['receita'])}.")
    if dados["ultimo_dia"]:
        linhas.append(f"Última venda paga no banco: {dados['ultimo_dia']}.")

    if dados["top_produtos"]:
        linhas.append("Top produtos por receita:")
        for p in dados["top_produtos"]:
            margem = "sem custo" if p["margem"] is None else _brl(p["margem"])
            linhas.append(
                f"- {p['titulo']}: {p['unidades']} un., {_brl(p['receita'])}, margem {margem}"
            )

    if dados["prejuizo"]:
        linhas.append("Produtos com prejuízo (só itens com custo):")
        for p in dados["prejuizo"]:
            linhas.append(f"- {p['titulo']}: margem {_brl(p['margem'])}")

    return "\n".join(linhas)


def redigir(texto: str) -> str:
    """Uma chamada ao modelo. Ele só reescreve o texto já calculado."""
    resp = cliente().messages.create(
        model=modelo(),
        max_tokens=2000,
        system=PROMPT_REDACAO,
        output_config={"effort": "low"},
        messages=[{"role": "user", "content": texto}],
    )
    logger.info("relatorio: stop=%s in=%s out=%s",
                resp.stop_reason, resp.usage.input_tokens, resp.usage.output_tokens)
    if resp.stop_reason == "refusal":
        raise RuntimeError("o modelo recusou redigir o relatório")
    if resp.stop_reason == "max_tokens":
        raise RuntimeError("relatório cortado pelo limite de tokens")
    return "".join(b.text for b in resp.content if b.type == "text")


def gerar(desde: str = "0000", ate: str = "9999", com_ia: bool = False) -> str:
    texto = montar_texto(coletar(desde, ate))
    return redigir(texto) if com_ia else texto


def main() -> None:
    configurar_logging()
    p = argparse.ArgumentParser(description="Relatório de vendas do período.")
    p.add_argument("desde", nargs="?", default="0000")
    p.add_argument("ate", nargs="?", default="9999")
    p.add_argument("--redigir", action="store_true",
                   help="reescreve o texto com o modelo (uma chamada paga)")
    args = p.parse_args()
    print(gerar(args.desde, args.ate, com_ia=args.redigir))


if __name__ == "__main__":
    main()
