import os
from pathlib import Path

from sqlalchemy import create_engine

def main():
    engine = create_engine(os.environ["DATABASE_URL"])
    with engine.begin() as conn:
        conn.exec_driver_sql("SELECT pg_advisory_xact_lock(118402)")
        conn.exec_driver_sql("""
            CREATE TABLE IF NOT EXISTS public.devmind_schema_migrations (
                version text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now()
            )
        """)
        installed = set(conn.exec_driver_sql("SELECT version FROM public.devmind_schema_migrations").scalars())
        for migration in sorted((Path(__file__).resolve().parents[1] / "migrations").glob("*.sql")):
            if migration.name not in installed:
                conn.exec_driver_sql(migration.read_text(encoding="utf-8"), execution_options={"no_parameters": True})
                conn.exec_driver_sql(
                    "INSERT INTO public.devmind_schema_migrations(version) VALUES (%s)", (migration.name,)
                )

if __name__ == "__main__":
    main()
