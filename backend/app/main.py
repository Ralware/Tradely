from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.backup_routes import router as backup_router
from app.api.market_intelligence_routes import router as market_intelligence_router
from app.api.news_intelligence import router as event_router
from app.api.news_routes import router as news_router
from app.api.routes import router
from app.backup.manager import BackupManager
from app.core.config import get_settings
from app.core.database import Database
from app.core.local_access import LocalAccessMiddleware
from app.instruments.resolver import InstrumentResolver
from app.providers.binance_futures import BinanceFuturesPublic
from app.research.jobs import ResearchJobs
from app.services.analytics_precompute import AnalyticsPrecompute
from app.services.chart_indicators import router as indicator_router
from app.services.database_maintenance import checkpoint, optimize_database
from app.services.event_worker import EventWorker
from app.services.market import MarketService
from app.services.market_stream import MarketStream
from app.services.news import NewsService
from app.services.price_ranges import PriceRanges
from app.services.quotes import QuoteService

FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
settings = get_settings()
if settings.host not in {"127.0.0.1", "localhost", "::1"}:
    raise RuntimeError("Tradely is private by default. HOST must remain localhost/127.0.0.1/::1.")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Keep the bound worker and its journal scoped to this lifespan.
    fallback_jobs = getattr(app.state, "research_jobs", None)
    app.state.research_jobs = ResearchJobs(getattr(app.state.db, "file_path", None))
    if settings.analytics_snapshot_retention_enabled:
        try:
            optimize_database(
                app.state.db,
                keep_per_series=settings.analytics_snapshot_retention_per_series,
                vacuum_enabled=settings.maintenance_vacuum_on_startup,
                min_free_bytes=settings.maintenance_vacuum_min_free_bytes,
            )
        except Exception:
            logging.getLogger(__name__).exception("Startup database maintenance failed")
    if settings.backup_on_startup:
        app.state.backup_manager.maybe_backup("startup")
    if settings.market_watchlist_sync_enabled:
        app.state.analytics_precompute.enqueue_watchlist(periodic=True)
        app.state.analytics_precompute.start()
    if settings.market_stream_enabled:
        app.state.market_stream.start()
    app.state.news_service.start()
    app.state.event_worker = EventWorker(app.state.db, app.state.market_service, settings)
    app.state.event_worker.start()
    try:
        yield
    finally:
        app.state.market_stream.stop()
        app.state.market_service.stop_requests()
        app.state.event_worker.close()
        app.state.research_jobs.close()
        if fallback_jobs is None:
            del app.state.research_jobs
        else:
            app.state.research_jobs = fallback_jobs
        app.state.analytics_precompute.stop()
        app.state.news_service.close()
        if settings.maintenance_checkpoint_on_shutdown:
            try:
                checkpoint(app.state.db)
            except Exception:
                logging.getLogger(__name__).exception("Shutdown checkpoint failed")
        if settings.backup_on_shutdown:
            app.state.backup_manager.maybe_backup("shutdown")
        app.state.quote_service.shutdown()
        app.state.market_service.close()
        binance_futures = getattr(app.state, "binance_futures", None)
        if binance_futures is not None:
            binance_futures.close()


def create_http_app() -> FastAPI:
    """Build an independent HTTP stack. Bind services before starting the lifespan."""
    app = FastAPI(
        title="Tradely API",
        version="0.1.0",
        description="Private, single-user quantitative market analysis. No AI, paper trading or order execution.",
        lifespan=lifespan,
    )
    app.add_middleware(GZipMiddleware, minimum_size=4096, compresslevel=3)
    app.add_middleware(LocalAccessMiddleware)
    app.state.settings = settings
    app.state.research_jobs = ResearchJobs()
    app.include_router(router)
    app.include_router(market_intelligence_router)
    app.include_router(indicator_router)
    app.include_router(event_router)
    app.include_router(news_router)
    app.include_router(backup_router)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_, error: RequestValidationError) -> JSONResponse:
        # FastAPI's default response echoes submitted values, including ledger data.
        detail = [{"loc": item["loc"], "type": item["type"]} for item in error.errors()]
        return JSONResponse({"detail": detail}, status_code=422)

    app.mount(
        "/assets", StaticFiles(directory=FRONTEND_DIST / "assets", check_dir=False), name="assets"
    )

    @app.get("/", include_in_schema=False)
    def home():
        index = FRONTEND_DIST / "index.html"
        if index.is_file():
            return FileResponse(index)
        return JSONResponse(
            status_code=503,
            content={
                "detail": "React production build is unavailable. Run the frontend build or use the Vite development server."
            },
        )

    @app.api_route(
        "/api/{full_path:path}",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        include_in_schema=False,
    )
    def api_not_found(full_path: str):
        return JSONResponse(status_code=404, content={"detail": "Not Found"})

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa_fallback(full_path: str):
        """Serve the SPA for client-side routes."""
        candidate = (FRONTEND_DIST / full_path).resolve()
        if full_path and candidate.is_file() and FRONTEND_DIST.resolve() in candidate.parents:
            return FileResponse(candidate)
        return home()

    return app


app = create_http_app()
app.state.db = Database(settings.database_file)
app.state.market_service = MarketService(settings, app.state.db)
app.state.binance_futures = BinanceFuturesPublic()
app.state.instrument_resolver = InstrumentResolver(settings, app.state.db, app.state.market_service)
app.state.quote_service = QuoteService(settings, app.state.market_service, app.state.db)
app.state.price_ranges = PriceRanges(app.state.market_service, app.state.quote_service)
app.state.analytics_precompute = AnalyticsPrecompute(app.state.db, app.state.market_service)
app.state.market_stream = MarketStream(
    app.state.db,
    app.state.market_service,
    app.state.analytics_precompute,
    app.state.quote_service,
)
app.state.news_service = NewsService(app.state.db, app.state.instrument_resolver, settings)
app.state.backup_manager = BackupManager(app.state.db, settings)
