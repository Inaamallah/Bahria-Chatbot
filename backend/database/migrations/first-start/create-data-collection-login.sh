#!/bin/bash
# Runs once, when the PostgreSQL container starts with an empty data volume.
# Creates the pipeline's login. It owns the public schema, so the Alembic migrations
# (run as this login) create tables it can read and write. The admin login is not used after this.
set -euo pipefail

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
     -v login="$DATA_COLLECTION_DB_USER" -v password="$DATA_COLLECTION_DB_PASSWORD" -v db="$POSTGRES_DB" <<'SQL'
CREATE ROLE :"login" LOGIN PASSWORD :'password';
GRANT CONNECT, TEMPORARY ON DATABASE :"db" TO :"login";
ALTER SCHEMA public OWNER TO :"login";
-- the embedding column of the chunk table (migration 0003); only the admin may create extensions
CREATE EXTENSION IF NOT EXISTS vector;
SQL
