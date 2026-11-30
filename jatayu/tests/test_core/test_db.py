"""Tests for async persistence."""

from sqlalchemy.ext.asyncio import AsyncSession

from src.db import (
    certificate_from_record,
    load_case,
    log_from_record,
    save_case,
    timeline_from_record,
)
from src.types import DeathCertificate


async def test_save_and_load_case(session: AsyncSession, sample_certificate: DeathCertificate) -> None:
    """A certificate round-trips through the database."""
    await save_case(session, sample_certificate, sample_certificate.inquest_log, sample_certificate.timeline)
    record = await load_case(session, sample_certificate.id)
    assert record is not None
    restored = await certificate_from_record(record)
    assert restored.repo_id == sample_certificate.repo_id
    assert await log_from_record(record) is not None
    assert len(await timeline_from_record(record)) == len(sample_certificate.timeline)
