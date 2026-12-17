# ADR 0001 — Adapt the stack to a 16 GB Apple Silicon laptop

- Status: accepted
- Date: 2026-12-14

## Context

The original plan assumes ~16 GB of RAM reserved for Docker with every Compose profile up.
The development machine is an Apple Silicon Mac with 16 GB of RAM in total; the Docker VM gets ~7.7 GB.
The machine also ships with Java 8 and Python 3.14.

## Decision

1. **Ollama runs natively on macOS, not in Docker.** On macOS, Docker runs inside a Linux VM with no access
   to the Metal GPU. Native Ollama uses the GPU and unified memory, and does not compete with the Docker VM's
   RAM budget. The `ai` Compose profile is dropped; services reach it at `host.docker.internal:11434`.
2. **Only the current phase's profile runs.** `core` is always on; `ops` (Airflow, Marquez) only in phase 5,
   with the event generator paused if memory is tight.
3. **JVM services get explicit heap limits** (Kafka, Debezium Connect, Trino) instead of their server defaults.
4. **Spark runs locally (outside Compose) on JDK 17**, as required by Spark 4.x.
5. **Python is pinned to 3.12 with `uv`**, because PySpark, dbt and Airflow lag behind the newest CPython.

## Consequences

- Each phase's README section lists which profile to start.
- The LLM used for evaluation must fit in ~6–8 GB (a quantized 7–9B model with tool calling).
- A smaller model makes the semantic-layer effect easier to observe, which suits the experiment.
