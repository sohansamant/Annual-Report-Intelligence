#!/bin/sh
# Create the extra databases Langfuse needs, inside the Postgres we already run.
#
# The image's POSTGRES_DB only creates one database, and running a second
# Postgres purely for Langfuse would mean two instances to start, back up and
# explain. Anything in /docker-entrypoint-initdb.d runs once, on first
# initialisation of an empty data directory.
set -eu

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-EOSQL
    SELECT 'CREATE DATABASE langfuse'
    WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'langfuse')\gexec
EOSQL

echo "init-databases: 'langfuse' database ready"
