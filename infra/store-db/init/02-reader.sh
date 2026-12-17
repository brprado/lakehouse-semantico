#!/bin/sh
# Read-only user for the lakehouse (least privilege): Trino reads the store with it, never with the app's user.
set -eu
psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v pw="$STORE_READER_PASSWORD" <<'SQL'
CREATE ROLE lake_reader LOGIN PASSWORD :'pw';
GRANT CONNECT ON DATABASE store TO lake_reader;
GRANT USAGE ON SCHEMA public TO lake_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO lake_reader;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO lake_reader;
SQL
