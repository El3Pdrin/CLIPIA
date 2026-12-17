from collections.abc import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings

settings = get_settings()

_is_sqlite = settings.DATABASE_URL.startswith("sqlite")
engine = create_engine(
    settings.DATABASE_URL,
    pool_pre_ping=True,
    future=True,
    # PostgreSQL: sessão sempre em UTC, para que datas de vencimento e de ciclo não dependam do timezone do servidor.
    connect_args={"check_same_thread": False, "timeout": 30} if _is_sqlite else {"options": "-c timezone=UTC"},
)

if _is_sqlite:  # usado apenas em testes locais

    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_conn, _):  # pragma: no cover
        dbapi_conn.isolation_level = None  # transações controladas pelo SQLAlchemy
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")
        cur.close()

    @event.listens_for(engine, "begin")
    def _sqlite_begin(conn):  # pragma: no cover
        # BEGIN IMMEDIATE: serializa escritas no SQLite (testes de concorrência).
        conn.exec_driver_sql("BEGIN IMMEDIATE")


SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, class_=Session)


class Base(DeclarativeBase):
    pass


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
