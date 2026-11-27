# Recursos de ML clássico / estatística

Leia quando a tarefa é previsão, anomalia, preço ou segmentação. Comece sempre pelo método mais simples que dá para explicar ao vendedor; só suba de complexidade com ganho medido.

## Dados disponíveis

- Série diária de receita e pedidos: `metrics.receita_diaria(desde, ate)`.
- Vendas por produto: `itens_pedido` + `pedidos` (só `paid`).
- Preço próprio ao longo do tempo: `precos_proprios`.
- Preço de concorrentes por coleta: `precos_concorrentes` (ainda não há coletor automático; confira se a tabela tem dados).
- Custo por produto com vigência: `custos`.

Rode `scripts/schema_snapshot.py` para ver quantos dias e produtos existem. Com menos de ~60 dias de vendas, não prometa previsão: use médias móveis e diga a limitação.

## Ideias em ordem de valor / esforço

1. **Alerta de produto sem custo** (sem ML): `repo.listar_produtos_sem_custo()` ponderado pela receita. Margem parcial é o erro mais caro do projeto.
2. **Anomalia de vendas diárias:** compare o dia com mediana e MAD dos mesmos dias da semana nas últimas 8 semanas; marque |z robusto| > 3. Stdlib (`statistics`) basta.
3. **Queda de margem por produto:** margem do período atual vs anterior via `top_produtos`; alerte quando cair mais que X pontos e explique se foi preço, taxa, frete ou custo.
4. **Previsão de demanda por produto:** baseline sazonal ingênuo (mesma semana anterior) e média móvel; só depois Holt-Winters/ETS (`statsmodels`) se o histórico permitir. Avalie com backtest temporal (janela deslizante), nunca split aleatório. Métrica: MAE em unidades e WAPE.
5. **Posição de preço:** `metrics.posicao_preco()` dá meu preço vs menor e média dos concorrentes. Sugestão de preço = regra explícita (ex.: ficar até 3% acima do menor mantendo margem mínima). Mostre a margem resultante com o custo vigente. Elasticidade só com variação de preço suficiente no histórico.
6. **Narrativa com LLM** por cima de 2–5: o modelo recebe os números prontos e escreve o resumo (ver `llm-patterns.md`).

## Regras

- Dependência nova (pandas, numpy, statsmodels, scikit-learn) só se a stdlib não resolve; fixe a versão e avise o usuário.
- Código em `src/analise/` (ou `src/ai/` se for parte do assistente), funções puras que recebem listas/dicts e são fáceis de testar.
- Testes com séries sintéticas onde a resposta é conhecida (ex.: pico injetado deve ser detectado; série constante não gera alerta).
- Nunca treine ou avalie com dados do futuro em relação ao ponto previsto.
- Todo alerta deve dizer de onde veio o número e qual o período.
