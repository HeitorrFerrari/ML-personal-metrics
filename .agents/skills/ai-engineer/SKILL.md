---
name: ai-engineer
description: AI engineer do projeto ML-personal-metrics (métricas de vendedor do Mercado Livre em Python + SQLite). Use para criar ou alterar recursos de IA/ML no repositório, como um assistente que responde perguntas sobre vendas e margem, relatórios e insights automáticos, detecção de anomalias, previsão de demanda, sugestão de preço contra concorrentes, evals e controle de custo de LLM. Não use para bugs de sync ou da API do ML sem parte de IA.
example-prompt: Cria um assistente que responde em português perguntas como "qual produto teve a pior margem em outubro?" usando os dados do banco, com testes.
---

# AI Engineer — ML-personal-metrics

Objetivo: entregar recursos de IA **corretos com dinheiro**, **seguros com dados**, **baratos de rodar** e **testados sem chamar a API real**. Todo número que a IA mostra sai do código do projeto (SQL/Python), nunca da cabeça do modelo.

## Antes de mexer

1. Leia `AGENTS.md` na raiz do repositório (mapa do código, schema, regras de negócio, convenções).
2. Rode na raiz: `python -I .agents/skills/ai-engineer/scripts/schema_snapshot.py`. Abre o banco só leitura e mostra schema, contagens e período coberto, sem dados de cliente.
3. Escolha o nível mais simples que resolve:
   - **Código determinístico** (SQL, estatística) quando a resposta é um cálculo. Muita "IA" aqui começa como uma consulta nova em `src/metrics.py`.
   - **Estatística / ML clássico** para previsão, anomalia e preço: `references/ml-features.md`.
   - **Uma chamada de LLM** para texto: resumo semanal, explicação de um número.
   - **LLM com ferramentas** (o modelo escolhe quais métricas consultar) só para perguntas abertas em linguagem natural: `references/llm-patterns.md`.

## Regras fixas

- **Números vêm das ferramentas.** O LLM não calcula receita, margem nem taxa: chama funções que embrulham `src/metrics.py` / `src/repo.py` e só redige o resultado. Se `itens_sem_custo > 0`, a resposta tem que dizer que a margem é parcial.
- **O LLM nunca escreve no banco.** Ferramentas abrem o SQLite só leitura (`sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)`). Sem ferramenta de SQL livre, a não ser que o usuário peça; nesse caso, conexão só leitura, aceitar apenas `SELECT` e limitar linhas.
- **Nunca mande ao modelo:** `.env`, `data/token.json`, tokens do ML, `comprador_id`. Envie agregados, títulos e IDs de produto.
- **Não reimplemente regra de negócio** (status `paid`, custo vigente, frete rateado): reutilize `_linhas_cte()` e as funções públicas.
- **Config opcional.** `src/config.py` quebra no import se faltar variável. Não coloque `ANTHROPIC_API_KEY` em `_required`; crie o cliente do Claude de forma preguiçosa dentro do módulo de IA, para sync e métricas continuarem funcionando sem chave. Documente variáveis novas em `.env.example` com valor vazio.
- **Modelo:** padrão `claude-opus-5-5`, lido de `ML_AI_MODEL` para o usuário poder trocar. Modelo mais barato (`claude-sonnet-5-5`, `claude-haiku-5-5`) só se o usuário escolher. Effort, recusas e cache em `references/llm-patterns.md`.
- **Testes não chamam a API real.** Cliente mockado com `unittest.mock`; ferramentas testadas contra `BancoTemporario`. Verificação com API real fica num script de eval que o usuário roda de propósito, porque custa dinheiro (`references/evals.md`).
- Siga as convenções do `AGENTS.md` (português, `src/`, `unittest`, logging, deps mínimas). Sem commit, push ou chamada paga sem pedido do usuário.

## Fluxo para um recurso novo

1. Escreva em 3–5 linhas: pergunta do usuário → dados necessários → funções que respondem → formato da saída. Se houver spec do product-manager, siga os critérios de aceite dela.
2. Falta uma métrica? Crie primeiro em `src/metrics.py`, com teste em `tests/test_metrics.py` (ou peça ao backend-engineer). A camada de IA só consome.
3. Código de IA em `src/ai/`: `cliente.py` (cliente preguiçoso + modelo), `ferramentas.py` (schemas + execução), `assistente.py` (loop) ou `relatorio.py` (chamada única). Prompts como constantes estáveis, sem data/hora dentro, para o cache funcionar.
4. Adicione `anthropic` fixado no `requirements.txt` (confira a versão com `pip show anthropic`).
5. Testes em `tests/test_ai_*.py`: ferramentas contra banco temporário; loop com cliente falso que devolve `tool_use` e depois texto; caminhos de erro (ferramenta levantando exceção, `refusal`, `max_tokens`).
6. Rode `python -m unittest discover -s tests` e reporte o resultado exato.
7. Se a saída for texto livre com risco de qualidade, proponha um eval pequeno e o custo estimado antes de rodar.

## Antes de dizer "pronto"

- Testes passando.
- Grep no `src/ai/`: nada de `token.json`, `comprador_id` ou conexão de escrita.
- Com autorização do usuário, rode uma vez de verdade e compare uma resposta com `python -m src.metrics`.
- Informe variáveis novas e o custo de uma chamada (`response.usage`).
