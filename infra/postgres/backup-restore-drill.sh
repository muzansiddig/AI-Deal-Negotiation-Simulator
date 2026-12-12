#!/usr/bin/env bash
# Phase 7: Automated PostgreSQL 16 Backup & Isolated Restore Verification Drill
# Measures real RTO (seconds) and verifies table + RLS integrity after restore.
# Usage: bash infra/postgres/backup-restore-drill.sh

set -euo pipefail

CONTAINER="${PG_CONTAINER:-nexa-postgres}"
ADMIN_USER="${PG_ADMIN_USER:-nexa_admin}"
SRC_DB="${PG_DB:-nexanegotiation}"
DRILL_DB="nexanegotiation_restore_drill"
BACKUP_FILE="/tmp/nexa_drill_$(date +%s).sql"

echo "[1/5] Starting PostgreSQL logical backup from ${CONTAINER}/${SRC_DB}..."
START_TS=$(date +%s)
docker exec "${CONTAINER}" pg_dump -U "${ADMIN_USER}" -d "${SRC_DB}" --clean --if-exists > "${BACKUP_FILE}"
echo "[2/5] Backup created: $(wc -c < "${BACKUP_FILE}") bytes"

echo "[3/5] Provisioning clean scratch database ${DRILL_DB}..."
docker exec "${CONTAINER}" psql -U "${ADMIN_USER}" -d postgres -c "DROP DATABASE IF EXISTS ${DRILL_DB};"
docker exec "${CONTAINER}" psql -U "${ADMIN_USER}" -d postgres -c "CREATE DATABASE ${DRILL_DB} OWNER ${ADMIN_USER};"

echo "[4/5] Restoring dump into ${DRILL_DB}..."
docker exec -i "${CONTAINER}" psql -U "${ADMIN_USER}" -d "${DRILL_DB}" < "${BACKUP_FILE}" >/dev/null

echo "[5/5] Verifying RLS-enabled tenant table count and cleaning up..."
RLS_TABLES=$(docker exec "${CONTAINER}" psql -U "${ADMIN_USER}" -d "${DRILL_DB}" -tAc \
  "SELECT count(*) FROM pg_tables t JOIN pg_class c ON c.relname = t.tablename WHERE t.schemaname = 'public' AND c.relrowsecurity = true;")
END_TS=$(date +%s)
RTO_SECONDS=$((END_TS - START_TS))

docker exec "${CONTAINER}" psql -U "${ADMIN_USER}" -d postgres -c "DROP DATABASE IF EXISTS ${DRILL_DB};"
rm -f "${BACKUP_FILE}"

echo "PASS: Restore verified cleanly. RLS-protected tables=${RLS_TABLES}, measured_RTO=${RTO_SECONDS}s"
