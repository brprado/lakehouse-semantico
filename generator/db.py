"""Read and write the simulation state in store-db (Postgres)."""

from __future__ import annotations

import os

import psycopg

from .sim import TABLES, TZ, Store


def connect() -> psycopg.Connection:
    return psycopg.connect(
        host=os.getenv("STORE_DB_HOST", "localhost"),
        port=int(os.getenv("STORE_DB_PORT", "5433")),
        dbname="store",
        user="store",
        password=os.environ["STORE_DB_PASSWORD"],
    )


def columns(conn, table: str) -> list[str]:
    rows = conn.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = 'public' AND table_name = %s ORDER BY ordinal_position",
        (table,),
    ).fetchall()
    return [r[0] for r in rows]


def reset(conn):
    conn.execute("TRUNCATE " + ", ".join(reversed(TABLES)))


def load(conn, seed: int) -> Store:
    store = Store(seed=seed)
    conn.execute("SET TIME ZONE 'America/Sao_Paulo'")
    for t in TABLES:
        cols = columns(conn, t)
        with conn.cursor() as cur:
            cur.execute(f"SELECT {', '.join(cols)} FROM {t}")
            for values in cur:
                row = dict(zip(cols, values, strict=True))
                for k, v in row.items():
                    if hasattr(v, "tzinfo") and v.tzinfo is not None:
                        row[k] = v.astimezone(TZ)
                store.rows[t][row["id"]] = row
    store.rebuild_indexes()
    return store


def save(conn, store: Store, bulk: bool = False):
    """Write the rows the simulation changed. bulk=True (empty database): COPY; otherwise upsert by id."""
    for t in TABLES:
        ids = sorted(store.dirty[t])
        if not ids:
            continue
        cols = columns(conn, t)
        rows = [tuple(store.rows[t][i][c] for c in cols) for i in ids]
        with conn.cursor() as cur:
            if bulk:
                with cur.copy(f"COPY {t} ({', '.join(cols)}) FROM STDIN") as cp:
                    for r in rows:
                        cp.write_row(r)
            else:
                sets = ", ".join(f"{c} = EXCLUDED.{c}" for c in cols if c != "id")
                cur.executemany(
                    f"INSERT INTO {t} ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))}) "
                    f"ON CONFLICT (id) DO UPDATE SET {sets}",
                    rows,
                )
        store.dirty[t].clear()
