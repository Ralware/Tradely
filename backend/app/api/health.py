from __future__ import annotations

import hashlib
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter

router = APIRouter()


@router.get("/health")
def health() -> dict[str, Any]:
    path = Path(__file__).resolve().parents[3].as_posix()
    checkout = hashlib.sha256((path.lower() if os.name == "nt" else path).encode()).hexdigest()
    return {"status": "ok", "application": "Tradely", "mode": "private-single-user", "ai": False,
            "paper_trading": False, "order_execution": False, "access_policy": "loopback", "market_data_version": 2,
            "checkout_id": checkout, "launch_protocol": 4,
            "timestamp": datetime.now(UTC).isoformat()}
