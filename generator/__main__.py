"""Usage (with `source scripts/dev-env.sh`):

python -m generator seed            # empty the store and simulate 2025-01-01 .. 2026-11-30
python -m generator tick --days 1   # simulate the next day(s) on top of what is in the database
"""

from __future__ import annotations

import argparse
from datetime import date, timedelta

from . import db
from .sim import Store


def summary(conn, store: Store):
    print("\nlinhas por tabela:")
    for t in [
        "customers",
        "products",
        "product_variants",
        "orders",
        "order_items",
        "payments",
        "returns",
    ]:
        print(f"  {t:<17} {conn.execute(f'SELECT count(*) FROM {t}').fetchone()[0]:>7}")
    if store.traps:
        print("armadilhas plantadas nesta execução:")
        for k, v in sorted(store.traps.items()):
            print(f"  {k:<28} {v:>5}")


def main():
    ap = argparse.ArgumentParser(prog="generator")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("seed", help="empty the store and simulate a date range")
    s.add_argument("--seed", type=int, default=42)
    s.add_argument("--start", type=date.fromisoformat, default=date(2025, 1, 1))
    s.add_argument("--end", type=date.fromisoformat, default=date(2026, 11, 30))
    t = sub.add_parser("tick", help="simulate the next N days on top of the database")
    t.add_argument("--seed", type=int, default=42)
    t.add_argument("--days", type=int, default=1)
    a = ap.parse_args()

    with db.connect() as conn:
        if a.cmd == "seed":
            db.reset(conn)
            store = Store(seed=a.seed)
            store.build_catalog(a.start)
            d = a.start
            while d <= a.end:
                store.run_day(d)
                d += timedelta(days=1)
            db.save(conn, store, bulk=True)
            print(f"seed {a.seed}: {a.start} .. {a.end}")
        else:
            store = db.load(conn, a.seed)
            first = store.last_ts().date() + timedelta(days=1)
            for i in range(a.days):
                store.run_day(first + timedelta(days=i))
            changed = {k: len(v) for k, v in store.dirty.items() if v}
            db.save(conn, store)
            print(
                f"tick: {first} .. {first + timedelta(days=a.days - 1)}; linhas novas ou alteradas: {changed}"
            )
        summary(conn, store)


if __name__ == "__main__":
    main()
