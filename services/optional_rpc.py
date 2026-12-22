"""Call a jsonb RPC whose failure only degrades part of a page.

Used where one database function returns several reads at once (the daily
session, the knowledge report, the Knowledge Path). Callers treat None as
"not available this time" and hide or skip that part.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)


def call_bundle(db, name: str, params: Dict[str, Any]) -> Optional[dict]:
    """The RPC's jsonb result as a dict, or None (error, or not a dict)."""
    try:
        data = db.rpc(name, params).execute().data
    except Exception as exc:  # network, missing function, SQL error
        logger.warning('%s failed: %s', name, exc)
        return None
    if isinstance(data, list) and len(data) == 1:
        data = data[0]
    return data if isinstance(data, dict) else None
