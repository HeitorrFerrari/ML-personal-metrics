# 001 — Lucro líquido por venda e cadastro de custos

## Problema
O vendedor vê o faturamento, mas não sabe quanto sobra de cada venda nem no mês. O sistema não tem custo cadastrado para os produtos e não conta o gasto com anúncios nem outras despesas.

## Resultado esperado
- O vendedor cadastra o custo de cada produto, com data de vigência.
- Cada venda mostra receita, taxas, frete, custo e lucro da venda.
- O período mostra faturamento → lucro bruto → lucro líquido, descontando gastos com anúncios e outras despesas.
- Os dados saem em formato pronto para o front (JSON). O front fica para depois.

## Escopo
- **Dentro:** cadastro de custo idempotente (CLI e função); cadastro de despesas do período (anúncio e outras); lucro por venda e lucro do período; testes.
- **Fora (agora):** front; imposto automático; estoque; previsão; rateio de anúncio por venda (o anúncio aparece por período).

## Decisões assumidas (confirmar antes da etapa 6)
- "Preço" do produto = **custo unitário** (quanto você paga por ele). O preço de venda já vem do pedido.
- Lucro da venda = receita − taxa ML − frete rateado − custo × quantidade (mesma fórmula de `margem`).
- Lucro líquido do período = lucro bruto do período − despesas do período.
- Se faltar custo em algum item, o lucro líquido sai com aviso de cobertura parcial, não escondido.
- Anúncio: lançamento manual por período. Importação automática só se a doc oficial do ML confirmar o endpoint (etapa 5).

## Critérios de aceite
- [ ] Dado um produto, quando cadastro custo 10,00 com vigência 2026-11-01, então `listar_custos` mostra esse custo e vendas a partir de 2026-11-01 usam esse custo.
- [ ] Reexecutar o mesmo cadastro (mesmo produto, custo e vigência) não cria linha nova.
- [ ] Produto sem custo aparece como "sem custo" e seu lucro é `None`, nunca 0.
- [ ] Despesa lançada (tipo `anuncio` ou `outra`, valor > 0, data) entra no lucro líquido do período que a contém.
- [ ] Com valores conhecidos: lucro líquido = lucro bruto − despesas, e lucro por venda bate com a fórmula acima.
- [ ] Lucro líquido com custo faltando devolve `cobertura_custo_pct < 100` e aviso.
- [ ] Erro da API de anúncios (quando importação existir) não derruba a sync: warning e segue.
- [ ] Banco antigo abre com `init_db()`; tabela nova usa `CREATE TABLE IF NOT EXISTS` com índice.
- [ ] Log informa quantos registros foram lidos e gravados.
- [ ] Saída de lucro não traz `comprador_id` nem tokens.

## Dados e regras
- Já existe: `produtos`, `custos` (com `vigente_desde`), `pedidos` (`paid`), `itens_pedido`, `_linhas_cte()` e `margem` em `src/metrics.py`.
- Nova tabela `despesas`: `id`, `tipo` (`anuncio` | `outra`), `descricao`, `valor` (REAL > 0), `data` (`YYYY-MM-DD`), `criado_em`. Índice em `data`. Só INSERT; correção por nova linha.
- Período sempre `[desde, ate)`, datas em `YYYY-MM-DD`.
- SQL parametrizado (`?`). Reutilizar `_linhas_cte()`; não recalcular margem fora dele.

## Riscos e custos
- Hoje os 16 produtos estão sem custo: o lucro líquido sai parcial até o cadastro.
- Endpoint de gasto de anúncio não confirmado: não implementar sem checar a doc oficial (developers.mercadolivre.com.br). Rate limit se existir.
- Front exige API HTTP. Proposta: FastAPI em 127.0.0.1, sem `comprador_id` nem tokens. **Decisão sua** (D5) antes da etapa 6.
- Custo recorrente: nenhum LLM, nenhum serviço pago.

## Tarefas
1. [backend] Ler a doc oficial do ML sobre gasto de anúncios. Reportar se existe endpoint e quais campos. Sem chute.
2. [backend] `adicionar_custo` idempotente (não duplica mesma vigência e valor) + testes, incluindo reexecução.
3. [backend] Tabela `despesas`, `adicionar_despesa()` e `listar_despesas(desde, ate)` + testes.
4. [backend] `lucro_por_venda(desde, ate)` e `lucro_periodo(desde, ate)` em `src/metrics.py`, com cobertura de custo e aviso + testes com valores conhecidos.
5. [backend] Importação automática de anúncios, **só se** a etapa 1 confirmar o endpoint. Senão fica manual.
6. [backend] Camada para o front (FastAPI 127.0.0.1), **só após aprovação** da decisão D5.

Ordem: 1 → 2 → 3 → 4 → 5 → 6. Etapas 1 a 4 podem começar já.

## Métrica de sucesso
Em 2 a 4 semanas: 100% dos produtos vendidos com custo cadastrado, e o lucro líquido do mês bate com a conta manual do vendedor (diferença a ser combinada).
