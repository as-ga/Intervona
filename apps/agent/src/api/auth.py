"""Enforce the optional shared secret on internal write routes."""

from __future__ import annotations

import hmac

from fastapi import Header, HTTPException

from core.config import get_settings

__all__ = ["require_internal_secret"]


async def require_internal_secret(
    x_internal_secret: str | None = Header(default=None),
) -> None:
    """FastAPI dependency: enforce the internal secret when one is configured."""
    expected = get_settings().internal_api_secret
    if not expected:
        return  # auth disabled (OSS default) — endpoints stay open
    if not x_internal_secret or not hmac.compare_digest(
        x_internal_secret, expected
    ):
        raise HTTPException(
            status_code=401, detail="Invalid or missing internal secret"
        )
