# Backlog — margem confiável e alertas diários

Base: AGENTS.md, código atual e contagens das tabelas (16 produtos sem custo, `custos` e `precos_concorrentes` vazias). Cada item é pequeno, tem dono e critério de aceite. Todos os testes usam `BancoTemporario` e `unittest.mock.patch`, sem rede.

Comando de testes: `.venv/bin/python -m unittest discover -s tests` (o Python do sistema não tem `requests`).

## Ordem de execução

| Ordem | Id | Dono | Item | Arquivos que pode tocar |
|---|---|---|---|---|
| 1 | B1 | backend | Erro de frete não derruba a sync | `src/ingest.py`, `tests/test_ingest.py` |
| 2 | B2 | backend | Buscar frete só quando falta ou o status mudou; marcar frete pendente | `src/ingest.py`, `src/db.py`, `tests/test_ingest.py` |
| 3 | B3 | backend | `resumo()` mostra receita sem custo e cobertura % | `src/metrics.py`, `tests/test_metrics.py` |
| 4 | B4 | backend | Função `produtos_prejuizo()` (margem < 0, só itens com custo) | `src/metrics.py`, `tests/test_metrics.py` |
| 5 | B5 | backend | Diagnóstico somente leitura: `sync_state`, última venda, coleta de concorrentes | nenhum arquivo; relatório no chat |
| 6 | A1 | ai-engineer | Anomalia de receita por regra estatística simples, sem LLM | `src/anomalias.py` (novo), `tests/test_anomalias.py` (novo) |

Os itens do backend (1–4) e o item da IA (6) não tocam os mesmos arquivos. O item 5 não altera código.

## B1 — Erro de frete não derruba a sync (backend)

Problema: `_salvar_frete` captura só `RuntimeError`. Timeout ou erro de conexão aborta a transação inteira, e isso viola a regra "falha em dado acessório não derruba a sync".

Critérios de aceite:
- [ ] Dado que `/shipments/{id}/costs` levanta `requests.RequestException`, quando a sync de pedidos roda, então ela grava os pedidos, loga `warning` e termina sem erro.
- [ ] Reexecução com o mesmo cenário produz o mesmo estado (idempotência).
- [ ] Caminho feliz com frete continua gravando `frete_vendedor`.

## B2 — Frete sob demanda e pendência explícita (backend)

Problema: `_salvar_frete` chama `/shipments/{id}/costs` para todo pedido da janela de 7 dias a cada 15 min. Além disso, um frete que falhou fica zerado para sempre, e a margem sai superestimada sem aviso.

Critérios de aceite:
- [ ] Pedido com frete já gravado e status sem mudança não gera chamada de frete.
- [ ] Pedido novo ou com status mudado gera uma chamada de frete.
- [ ] Frete que falhou fica com `frete_pendente = 1` (coluna nova com DEFAULT em `COLUNAS_ADICIONADAS`) e é tentado de novo na próxima sync.
- [ ] Banco antigo abre com `init_db()` sem erro.
- [ ] Log informa quantos pedidos sincronizaram e quantos fretes ficaram pendentes.

## B3 — Cobertura de custo no resumo (backend)

Problema: `margem_pct` é calculada só sobre a receita com custo. Sem mostrar a cobertura, o número parece total.

Critérios de aceite:
- [ ] `resumo()` devolve `receita_sem_custo` e `cobertura_custo_pct` (receita com custo / receita total, ou `None` sem receita).
- [ ] Período sem vendas devolve cobertura `None`, sem divisão por zero.
- [ ] Usa `_linhas_cte()`; SQL parametrizado.

## B4 — Produtos com prejuízo (backend)

Problema: o vendedor quer ver todo dia quais produtos dão prejuízo. Hoje `top_produtos()` calcula margem, mas ninguém filtra.

Critérios de aceite:
- [ ] `produtos_prejuizo(desde, ate)` devolve produtos com margem < 0, só com itens que têm custo, ordenados do pior para o melhor.
- [ ] Produto sem custo não aparece na lista.
- [ ] Lista vazia quando não há custo cadastrado (não é erro).
- [ ] Reutiliza `_linhas_cte()`; nenhum cálculo novo de margem fora do CTE.

## B5 — Diagnóstico somente leitura (backend)

Problema: o último pedido `paid` é de 2026-09-29, mas hoje é 2026-11-28. Pode não ter havido vendas, ou a sync parou. `precos_concorrentes` está vazia e nenhum job grava nela.

Entregável (relatório no chat, sem alterar código nem o banco):
- [ ] Conteúdo de `sync_state` e a data da última sync bem-sucedida.
- [ ] Se a sync de pedidos parou, por qual motivo provável (sem mostrar tokens nem `comprador_id`).
- [ ] Confirmação de que nenhum job atual grava em `precos_concorrentes`.
- [ ] Não rode `python -m src.ingest` sem aprovação do PM.

## A1 — Anomalia de receita (ai-engineer)

Problema: queda forte de receita diária passa despercebida. Não há LLM, porque é uma regra estatística.

Regra: para cada dia, comparar a receita com a média dos 28 dias anteriores. Sinalizar se a queda for maior que X% (X fixo, padrão 50%). Com poucos dados, não sinalizar.

Critérios de aceite:
- [ ] `detectar_anomalias(desde, ate, limiar_pct=50)` usa `receita_diaria()` e devolve lista de `{dia, receita, media_28d, queda_pct}`.
- [ ] Menos de 7 dias de histórico anterior devolve lista vazia, sem erro.
- [ ] Dia sem venda conta como receita 0 apenas se estiver dentro do período consultado.
- [ ] Sem LLM, sem rede, sem escrita no banco.
- [ ] Testes: caso com queda, caso sem queda, caso com pouco histórico.

## Bloqueados (não começar sem decisão ou dado seu)

| Id | Item | Por que está parado |
|---|---|---|
| D1 | Cadastrar custo dos 16 produtos | Precisa de você: custo e data de vigência (data real ou custo atual para todo o histórico). |
| D2 | Devolução parcial (`partially_refunded`) | Precisa de decisão de negócio: conta como venda? O valor devolvido não está no schema. |
| D3 | Relatório em texto com LLM (IA) | Custo recorrente por chamada. Só depois da sua aprovação e de medir o custo por execução. |
| D4 | Coleta de preço da concorrência | Depende do B5 e de confirmar o endpoint na doc oficial. Precisa de job próprio com intervalo que respeite o rate limit. |
| D5 | API HTTP (FastAPI) | Você decide se precisa de consulta interativa. O caso diário cabe no relatório do scheduler. |
| D6 | Custos extras (embalagem, imposto) | Você decide se entram na margem. |
