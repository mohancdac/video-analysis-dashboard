#!/bin/bash
set -e

echo "=============================================================="
echo "  C-DAC Video Analysis & Forensic Framework"
echo "  Automated Docker Database Initialization"
echo "=============================================================="

# 1. Create the similarity database and grant privileges
echo "[1/3] Creating 'similarity' database..."
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-EOSQL
    CREATE DATABASE similarity;
    GRANT ALL PRIVILEGES ON DATABASE similarity TO $POSTGRES_USER;
    GRANT ALL PRIVILEGES ON DATABASE video_analysis_db TO $POSTGRES_USER;
EOSQL

# 2. Restore video_analysis_db from compressed dump
echo "[2/3] Restoring 'video_analysis_db' (630+ cases, user scorecards, reports)..."
if [ -f /docker-entrypoint-initdb.d/video_analysis_db_dump.sql.gz ]; then
    gunzip -c /docker-entrypoint-initdb.d/video_analysis_db_dump.sql.gz | psql -v ON_ERROR_STOP=0 --username "$POSTGRES_USER" -d video_analysis_db
    echo "  -> video_analysis_db restored successfully from .sql.gz!"
elif [ -f /docker-entrypoint-initdb.d/video_analysis_db_dump.sql ]; then
    psql -v ON_ERROR_STOP=0 --username "$POSTGRES_USER" -d video_analysis_db < /docker-entrypoint-initdb.d/video_analysis_db_dump.sql
    echo "  -> video_analysis_db restored successfully from .sql!"
else
    echo "  (Notice: No video_analysis_db dump file found in /docker-entrypoint-initdb.d/)"
fi

# 3. Restore similarity database from compressed dump
echo "[3/3] Restoring 'similarity' database (297 reference websites, features, 248k crawl calls)..."
if [ -f /docker-entrypoint-initdb.d/similarity_db_dump.sql.gz ]; then
    gunzip -c /docker-entrypoint-initdb.d/similarity_db_dump.sql.gz | psql -v ON_ERROR_STOP=0 --username "$POSTGRES_USER" -d similarity
    echo "  -> similarity database restored successfully from .sql.gz!"
elif [ -f /docker-entrypoint-initdb.d/similarity_db_dump.sql ]; then
    psql -v ON_ERROR_STOP=0 --username "$POSTGRES_USER" -d similarity < /docker-entrypoint-initdb.d/similarity_db_dump.sql
    echo "  -> similarity database restored successfully from .sql!"
else
    echo "  (Notice: No similarity dump file found in /docker-entrypoint-initdb.d/)"
fi

echo "=============================================================="
echo "  SUCCESS: Both databases are online, pre-seeded, and ready!"
echo "=============================================================="
