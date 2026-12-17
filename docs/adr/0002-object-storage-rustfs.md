# ADR 0002 — Object storage: RustFS, with Iceberg credential vending off

- Status: accepted
- Date: 2026-12-14

## Context

The lakehouse needs local S3-compatible storage. MinIO's community edition was archived in early 2026 and no
longer receives security fixes. Lakekeeper's own minimal example moved to Silo, a maintained MinIO fork.
Alternatives considered: RustFS, Silo, SeaweedFS, Garage.

## Decision

- Use **RustFS** (Apache 2.0, actively released, S3 API + web console in one small binary), pinned to `1.0.7`.
- Create the warehouse with `sts-enabled: false`: Lakekeeper does not vend temporary credentials; Trino and Spark
  use their own S3 key from `.env`.
- Provision the bucket and the Lakekeeper warehouse with idempotent one-shot containers (`rustfs-init`,
  `lakekeeper-init`), so `docker compose --profile core up -d` gives a ready-to-use lakehouse with no manual steps.

## Consequences

- Engines hold a long-lived S3 key. Acceptable on a laptop; in production, enable STS / credential vending so
  engines only receive short-lived, table-scoped credentials.
- If RustFS causes trouble, Silo is a drop-in replacement (same S3 API and STS support), and only the
  `rustfs` service changes.
- Measured footprint of the whole `core` profile: ~1.6 GB of RAM (Trino ~1.4 GB, the rest < 250 MB).
