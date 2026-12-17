# Semantic Lakehouse for AI

> Work in progress: phases 0 and 1 of 8 are done.

**Does a semantic layer make an analytics agent more accurate?** This project answers that question with a number.

It builds an end-to-end, fully open-source lakehouse for a small Brazilian swimwear e-commerce and puts two LLM
agents on top of it, with the same local model and the same questions:

- **Agent A** writes SQL directly against the tables (text-to-SQL).
- **Agent B** only picks governed metrics from a semantic layer (MetricFlow), which generates the SQL.

Both are scored against a golden set whose answers are known in advance. The main deliverable is
**agent accuracy with vs. without the semantic layer**.

## Why the agent gets it wrong

A text-to-SQL agent can write perfectly valid SQL and still return the wrong number, because the business rules
are not written in the tables. The store's data carries seven such traps, planted on purpose by the generator:

| # | Trap | How it shows up in the data | What a naive query does |
| --- | --- | --- | --- |
| 1 | Expired Pix payment | order `cancelled`, payment `expired` | counts it if it filters on the wrong status |
| 2 | Cancelled after payment | order `cancelled`, payment `refunded` | sums approved payments and misses the refund |
| 3 | Partial return | 1 item returned out of 3 | drops the whole order, or ignores the return |
| 4 | Duplicated payment | same `gateway_payment_id` twice (retried webhook) | counts revenue twice |
| 5 | Customer moved city | `customers.city` overwritten | attributes last year's revenue to the new city |
| 6 | Same person, two accounts | `Ana@x.com` and `ana@x.com ` | counts two customers, breaks repeat-purchase rate |
| 7 | Freight inside the total | `orders.total = items - discount + freight` | calls freight "revenue" |

On the current data, November 2026 net revenue is **R$ 245,068.88**. The naive `sum(total)` of non-cancelled
orders returns **R$ 259,010.39**, 5.7% too high, with no error and full confidence.

## Architecture

```
Postgres (store-db) ──Trino federation + dbt (batch)──▶ Iceberg bronze ──dbt──▶ silver / gold (star schema)
                                                                                     │
                                agent B ◀── MetricFlow (governed metrics) ◀──────────┤
                                agent A ◀── raw SQL on Trino ◀───────────────────────┘
                                RAG     ◀── store documents (policies, FAQ, product descriptions)
```

| Layer | Tool |
| --- | --- |
| Source | Postgres (`store-db`) + synthetic data generator |
| Table format / catalog | Apache Iceberg + Lakekeeper (REST catalog) |
| Storage | RustFS (S3-compatible) |
| Query engine | Trino |
| Transformation | dbt Core + dbt-trino |
| Semantic layer | MetricFlow |
| Agent | LangGraph + Ollama (local LLM) |
| Evaluation | golden set + scripted eval, LLM tracing |

Everything runs locally on a 16 GB laptop. The LLM runs on the host through Ollama, so no data leaves the machine.

## What is built so far

**Phase 0: environment.** RustFS, Lakekeeper and Trino in Docker Compose, with a smoke test that creates an
Iceberg table, updates a row and time-travels to the previous snapshot.

**Phase 1: store data and the bronze layer.**

- `store-db`: the store's OLTP schema (customers, products, variants, orders, items, payments, returns), with a
  trigger that keeps `updated_at` honest and a read-only user for the lakehouse.
- `generator/`: a deterministic day-by-day simulation of the store, with seasonality, Black Friday, Pix and card
  payments, cancellations, returns and the seven traps. `seed` builds the history; `tick` adds the next days.
  The same seed always produces identical data.
- `dbt/`: an incremental batch load from Postgres into Iceberg through Trino's PostgreSQL connector.
  - **Watermark** on `updated_at`, with a 3-day lookback for late commits.
  - **Idempotent `MERGE`** on (`id`, `updated_at`): bronze keeps every version it has seen, which is the history
    the OLTP database overwrites (a customer's old city, for example).
  - **PII minimization at the door**: name, CPF, phone and address never enter the lakehouse. The email becomes
    a salted hash of its normalized form.
  - **30 tests**: not-null, one row per version, source freshness, and a check that fails the build if a PII
    column shows up in bronze.

## Quick start

Requirements: Docker and [uv](https://docs.astral.sh/uv/).

```bash
cp .env.example .env                  # then set your own secrets
docker compose --profile core up -d --wait
uv sync
source scripts/dev-env.sh             # venv + .env for this shell
python scripts/smoke_test.py          # Trino -> Lakekeeper -> RustFS: create, update, time travel

python -m generator seed              # store history, 2025-01-01 .. 2026-11-30 (seed 42)
cd dbt && dbt build && cd ..          # first load into Iceberg bronze, with tests
python -m generator tick --days 16    # two more weeks of activity
cd dbt && dbt source freshness && dbt build   # incremental load: new versions only
```

| Service | Address |
| --- | --- |
| Trino | http://localhost:8080 (or `TRINO_PORT`) |
| Lakekeeper UI / REST catalog | http://localhost:8181 |
| RustFS console | http://localhost:9001 |
| Store database (Postgres) | localhost:5433 |

## Repository layout

```
docker-compose.yml   local stack (profile "core")
infra/               Trino catalogs and JVM config, store-db schema and users
generator/           synthetic store simulation (sim.py) and its Postgres I/O (db.py)
dbt/                 sources, bronze models, macros and tests
docs/adr/            architecture decision records
scripts/             smoke test and shell helpers
agent/, eval/        coming in phases 4 and 5
```

## Decisions

Each decision is recorded as an ADR in [`docs/adr/`](docs/adr/):

1. [Adapt the stack to a 16 GB laptop](docs/adr/0001-adapt-stack-to-16gb-mac.md)
2. [RustFS as the object store](docs/adr/0002-object-storage-rustfs.md)
3. [Batch ingestion instead of streaming, to free time for AI](docs/adr/0003-batch-ingestion-ai-focus.md)
4. [Bronze load: watermark, idempotent merge, PII minimization](docs/adr/0004-bronze-load-watermark-merge.md)

## Roadmap

- [x] Phase 0: local environment (storage, catalog, query engine)
- [x] Phase 1: store data (Postgres + generator) and batch load to Iceberg bronze
- [ ] Phase 2: silver and gold with dbt (deduplication, SCD type 2, star schema at atomic grain)
- [ ] Phase 3: semantic layer (MetricFlow)
- [ ] Phase 4: LLM fundamentals and agents A and B
- [ ] Phase 5: evaluation (golden set, error analysis, tracing)
- [ ] Phase 6: RAG over the store's documents
- [ ] Phase 7: AI in production (MCP server for the metrics, guardrails, eval in CI)

## Data and privacy

All data in this repository is synthetic. No real customer data is used or committed. The pipeline still treats
the data as if it were real (PII minimization, salted hashing, read-only access to the source), so it can run on
an anonymized copy of a real store without changes. Secrets live in `.env`, which is never committed.

## License

[MIT](LICENSE)
