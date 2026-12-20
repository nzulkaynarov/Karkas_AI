#!/bin/sh
# Runs once, when the data folder is first created: the test suite's own database.
set -e
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -c "CREATE DATABASE ${KARKAS_TEST_DB:-karkas_test} OWNER $POSTGRES_USER"
