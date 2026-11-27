# Padrões de LLM (Claude, SDK Python `anthropic`)

Leia quando o recurso usa LLM. Confira a documentação oficial se algo aqui divergir do SDK instalado; não adivinhe nomes de função.

## Cliente preguiçoso (`src/ai/cliente.py`)

```python
import os
from functools import lru_cache

import anthropic

MODELO = os.getenv("ML_AI_MODEL", "claude-opus-5-5")


@lru_cache(maxsize=1)
def cliente() -> anthropic.Anthropic:
    # Lê ANTHROPIC_API_KEY (ou perfil do `ant auth login`) só quando a IA é usada.
    return anthropic.Anthropic()
```

`.env.example` ganha `ANTHROPIC_API_KEY=` e `ML_AI_MODEL=`. Nunca coloque essas em `_required`.

## Parâmetros que importam nos modelos atuais

- Effort em `output_config={"effort": "low" | "medium" | "high" | "xhigh" | "max"}`. No `claude-opus-5-5` o padrão é `medium`; defina explicitamente. Resumo/relatório: `low` ou `medium`. Perguntas analíticas com várias ferramentas: `medium` ou `high`.
- Thinking é sempre ligado no Opus 5.5: não mande `thinking={"type": "disabled"}` nem `budget_tokens` (erro 400). Não mande `temperature`/`top_p`/`top_k`.
- Sem prefill de mensagem do assistente. Para JSON, use structured outputs.
- `tool_choice` forçado (`any`/`tool`) dá 400 no Opus 5.5 e Sonnet 5.5: use `auto` e diga no prompt qual ferramenta usar.
- `max_tokens`: ~16000 sem streaming. Para saídas longas, use `client.messages.stream(...)` e `.get_final_message()`.
- Sempre cheque `stop_reason` antes de ler o conteúdo: `refusal`, `max_tokens`, `tool_use`, `end_turn`.
- Recusa: com `claude-opus-5-5`, ative fallback do servidor por padrão: `client.beta.messages.create(..., betas=["server-side-fallback-2026-07-01"], fallbacks="default")`. Avise o usuário que está ligado.

## Ferramentas sobre as métricas (`src/ai/ferramentas.py`)

Uma ferramenta por função de `src/metrics.py`/`src/repo.py`, com descrição em português dizendo o que devolve e em que unidade. `strict: True` + `additionalProperties: False`.

```python
from src import metrics, repo

FERRAMENTAS = [
    {
        "name": "resumo_periodo",
        "description": "KPIs de vendas pagas no período [desde, ate): receita, pedidos, unidades, taxas, frete, margem (R$), margem_pct e itens_sem_custo.",
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "desde": {"type": "string", "description": "Data inicial inclusiva, YYYY-MM-DD"},
                "ate": {"type": "string", "description": "Data final exclusiva, YYYY-MM-DD"},
            },
            "required": ["desde", "ate"],
            "additionalProperties": False,
        },
    },
    # top_produtos, receita_diaria, posicao_preco, produtos_sem_custo ...
]

EXECUTORES = {
    "resumo_periodo": lambda a: metrics.resumo(a["desde"], a["ate"]),
}


def executar(nome: str, entrada: dict):
    if nome not in EXECUTORES:
        raise ValueError(f"ferramenta desconhecida: {nome}")
    return EXECUTORES[nome](entrada)
```

Valide datas com `date.fromisoformat` antes de consultar. Se as funções de métricas passarem a aceitar conexão, use conexão só leitura.

## Loop do assistente (`src/ai/assistente.py`)

```python
import json
import logging

from src.ai.cliente import MODELO, cliente
from src.ai.ferramentas import FERRAMENTAS, executar

log = logging.getLogger(__name__)
MAX_VOLTAS = 8

SISTEMA = """Você é o analista de vendas de um vendedor do Mercado Livre.
Responda em português, em poucas linhas, com valores em R$.
Todo número deve vir de uma ferramenta; nunca estime nem calcule de cabeça.
Se itens_sem_custo > 0, diga que a margem considera só produtos com custo cadastrado.
Se a pergunta não puder ser respondida com as ferramentas, diga isso."""


def perguntar(pergunta: str, hoje: str) -> str:
    # data entra na mensagem do usuário, não no sistema, para não quebrar o cache
    mensagens = [{"role": "user", "content": f"Hoje é {hoje}.\n\n{pergunta}"}]
    for _ in range(MAX_VOLTAS):
        resp = cliente().messages.create(
            model=MODELO,
            max_tokens=16000,
            system=[{"type": "text", "text": SISTEMA, "cache_control": {"type": "ephemeral"}}],
            tools=FERRAMENTAS,
            output_config={"effort": "medium"},
            messages=mensagens,
        )
        log.info("ia: stop=%s in=%s out=%s", resp.stop_reason,
                 resp.usage.input_tokens, resp.usage.output_tokens)
        if resp.stop_reason == "refusal":
            return "O modelo recusou a pergunta."
        mensagens.append({"role": "assistant", "content": resp.content})
        if resp.stop_reason != "tool_use":
            return "".join(b.text for b in resp.content if b.type == "text")

        resultados = []
        for bloco in resp.content:
            if bloco.type != "tool_use":
                continue
            try:
                saida = executar(bloco.name, bloco.input)
                resultados.append({"type": "tool_result", "tool_use_id": bloco.id,
                                   "content": json.dumps(saida, ensure_ascii=False, default=str)})
            except Exception as e:  # erro volta para o modelo, não derruba o loop
                resultados.append({"type": "tool_result", "tool_use_id": bloco.id,
                                   "content": str(e), "is_error": True})
        # todos os resultados numa única mensagem
        mensagens.append({"role": "user", "content": resultados})
    raise RuntimeError(f"assistente passou de {MAX_VOLTAS} voltas")
```

## Saída estruturada (relatórios, classificação)

```python
resp = cliente().messages.create(
    model=MODELO,
    max_tokens=4000,
    output_config={
        "effort": "low",
        "format": {"type": "json_schema", "schema": {
            "type": "object",
            "properties": {
                "destaques": {"type": "array", "items": {"type": "string"}},
                "alertas": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["destaques", "alertas"],
            "additionalProperties": False,
        }},
    },
    messages=[{"role": "user", "content": json.dumps(dados_agregados, ensure_ascii=False)}],
)
```

Passe ao modelo os números já calculados e peça só interpretação.

## Custo

- Cache: sistema e ferramentas estáveis, nada variável antes do ponto de cache. Confira `usage.cache_read_input_tokens`.
- Relatórios em lote que não têm pressa: Message Batches (50% mais barato).
- Registre `usage` em log em toda chamada. Para mostrar ao usuário: Opus 5.5 custa US$ 4 / 1M tokens de entrada e US$ 20 / 1M de saída.

## Erros

O SDK já repete 429/5xx (2 tentativas). Trate em cadeia, do mais específico ao mais geral: `anthropic.RateLimitError` → `anthropic.APIStatusError` → `anthropic.APIConnectionError`. Logue `resp._request_id` em falhas.

## Testando o loop sem rede

```python
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, patch

def _resp(stop, blocos):
    return NS(stop_reason=stop, content=blocos,
              usage=NS(input_tokens=1, output_tokens=1))

falso = MagicMock()
falso.messages.create.side_effect = [
    _resp("tool_use", [NS(type="tool_use", id="t1", name="resumo_periodo",
                          input={"desde": "2026-10-01", "ate": "2026-11-01"})]),
    _resp("end_turn", [NS(type="text", text="Receita de R$ 100,00")]),
]
with patch("src.ai.assistente.cliente", return_value=falso):
    ...
```

Verifique que a segunda chamada recebeu um `tool_result` com o JSON da métrica.
