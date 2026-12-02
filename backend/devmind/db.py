import os
from contextlib import contextmanager

from sqlalchemy import create_engine, text

engine = create_engine(os.environ["DATABASE_URL"], pool_pre_ping=True, pool_size=4, max_overflow=2)

@contextmanager
def tenant(workspace_id):
    with engine.begin() as conn:
        conn.execute(text("SELECT set_config('devmind.workspace_id', :workspace, true)"),
                     {"workspace": str(workspace_id)})
        yield conn

def one(conn, query, **params):
    return conn.execute(text(query), params).mappings().one_or_none()
