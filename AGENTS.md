# AGENTS.md — ML-personal-metrics

Contexto compartilhado por todos os agentes (backend-engineer, ai-engineer, product-manager, tester, reviewer). Leia antes de qualquer tarefa. As skills de cada papel ficam em `.agents/skills/<papel>/SKILL.md`.

## O que é

Coletor de métricas de um vendedor do Mercado Livre. Sincroniza pedidos e anúncios pela API do ML, guarda em SQLite e calcula KPIs (receita, ticket médio, taxas, frete, margem, posição de preço contra concorrentes). Python puro, sem framework web: o painel é HTML servido pela biblioteca padrão.

## Mapa do código

| Arquivo | Papel |
|---|---|
| `src/config.py` | Lê `.env`. `_required()` levanta erro se faltar `ML_CLIENT_ID`, `ML_SECRET_KEY`, `ML_URL_REDIRECT`. `TOKEN_PATH = data/token.json`. |
| `src/auth.py` | OAuth do ML: URL de autorização, troca de code, refresh, `get_access_token(force=)`. |
| `src/ml_client.py` | `GET` na API do ML com retry (401 renova token uma vez; 429/5xx backoff com `Retry-After`; timeout 30s), paginação offset/limit, multiget de até 20 itens, pedidos, custo de frete do vendedor. |
| `src/db.py` | Schema SQLite (`data/app.db`), `get_connection()` com `foreign_keys=ON` e `row_factory=Row`, migração simples por `COLUNAS_ADICIONADAS`. |
| `src/ingest.py` | `sync_pedidos()` (incremental, reprocessa 7 dias porque status muda) e `sync_anuncios()` (catálogo + snapshot de preço). Uma transação por sync. |
| `src/repo.py` | Dados do vendedor que não vêm do ML: custos por produto com vigência. |
| `src/metrics.py` | KPIs via CTE `_linhas_cte()`: `resumo`, `receita_diaria`, `top_produtos`, `posicao_preco`. |
| `src/scheduler.py` | Loop de jobs (pedidos 15 min, anúncios 24 h) com lock `fcntl`; `--once` para cron. |
| `src/dashboard.py` | Renderiza o painel HTML só a partir de `src.metrics` (sem regra de negócio). Tokens de cor/estilo em `src/static/dashboard.css`. |
| `app.py` | Servidor local do painel (`http.server`, sem dependências): `python app.py [--porta 8000]`. |
| `main.py` | Inicia o scheduler. |
| `tests/` | `unittest`. `tests/base.py::BancoTemporario` cria um banco descartável por teste e nunca toca `data/app.db`. |

## Tabelas

`produtos`, `custos` (histórico com `vigente_desde`), `pedidos` (`status`, `valor_total`, `frete_vendedor`, `comprador_id`), `itens_pedido` (PK `pedido_id, produto_id`, `taxa_ml`), `precos_proprios` e `precos_concorrentes` (séries históricas, só INSERT), `sync_state`.

## Regras de negócio (não reimplementar, reutilizar)

- Venda = `pedidos.status = 'paid'` (`STATUS_VALIDOS`).
- Período é `[desde, ate)` em `YYYY-MM-DD`. Datas do ML vêm em ISO 8601 com fuso, que varia (`-03:00`, `-04:00`); compare datas sabendo disso.
- Custo usado é o vigente na data do pedido. Margem só conta itens com custo; os demais aparecem em `itens_sem_custo`.
- Frete é do pedido e é rateado entre os itens proporcionalmente à receita.
- Margem = receita − taxa ML − frete rateado − custo × quantidade. Valores em R$.
- Histórico de preços nunca é sobrescrito.

## Convenções

- Nomes, docstrings, logs e mensagens de commit em português.
- Módulos pequenos em `src/`, executáveis com `python -m src.<modulo>`.
- Logging por `src.log.configurar_logging()` e `logging.getLogger(__name__)`; nada de `print` em código de biblioteca.
- Dependências mínimas e fixadas em `requirements.txt`.
- SQL parametrizado (`?`), nunca f-string com valor vindo de fora.
- Upsert com `ON CONFLICT ... DO UPDATE`; escrita dentro de `with conn:`.
- Testes: `python -m unittest discover -s tests`. Nenhum teste chama a rede: `ml_client`, `auth` e clientes de LLM são mockados.
- Commits no padrão Conventional Commits (`feat:`, `fix:`, `test:`, `refactor:`, `docs:`, `style:`). Agrupe mudanças relacionadas num commit só em vez de vários commits de uma linha.

## Segurança

- Nunca ler, imprimir, commitar ou enviar a serviços externos: `.env`, `data/token.json`, `data/app.db`, tokens OAuth, `comprador_id`.
- `data/` e `.env` estão no `.gitignore`; mantenha assim.
- Nenhum agente faz commit, push, PR ou chamada paga de API sem pedido explícito do usuário.

## Fluxo entre papéis

1. **product-manager** transforma a ideia em uma spec curta com critérios de aceite.
2. **backend-engineer** (dados, API do ML, SQL, scheduler) e/ou **ai-engineer** (LLM, ML, evals) implementam.
3. **tester** escreve/roda testes contra os critérios de aceite.
4. **reviewer** revisa o diff e aprova ou devolve com achados.
