"""Stored analytics snapshots use checksums of uncompressed UTF-8 JSON."""

import gzip
import hashlib
import json
from typing import Any

import pandas as pd


def encode_snapshot(value: Any) -> tuple[bytes, str]:
    raw = json.dumps(value, separators=(",", ":"), allow_nan=False, default=str).encode()
    return gzip.compress(raw, compresslevel=6), hashlib.sha256(raw).hexdigest()


def decode_snapshot(value: bytes, checksum: str) -> dict[str, Any]:
    raw = gzip.decompress(value)
    if hashlib.sha256(raw).hexdigest() != checksum:
        raise ValueError("Analytics snapshot checksum mismatch")
    parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        raise ValueError("Analytics snapshot payload is not an object")
    return parsed


def snapshot_records(frame: pd.DataFrame) -> list[dict[str, Any]]:
    data = frame.copy()
    data.index = pd.to_datetime(data.index, utc=True)
    data.index.name = "timestamp"
    data = data.replace({float("nan"): None})
    return data.reset_index().assign(timestamp=lambda value: value.timestamp.astype(str)).to_dict("records")
