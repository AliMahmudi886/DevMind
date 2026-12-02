import os
from contextlib import contextmanager

from sqlalchemy import create_engine, event, text

engine = create_engine(os.environ["DATABASE_URL"], pool_pre_ping=True, pool_size=4, max_overflow=2)

@event.listens_for(engine, "connect")
def reject_quarantine(dbapi_connection, _):
    with dbapi_connection.cursor() as cursor:
        cursor.execute("SELECT current_database(), current_setting('devmind.quarantined', true)")
        database, quarantined = cursor.fetchone()
    dbapi_connection.rollback()
    if database.startswith("devmind_restore_") or quarantined == "on":
        raise RuntimeError("DevMind services cannot open a quarantined restore database.")

@contextmanager
def tenant(workspace_id):
    with engine.begin() as conn:
        conn.execute(text("SELECT set_config('devmind.workspace_id', :workspace, true)"),
                     {"workspace": str(workspace_id)})
        yield conn

def one(conn, query, **params):
    return conn.execute(text(query), params).mappings().one_or_none()
