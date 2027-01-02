"""Compose the public API in registration order."""
from fastapi import APIRouter

from app.api import (
    analysis,
    backtesting,
    health,
    instrument_news,
    instruments,
    market_data,
    portfolio,
    precomputed,
    screener,
    streaming,
    watchlist,
)

router = APIRouter(prefix="/api")
router.include_router(health.router)
router.include_router(screener.router)
router.include_router(precomputed.router)
router.include_router(market_data.router)
router.include_router(analysis.router)
router.include_router(instrument_news.router)
router.include_router(backtesting.router)
router.include_router(instruments.router)
router.include_router(watchlist.router)
router.include_router(streaming.router)
router.include_router(portfolio.router)
