"""Smoke test of the core profile: Trino -> Lakekeeper (Iceberg REST) -> RustFS (S3)."""
import os
import trino

conn = trino.dbapi.connect(host="localhost", port=int(os.getenv("TRINO_PORT", 8080)),
                           user="smoke", catalog="lakehouse")
cur = conn.cursor()


def q(sql):
    cur.execute(sql)
    rows = cur.fetchall()
    print(f"> {sql}\n  {rows}")
    return rows


q("CREATE SCHEMA IF NOT EXISTS lakehouse.smoke")
q("DROP TABLE IF EXISTS lakehouse.smoke.t")
q("CREATE TABLE lakehouse.smoke.t (id int, status varchar) WITH (format = 'PARQUET')")
q("INSERT INTO lakehouse.smoke.t VALUES (1, 'created'), (2, 'created')")
first = q('SELECT snapshot_id FROM lakehouse.smoke."t$snapshots" ORDER BY committed_at')[-1][0]
q("UPDATE lakehouse.smoke.t SET status = 'paid' WHERE id = 1")
q("SELECT * FROM lakehouse.smoke.t ORDER BY id")
q(f"SELECT * FROM lakehouse.smoke.t FOR VERSION AS OF {first} ORDER BY id")
q('SELECT operation, element_at(summary, \'added-records\') AS added, element_at(summary, \'deleted-records\') AS deleted FROM lakehouse.smoke."t$snapshots" ORDER BY committed_at')
q('SELECT file_path FROM lakehouse.smoke."t$files"')
q("DROP TABLE lakehouse.smoke.t")
q("DROP SCHEMA lakehouse.smoke")
print("OK: storage + catalog + engine working")
