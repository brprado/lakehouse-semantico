# Semantic Lakehouse for AI (open source)

> Work in progress. Study project: does a semantic layer make an analytics agent more accurate?

An end-to-end, fully open-source lakehouse for a small e-commerce store, built to be consumed by AI: the store's
Postgres data is loaded into Apache Iceberg, modeled with dbt on Trino, exposed as governed metrics by MetricFlow,
and used by a LangGraph agent on a local LLM, alongside RAG over the store's documents.

The main deliverable is a number: **agent accuracy with vs. without the semantic layer**, same model, same questions.

## Architecture

```
Postgres (store) ──Trino federation + dbt (batch)──▶ Iceberg bronze ──dbt──▶ silver / gold (star schema)
                                                                                  │
                             agent B ◀── MetricFlow (governed metrics) ◀──────────┤
                             agent A ◀── raw SQL on Trino ◀───────────────────────┘
                             RAG     ◀── store documents (policies, FAQ, product descriptions)
```

| Layer | Tool |
| --- | --- |
| Source | Postgres + synthetic data generator |
| Table format / catalog | Apache Iceberg + Lakekeeper (REST) |
| Storage | RustFS (S3-compatible) |
| Query engine | Trino |
| Transformation | dbt Core + dbt-trino |
| Semantic layer | MetricFlow |
| Agent | LangGraph + Ollama (local LLM) |
| Evaluation | golden set + scripted eval, LLM tracing |

## Quick start

Requirements: Docker, [uv](https://docs.astral.sh/uv/).

```bash
cp .env.example .env            # then set your own secrets
docker compose --profile core up -d --wait
uv sync
source scripts/dev-env.sh       # venv + .env for this shell
python scripts/smoke_test.py    # Trino -> Lakekeeper -> RustFS: create, update, time travel
```

| Service | URL |
| --- | --- |
| Trino | http://localhost:8080 (or `TRINO_PORT`) |
| Lakekeeper UI / REST catalog | http://localhost:8181 |
| RustFS console | http://localhost:9001 |

## Decisions

See [`docs/adr/`](docs/adr/).

## Status

- [x] Phase 0 — local environment (storage, catalog, query engine)
- [ ] Phase 1 — store data: Postgres + generator, batch load to Iceberg bronze
- [ ] Phase 2 — silver/gold with dbt
- [ ] Phase 3 — semantic layer (MetricFlow)
- [ ] Phase 4 — LLM fundamentals + agent A vs. B
- [ ] Phase 5 — evaluation: golden set, error analysis, tracing
- [ ] Phase 6 — RAG over the store's documents
- [ ] Phase 7 — AI in production: MCP server, guardrails, eval CI

Streaming ingestion (Debezium → Kafka → Spark) is out of scope for now: see [ADR 0003](docs/adr/0003-batch-ingestion-ai-focus.md).
