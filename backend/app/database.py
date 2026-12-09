"""SQLAlchemy engine/session. The backend talks to PostgreSQL over TCP on 127.0.0.1:5432."""
from contextlib import contextmanager

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import DATABASE_URL

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,                 # notice a stopped PostgreSQL instead of using a dead socket
    connect_args={"connect_timeout": 3},  # /health must answer quickly when the DB is down
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def atomic(db):
    """One all-or-nothing database transaction.

    Everything inside the block is COMMITted together; if any line raises, the whole
    transaction is ROLLed BACK and the database looks exactly as it did before.
    """
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise


def database_is_reachable() -> bool:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False
