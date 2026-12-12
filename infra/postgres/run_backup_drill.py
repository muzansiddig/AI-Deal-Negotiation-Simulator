"""Cross-platform PostgreSQL 16 backup and isolated restore verification drill."""

import subprocess
import sys
import time

DRILL_SH = """set -e
pg_dump -U nexa_admin -d nexanegotiation --clean --if-exists -f /tmp/drill.sql
psql -U nexa_admin -d postgres -c "DROP DATABASE IF EXISTS nexa_drill;" >/dev/null
psql -U nexa_admin -d postgres -c "CREATE DATABASE nexa_drill OWNER nexa_admin;" >/dev/null
psql -U nexa_admin -d nexa_drill -f /tmp/drill.sql >/dev/null
RLS_CNT=$(psql -U nexa_admin -d nexa_drill -tAc "SELECT count(*) FROM pg_tables t JOIN pg_class c ON c.relname = t.tablename WHERE t.schemaname = 'public' AND c.relrowsecurity = true;")
SIZE=$(wc -c < /tmp/drill.sql)
psql -U nexa_admin -d postgres -c "DROP DATABASE IF EXISTS nexa_drill;" >/dev/null
rm -f /tmp/drill.sql
echo "BACKUP_DRILL_PASS bytes=${SIZE} rls_tables=${RLS_CNT}"
"""

if __name__ == "__main__":
    t0 = time.perf_counter()
    proc = subprocess.run(
        ["docker", "exec", "-i", "nexa-postgres", "sh"],
        input=DRILL_SH.replace("\r\n", "\n").encode("utf-8"),
        capture_output=True,
    )
    elapsed = round(time.perf_counter() - t0, 2)
    if proc.returncode != 0:
        print("BACKUP_DRILL_FAIL:", proc.stderr.decode("utf-8", "replace").strip(), file=sys.stderr)
        sys.exit(proc.returncode)
    print(f"{proc.stdout.decode('utf-8', 'replace').strip()} measured_rto_sec={elapsed}")
