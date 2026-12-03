"""Seed the database with pre-generated real certificates at startup.

Hosted plans without persistent volumes lose SQLite on every restart. These
certificates were produced by full autopsies of public repositories and are
embedded so judges never wait for a 3-5 minute scan. Run autopsy again for a
fresh analysis.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path

import src.db as database
from src.types import DeathCertificate, InquestLog, TimelineEvent

logger = logging.getLogger(__name__)


async def seed_demo_certificates() -> int:
    """Insert embedded demo certificates for cases missing from the database.

    Returns:
        Number of certificates inserted.
    """
    if os.getenv("JATAYU_SEED_DEMOS", "true").lower() == "false":
        return 0
    source = Path(__file__).with_name("seed_data.json")
    if not source.exists():
        logger.warning("seed data not found at %s", source)
        return 0
    records = json.loads(source.read_text(encoding="utf-8"))
    inserted = 0
    async with database.SessionFactory() as session:
        for case_id, record in records.items():
            if await database.load_case(session, case_id) is not None:
                continue
            certificate = DeathCertificate.model_validate(record["certificate"])
            raw_log = record.get("inquest_log")
            log = InquestLog.model_validate(raw_log) if raw_log else None
            timeline = [
                TimelineEvent.model_validate(item) for item in record.get("timeline", [])
            ]
            await database.save_case(session, certificate, log, timeline)
            inserted += 1
    if inserted:
        logger.info("seeded %d demo certificates", inserted)
    return inserted
