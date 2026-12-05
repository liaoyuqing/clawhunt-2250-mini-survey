"""Database plumbing (SQLAlchemy 2 style)."""

from __future__ import annotations

from collections.abc import Iterator

import sqlalchemy as sa
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


class Base(DeclarativeBase):
    """Declarative base shared by models and Alembic."""


def build_engine(url: str, *, echo: bool = False) -> sa.Engine:
    connect_args: dict[str, object] = {}
    kwargs: dict[str, object] = {}
    if url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
        if ":memory:" in url or url.rstrip("/") in {"sqlite:", "sqlite://"}:
            # A plain in-memory URL hands every connection its own database;
            # StaticPool keeps one connection so the schema survives.
            kwargs["poolclass"] = sa.pool.StaticPool
    else:
        # Long test runs outlive idle connections on managed pools and tunnels;
        # a stale connection is recycled instead of surfacing as a failed query.
        kwargs["pool_pre_ping"] = True
    return sa.create_engine(
        url, echo=echo, future=True, connect_args=connect_args, **kwargs
    )


class Database:
    """Engine + session factory pair owned by the FastAPI application."""

    def __init__(self, engine: sa.Engine) -> None:
        self.engine = engine
        self.session_factory = sessionmaker(
            bind=engine, expire_on_commit=False, autoflush=False, future=True
        )

    def session(self) -> Session:
        return self.session_factory()

    def check_connection(self) -> bool:
        """True when the database answers a trivial query."""
        try:
            with self.engine.connect() as connection:
                connection.execute(sa.text("SELECT 1"))
        except sa.exc.SQLAlchemyError:
            return False
        return True

    def dispose(self) -> None:
        self.engine.dispose()


def iter_session(database: Database) -> Iterator[Session]:
    session = database.session()
    try:
        yield session
    finally:
        session.close()

