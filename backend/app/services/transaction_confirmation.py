"""Bind transaction confirmations and retries to their canonical request fields."""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
from decimal import Decimal
from typing import Any

from app.core.models import AmountTransactionFields, AmountTransactionRequest

PREVIEW_LIFETIME_SECONDS = 120
# A restart invalidates outstanding previews. Committed retry fingerprints are durable.
_preview_secret = secrets.token_bytes(32)


def _canonical_bytes(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def request_fingerprint(request: AmountTransactionFields, currency: str, *, legacy: bool = False) -> str:
    fields = request.model_dump(
        mode="json", exclude={"idempotency_key", "preview_id"},
    )
    if fields.get("lifecycle_id") is None:
        fields.pop("lifecycle_id", None)
    if request.recorded_price is None:
        fields.pop("recorded_price", None)
    if not legacy:
        for key in ("amount", "fees", "close_quantity", "recorded_price"):
            if fields.get(key) is not None:
                number = Decimal(fields[key])
                fields[key] = format(number.normalize(), "f") if number else "0"
    else:
        for key in ("amount", "fees", "close_quantity"):
            if fields.get(key) is not None:
                number = Decimal(fields[key])
                converted = float(number)
                if Decimal(str(converted)) != number:
                    return ""
                fields[key] = converted
    fields["currency"] = currency.upper()
    return hashlib.sha256(_canonical_bytes(fields)).hexdigest()


def _legacy_default_fee_fingerprint(request: AmountTransactionFields, currency: str) -> str:
    fields = request.model_dump(mode="json", exclude={"idempotency_key", "preview_id", "lifecycle_id", "recorded_price"})
    for key in ("amount", "close_quantity"):
        if fields[key] is not None:
            number = Decimal(fields[key])
            fields[key] = float(number)
            if Decimal(str(fields[key])) != number:
                return ""
    if request.lifecycle_id is not None:
        return ""
    fields["fees"] = 0
    fields["currency"] = currency.upper()
    return hashlib.sha256(_canonical_bytes(fields)).hexdigest()


def matches_saved_request(request: AmountTransactionRequest, row: dict[str, Any]) -> bool:
    actual = request_fingerprint(request, row["currency"])
    expected = row.get("request_fingerprint")
    if expected:
        return hmac.compare_digest(actual, expected) or hmac.compare_digest(
            request_fingerprint(request, row["currency"], legacy=True), expected
        ) or (
            request.fees == 0 and request.recorded_price is None and hmac.compare_digest(
                # Older Pydantic models left an omitted default fee as integer zero.
                _legacy_default_fee_fingerprint(request, row["currency"]), expected
            )
        )
    # Before schema 8 all amount-based entries were made with a provider quote.
    legacy = AmountTransactionRequest(
        instrument_id=row["instrument_id"], intent=row.get("intent") or row["side"],
        amount=row["amount"], fees=row["fees"], notes=row["notes"], currency=row["currency"],
        idempotency_key=request.idempotency_key,
    )
    return actual == request_fingerprint(legacy, row["currency"])


def preview_identity(request: AmountTransactionFields, currency: str, revision: int,
                     issued: int, quote: dict[str, Any], calculation: dict[str, Any]) -> str:
    # The preview authorizes the user's intent and ledger revision. The actual
    # execution reference is fetched afresh when the mutation is committed.
    fields = [request_fingerprint(request, currency), revision, issued]
    digest = hmac.new(_preview_secret, _canonical_bytes(fields), hashlib.sha256).hexdigest()
    return f"{issued}.{digest}"


def preview_problem(request: AmountTransactionRequest, currency: str, revision: int,
                    quote: dict[str, Any], calculation: dict[str, Any]) -> str | None:
    if request.preview_id is None:
        return None
    stamp, _, _digest = request.preview_id.partition(".")
    if not stamp.isascii() or not stamp.isdigit() or len(stamp) > 12:
        return "preview_changed"
    issued = int(stamp)
    if not 0 <= time.time() - issued < PREVIEW_LIFETIME_SECONDS:
        return "preview_expired"
    expected = preview_identity(request, currency, revision, issued, quote, calculation)
    if not hmac.compare_digest(request.preview_id.encode(), expected.encode()):
        return "preview_changed"
    return None
