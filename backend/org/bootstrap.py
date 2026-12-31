"""Startup: folders, sample library, import, optional pre-analysis."""
from __future__ import annotations

import logging

from backend.org.analysis import preanalyse_library
from backend.org.config import settings
from backend.org.db import connect
from backend.org.library import generate_sample_library_if_needed, import_library, library_root

logger = logging.getLogger("impactflow.bootstrap")


def bootstrap() -> dict:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    settings.tmp_dir.mkdir(parents=True, exist_ok=True)
    settings.jobs_dir.mkdir(parents=True, exist_ok=True)
    connect()
    library_root()
    generate_sample_library_if_needed()
    imported = import_library()
    analysed = {"analysed": 0, "reused": 0}
    if settings.preanalyse_on_startup:
        try:
            analysed = preanalyse_library()
        except Exception as exc:  # noqa: BLE001
            logger.warning("Pre-analysis skipped or incomplete: %s", exc)
    logger.info("Library ready: %s analysed=%s", imported, analysed)
    return {"import": imported, "analysis": analysed}
