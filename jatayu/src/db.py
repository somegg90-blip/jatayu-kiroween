"""SQLAlchemy 2.0 async engine, session management, and case persistence."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, String, func, select
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from src.config import Settings, get_settings
from src.types import DeathCertificate, InquestLog, TimelineEvent


class Base(DeclarativeBase):
    """Declarative base for all ORM models."""


class CaseRecord(Base):
    """Persisted forensic case with its serialized report payload."""

    __tablename__ = "cases"

    # id: certificate identifier
    id: Mapped[str] = mapped_column(String, primary_key=True)
    # repo_id: owning repository identifier
    repo_id: Mapped[str] = mapped_column(String, index=True)
    # status: case processing status
    status: Mapped[str] = mapped_column(String, default="complete")
    # payload: serialized death certificate
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)
    # inquest_log: serialized agent audit log
    inquest_log: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    # timeline: serialized forensic timeline events
    timeline: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    # created_at: case creation timestamp
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


def create_engine(url: str, *, sqlite: bool = False) -> AsyncEngine:
    """Create an async SQLAlchemy engine for the given URL.

    Args:
        url: SQLAlchemy database URL.
        sqlite: Whether to add SQLite-specific connect arguments.

    Returns:
        A configured AsyncEngine.
    """
    options: dict[str, Any] = {"echo": False}
    if sqlite:
        options["connect_args"] = {"check_same_thread": False}
    return create_async_engine(url, **options)


_settings: Settings = get_settings()
engine: AsyncEngine = create_engine(_settings.database_url, sqlite=_settings.is_sqlite)
SessionFactory: async_sessionmaker[AsyncSession] = async_sessionmaker(
    engine, expire_on_commit=False, autoflush=False
)


async def init_db(target_engine: AsyncEngine | None = None) -> None:
    """Create all database tables.

    Args:
        target_engine: Optional engine override, useful for tests.
    """
    active = target_engine or engine
    async with active.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)


async def get_session() -> AsyncIterator[AsyncSession]:
    """Yield an async database session for request-scoped dependency injection."""
    async with SessionFactory() as session:
        yield session


async def save_case(
    session: AsyncSession,
    certificate: DeathCertificate,
    inquest_log: InquestLog | None = None,
    timeline: list[TimelineEvent] | None = None,
) -> CaseRecord:
    """Persist a death certificate and its auxiliary records.

    Args:
        session: Active async session.
        certificate: Certificate to persist.
        inquest_log: Optional inquest audit log.
        timeline: Optional forensic timeline events.

    Returns:
        The persisted CaseRecord.
    """
    record = CaseRecord(
        id=certificate.id,
        repo_id=certificate.repo_id,
        status="complete",
        payload=certificate.model_dump(mode="json", by_alias=True),
        inquest_log=inquest_log.model_dump(mode="json", by_alias=True) if inquest_log else None,
        timeline=[event.model_dump(mode="json", by_alias=True) for event in (timeline or [])],
    )
    await session.merge(record)
    await session.commit()
    return record


async def load_case(session: AsyncSession, case_id: str) -> CaseRecord | None:
    """Load a case record by its certificate identifier.

    Args:
        session: Active async session.
        case_id: Certificate identifier.

    Returns:
        The matching CaseRecord or None.
    """
    result = await session.execute(select(CaseRecord).where(CaseRecord.id == case_id))
    return result.scalar_one_or_none()


async def certificate_from_record(record: CaseRecord) -> DeathCertificate:
    """Rebuild a DeathCertificate from a persisted record."""
    return DeathCertificate.model_validate(record.payload)


async def log_from_record(record: CaseRecord) -> InquestLog | None:
    """Rebuild an InquestLog from a persisted record, when present."""
    if not record.inquest_log:
        return None
    return InquestLog.model_validate(record.inquest_log)


async def timeline_from_record(record: CaseRecord) -> list[TimelineEvent]:
    """Rebuild timeline events from a persisted record."""
    return [TimelineEvent.model_validate(item) for item in (record.timeline or [])]
