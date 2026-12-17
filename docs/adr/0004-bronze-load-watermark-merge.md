# ADR 0004 — Bronze load: watermark, idempotent merge, PII minimization at the door

- Status: accepted
- Date: 2026-12-17

## Context

ADR 0003 replaced CDC with a batch load through Trino's PostgreSQL connector. The store's database (OLTP) keeps
only the current state of each row: a customer who moves city has her old city overwritten. The analysis needs
that history (revenue by city last year), and the load must be safe to rerun.

## Decision

- **Watermark on `updated_at`** with a **3-day lookback**: each run reads rows whose `updated_at` is newer than the
  newest version already in bronze, minus 3 days (a transaction can commit after a later `updated_at` was read).
  A trigger in `store-db` bumps `updated_at` if an `UPDATE` forgets to.
- **Idempotent `MERGE` on (`id`, `updated_at`)**: the lookback never duplicates a version, and running the load
  twice gives the same result as running it once.
- **Bronze keeps every version it saw**, not just the current state. Silver turns this into SCD type 2.
- **PII minimization in bronze**: name, CPF, phone and address never enter the lakehouse; the email becomes
  `sha256(lower(trim(email)) || salt)`, so two accounts of the same person still join. The salt lives in `.env`.
  A dbt test fails the build if a PII column appears in bronze.
- **Least privilege**: Trino reads the store as `lake_reader` (SELECT only).
- **Synthetic data** from `generator/` (seed 42), with seven planted business traps; no real customer data.

## Consequences

- Deletes, updates that skip `updated_at` and intermediate versions between two runs are not captured (CDC would
  capture them). Acceptable: the store cancels instead of deleting, and the metrics depend on final states.
- Every run is an Iceberg commit even when nothing changed: snapshots and small files accumulate, so bronze needs
  periodic `optimize` and `expire_snapshots`.
- The salt appears in compiled SQL (`dbt/target/`, gitignored) and in Trino's query history. Acceptable locally;
  in production it would come from a secret manager and the hash would run in a restricted job.
- dbt-trino's incremental staging relation must be a table (`views_enabled: false`): an Iceberg view cannot hold
  the Postgres types as they arrive (`char(n)`, `timestamp(3) with time zone`).
