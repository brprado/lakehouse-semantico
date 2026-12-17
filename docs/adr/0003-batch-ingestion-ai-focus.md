# ADR 0003 — Drop streaming ingestion; batch load and more AI scope

- Status: accepted
- Date: 2026-12-14
- Supersedes: the streaming phase of the original plan and point 4 of ADR 0001 (JDK 17 for Spark)

## Context

The original plan spent two of eight weeks on Debezium → Kafka → Spark Structured Streaming. The project's question,
"does a semantic layer make an analytics agent more accurate?", does not depend on data arriving in real time:
the agent is evaluated against a fixed golden set computed from a known snapshot of the data. The study goal is
AI engineering (agents, RAG, evaluation, LLM tooling), and streaming was the most expensive part to build and run
(Kafka, Kafka Connect and Spark are JVM services on a 16 GB laptop).

## Decision

- Remove Debezium, Kafka and Spark from the project for now.
- The store's data lives in a Postgres database (`store-db`), fed by a synthetic generator with the store's schema
  (and, optionally, an anonymized dump of the real store).
- **Trino reads Postgres through its PostgreSQL connector** (query federation), and dbt loads the bronze layer into
  Iceberg as batch models. No separate ingestion service or loader code.
- The weeks freed up go to AI: RAG over the store's documents, a deeper evaluation phase, an MCP server for the
  semantic layer, and LLM observability.

## Consequences

- Simpler stack, fewer JVM services, more memory for the local LLM.
- Freshness is measured per batch run instead of per minute.
- Lost for now: CDC, Kafka and streaming semantics (watermarks, at-least-once). They can come back as an extension
  without changing anything downstream of the bronze layer, because dbt reads bronze the same way either way.
- Data-quality traps the agent must handle (cancelled-after-payment orders, partial returns, customers who move city,
  duplicated payment records) are generated on purpose by the generator instead of arising from streaming.
