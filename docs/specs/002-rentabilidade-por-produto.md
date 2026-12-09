# 002 — Rentabilidade por produto (página)

## Problema
O vendedor vende algumas unidades e não sabe se está lucrando. Ele não registra quanto pagou por unidade (lote), não vê quanto cada venda deixa depois de Mercado Livre e frete, e não sabe quanto o anúncio consumiu por produto. Resultado: não consegue decidir preço, se deve pausar ADS ou se vale vender em kit.

Caso real (conversa do usuário): 5 vendas de R$ 25, custo de R$ 16, ADS de R$ 114. Ele não consegue responder "estou no lucro ou no prejuízo?" sem fazer a conta na mão.

## Resultado esperado
Uma página **Rentabilidade por produto** que responde, sem conta manual:
1. Quanto sobra de cada venda, depois de custo, tarifa e frete.
2. Quanto sobra do produto, depois de também descontar o ADS.
3. Quanto de ADS o produto aguenta antes de dar prejuízo (ACOS máximo e ponto de equilíbrio em vendas).
4. Quanto estoque ainda tem e quanto dinheiro está parado nele.
5. Simulação de preço e de kit (2 ou 3 unidades por anúncio) com lucro por pedido.

## Escopo
- **Dentro (esta spec):** cadastro de lotes de compra; mapeamento anúncio → produto e unidades por venda; cálculo de rentabilidade por produto e por venda; ADS por produto quando a API der o dado, senão lançamento manual; simulador de preço e kit (cálculo, sem página ainda); dados prontos para a página.
- **Fora (agora):** front (página em si); IA ou texto gerado por LLM; coleta de concorrentes; previsão de vendas; ajuste automático de preço.
- **Depende de decisão sua:** servir a página por HTTP (ver D5 abaixo). Sem isso, a parte de dados sai, mas a página só existe como relatório no terminal.

## Critérios de aceite
- [ ] Dado um lote de 70 unidades a R$ 16,00 cadastrado, quando consulto o produto, então estoque = 70 − vendidas e custo médio = R$ 16,00.
- [ ] Dado dois lotes (10 a R$ 16 e 10 a R$ 20), quando vendo 15 unidades, então o custo médio ponderado usado nas vendas é o do lote misturado, e o resultado é reproduzível (mesma entrada, mesmo número).
- [ ] Dada uma venda de 1 unidade a R$ 49,90 com tarifa R$ 5,74 e frete R$ 13,85 e custo R$ 16,00, então lucro bruto da venda = R$ 14,31 (sem ADS).
- [ ] Dada uma venda de kit com 2 unidades (`unidades_por_venda = 2`), então o custo do pedido = 2 × custo unitário, e o frete é o do pedido (uma vez).
- [ ] Dado ADS de R$ 114,44 atribuído ao produto e lucro bruto de R$ 9,00 por unidade, então o ponto de equilíbrio é 13 vendas (114,44 / 9 = 12,7, arredondado para cima) e o ACOS máximo é lucro bruto ÷ preço.
- [ ] Produto sem lote de compra aparece como "sem custo" e lucro = `None`, nunca 0.
- [ ] Simulador: para preços e unidades por venda informados, devolve lucro por pedido antes e depois de ADS por pedido, sem gravar no banco.
- [ ] Reexecutar qualquer importação não duplica lote, nem venda, nem despesa.
- [ ] Banco atual abre com `init_db()` sem erro.
- [ ] Saída não traz `comprador_id`, tokens nem dados de comprador.
- [ ] Testes com `BancoTemporario` e `unittest.mock.patch`, sem rede.

## Dados e regras
**Já existe:** `produtos`, `custos`, `pedidos` (`paid`), `itens_pedido` (`taxa_ml`, `preco_unitario`, `quantidade`), `pedidos.frete_vendedor`, `despesas` (spec 001), `_linhas_cte()` e `margem` em `src/metrics.py`.

**Novo (proposta):**
- Tabela `compras` (lotes): `id`, `produto_id`, `data`, `quantidade` (> 0), `custo_unitario` (≥ 0), `criado_em`. Só INSERT; correção por nova linha. Índice em `(produto_id, data)`.
- Tabela `anuncios_produto` (mapeamento): `item_id` (MLB), `produto_id`, `unidades_por_venda` (padrão 1; kit 2 ou 3). Upsert.
- Coluna `despesas.produto_id` (nullable, COLUNAS_ADICIONADAS). ADS sem produto continua no total.

**Regras:**
- Recebido por venda = preço pago pelo comprador − tarifa ML − frete do vendedor. Vem do pedido, nunca digitado.
- Custo da venda = custo médio ponderado do estoque no momento da venda (proposta; a alternativa é FIFO, ver pergunta 3).
- Lucro bruto da venda = recebido − custo × unidades (já é a fórmula de `margem`; reutilizar).
- Lucro após ADS por produto = Σ lucro bruto − ADS atribuído ao produto no período.
- ACOS = ADS ÷ receita atribuída. ACOS máximo = lucro bruto por unidade ÷ preço.
- Ponto de equilíbrio em vendas = ADS do período ÷ lucro bruto por unidade (arredondar para cima).
- Período `[desde, ate)`, `YYYY-MM-DD`. SQL parametrizado. Escrita com `with conn:`.

## Riscos e custos
- **ADS por produto:** a API de anúncios (spec 001, etapa 1) dá custo por campanha. Se uma campanha tiver mais de um produto, o rateio vira estimativa. Hoje o valor por campanha não está confirmado na doc: não chutar parser. Plano B: lançamento manual de ADS por produto.
- **Dados sujos no chat do usuário:** a conversa mistura preço de R$ 25, R$ 25,90 e R$ 49,90, e o ROAS informado não bate com as 5 vendas. O sistema usa só pedidos reais; qualquer número digitado é conferido contra eles.
- **Concorrentes citados na conversa:** vários links são de Shopee, Allegro, Ceneo, Walmart e ERLI, não do Mercado Livre. Não entram como comparação de preço nesta spec.
- **Frete:** R$ 13,85 por pedido vem de um print, não de API. A spec usa `frete_vendedor` do pedido. Se o frete por kit for diferente, o sistema tem que mostrar o valor real.
- Custo recorrente: nenhum LLM, nenhum serviço pago.

## Decisões em aberto (perguntas ao usuário)
- **D5 — Página HTTP:** aprova FastAPI em `127.0.0.1` para servir a página? Ou começamos só com relatório no terminal (`python -m src.rentabilidade`)?
- **Pergunta 1 — ADS por produto:** quer o gasto de ADS separado por produto (depende da API, senão lançamento manual) ou só o total da conta?
- **Pergunta 2 — Kits:** kit é um anúncio que vende 2 ou 3 unidades do mesmo produto? Ou kits misturam produtos diferentes?
- **Pergunta 3 — Custo:** usar custo médio ponderado do estoque (proposta) ou FIFO? O frete pago na compra entra no custo?
- **Pergunta 4 — Preço:** qual é o preço atual do anúncio e o líquido que você recebe? A conversa tem R$ 25, R$ 25,90 e R$ 49,90. O sistema vai usar o preço dos pedidos, então preciso que você confirme qual é o certo para a comparação.

## Tarefas
1. [backend] Migração e modelo: tabelas `compras` e `anuncios_produto`, coluna `despesas.produto_id` (COLUNAS_ADICIONADAS). Testes de idempotência e de banco antigo. **Pode começar já.**
2. [backend] `adicionar_compra`, `listar_compras`, `estoque_produto` (quantidade, custo médio, vendidas). Testes com valores conhecidos (cenário de 70 unidades a R$ 16).
3. [backend] `mapear_anuncio(item_id, produto_id, unidades_por_venda)` com upsert. Ajuste na leitura de pedidos para aplicar `unidades_por_venda`. Testes de kit.
4. [backend] `rentabilidade_produto(desde, ate)` e `rentabilidade_venda(desde, ate)` em `src/metrics.py`, reutilizando `_linhas_cte()`. Inclui ACOS máximo, ponto de equilíbrio e aviso de cobertura de custo.
5. [backend] Simulador `simular_preco(produto_id, preco, unidades_por_venda, ads_por_pedido)` puro (sem banco). Testes com os números da conversa usados como exemplo (R$ 49,90 → R$ 14,31; kit de 2 → R$ 33,71).
6. [backend] ADS por produto: rateio ou lançamento manual, conforme a pergunta 1. Só depois da resposta.
7. [backend] Página/API HTTP. **Só após aprovação do D5.** Sem exposição de `comprador_id` ou tokens.

Ordem: 1 → 2 → 3 → 4 → 5 → 6 → 7. Tarefa 1 e 2 não dependem de nenhuma pergunta.

## Métrica de sucesso
Em 2 a 4 semanas:
- 100% dos produtos vendidos com lote cadastrado.
- Usuário consegue responder "estou no lucro neste produto?" sem calculadora, em até 10 segundos na página.
- Lucro após ADS calculado pelo sistema bate com a conta manual do usuário em um período combinado (diferença aceita: a combinar).
