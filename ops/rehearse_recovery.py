from pathlib import Path
import json
import subprocess
import time
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
SUFFIX = uuid4().hex[:12]
CONTAINER = f"devmind-recovery-drill-{SUFFIX}"
RESTORE = f"devmind_restore_{SUFFIX}"
SOURCE = "devmind_recovery_sample"

def docker(*args, check=True):
    return subprocess.run(["docker", *args], check=check, capture_output=True, text=True, timeout=100)

def run(*args, check=True):
    return docker("exec", CONTAINER, *args, check=check)

def sql(database, statement):
    return run("psql", "-XAt", "-v", "ON_ERROR_STOP=1", "-U", "postgres", "-d", database,
               "-c", statement).stdout.strip()

def apply(database, path, *, check=True):
    remote = "/tmp/devmind-restore-check.sql"
    docker("cp", str(path), f"{CONTAINER}:{remote}")
    return run("psql", "-X", "-1", "-v", "ON_ERROR_STOP=1", "-U", "postgres", "-d", database,
               "-f", remote, check=check)

def verify():
    until = time.monotonic() + 40
    while time.monotonic() < until:
        result = run("pg_isready", "-h", "127.0.0.1", "-U", "postgres", "-d", SOURCE, check=False)
        if result.returncode == 0:
            break
        time.sleep(0.5)
    else:
        raise RuntimeError("The isolated PostgreSQL container did not become ready.")
    for migration in sorted((ROOT / "backend/migrations").glob("*.sql")):
        apply(SOURCE, migration)
    apply(SOURCE, ROOT / "ops/recovery_sample.sql")
    guard = ROOT / "ops/quarantine_restore.sql"
    rejected = apply(SOURCE, guard, check=False)
    assert rejected.returncode != 0 and "Quarantine requires an isolated" in rejected.stderr

    started = time.monotonic()
    run("pg_dump", "--format=custom", "-U", "postgres", "-f", "/tmp/devmind.dump", SOURCE)
    run("createdb", "-U", "postgres", RESTORE)
    run("pg_restore", "--exit-on-error", "-U", "postgres", "-d", RESTORE, "/tmp/devmind.dump")
    copied = sql(RESTORE, "SELECT count(*) FROM devmind.scan_results")
    assert copied == "1"
    apply(RESTORE, guard)
    assert sql(RESTORE, "SELECT current_setting('devmind.quarantined',true)") == "on"
    assert sql(RESTORE, "SELECT count(*) FROM devmind.scan_results") == "0"
    assert sql(RESTORE, "SELECT count(*) FROM devmind.triage_events") == "0"
    assert sql(RESTORE, "SELECT count(*) FROM devmind.github_deliveries") == "0"
    assert sql(RESTORE, "SELECT count(*) FROM devmind.jobs") == "0"
    assert sql(RESTORE, """
        SELECT access_epoch,active,github_full_name IS NULL
        FROM devmind.repositories WHERE name='github:99'
    """) == "2|f|t"
    assert sql(RESTORE, "SELECT count(*) FROM devmind.sandbox_audit WHERE action='restore_quarantined'") == "1"
    for role in ("devmind_api", "devmind_worker"):
        probe = run("psql", "-XAt", "-U", role, "-d", RESTORE, "-c", "SELECT 1", check=False)
        assert probe.returncode != 0 and "permission denied for database" in probe.stderr
    assert sql(SOURCE, "SELECT count(*) FROM devmind.scan_results") == "1"
    assert sql(SOURCE, "SELECT active FROM devmind.repositories WHERE name='github:99'") == "t"
    print(json.dumps({"backup_restore_quarantine_ms": round((time.monotonic()-started)*1000),
                      "demo_reports_restored": 1, "quarantined_reports_served": 0,
                      "app_roles_blocked": 2, "source_unchanged": True, "network": "none"}))

def main():
    if not __debug__:
        raise RuntimeError("Run the recovery rehearsal without Python optimization so its checks execute.")
    launched = docker("run", "--detach", "--network", "none", "--name", CONTAINER,
                      "-e", "POSTGRES_HOST_AUTH_METHOD=trust", "-e", f"POSTGRES_DB={SOURCE}", "postgres:16-alpine")
    container_id = launched.stdout.strip()
    try:
        verify()
    except subprocess.CalledProcessError as error:
        raise RuntimeError(error.stderr.strip() or error.stdout.strip()) from error
    finally:
        docker("rm", "--force", "--volumes", container_id)

if __name__ == "__main__":
    main()
