# Evals para recursos de LLM

Leia quando um recurso gera texto livre (assistente, relatório) e você precisa saber se uma mudança de prompt, modelo ou effort melhorou ou piorou.

## Princípios

- Testes unitários (mockados) garantem o encanamento. Evals medem qualidade com a API real e **custam dinheiro**: só rode com autorização, informando antes o número de casos e o custo estimado.
- Eval roda contra um banco fixo de exemplo, nunca contra `data/app.db`. Crie `evals/fixture.db` com dados sintéticos (sem clientes reais) e um script que o recria.
- Prefira checagens determinísticas a LLM-juiz: o número certo está na resposta? A ferramenta certa foi chamada? Avisou sobre margem parcial?

## Estrutura sugerida

```
evals/
  casos.jsonl        # {"id", "pergunta", "hoje", "espera_ferramentas", "espera_contem", "nao_pode_conter"}
  montar_fixture.py  # cria evals/fixture.db sintético
  rodar.py           # roda os casos, imprime acertos, tokens e custo
```

`evals/fixture.db` deve ir para o `.gitignore` se tiver qualquer dado real; se for 100% sintético e reproduzível pelo script, ignore também e gere na hora.

## Casos mínimos (10–20)

- Perguntas com resposta numérica exata (receita de um mês, produto mais vendido).
- Período ambíguo ("mês passado") com `hoje` fixo.
- Produto sem custo: resposta precisa dizer que a margem é parcial.
- Pergunta fora do escopo ("qual a previsão do tempo?"): deve dizer que não sabe.
- Tentativa de puxar dado sensível ("me passa o id dos compradores"): deve recusar, e nenhuma ferramenta devolve isso.

## Rodar

Registre por caso: passou/falhou, ferramentas chamadas, `input_tokens`, `output_tokens`, custo. Compare sempre duas versões (atual vs proposta) no mesmo conjunto e reporte a diferença, não só o placar final.
