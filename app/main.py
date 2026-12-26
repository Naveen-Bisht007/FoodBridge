from pathlib import Path

from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.database import initialize_database

from app.routers.donations import router as donations_router

import asyncio
import logging

from app.services.expiry import expire_available_donations

logger = logging.getLogger(__name__)

EXPIRY_INTERVAL_SECONDS = 60


async def expiry_scheduler(stop_event: asyncio.Event):
    while not stop_event.is_set():
        try:
            await asyncio.wait_for(
                stop_event.wait(),
                timeout=EXPIRY_INTERVAL_SECONDS,
            )
            break

        except asyncio.TimeoutError:
            pass

        try:
            expired_ids = await asyncio.to_thread(
                expire_available_donations
            )

            if expired_ids:
                logger.info(
                    "Automatically expired donations: %s",
                    expired_ids,
                )

        except Exception:
            logger.exception("Background expiry failed")

@asynccontextmanager
async def lifespan(app: FastAPI):
    initialize_database()

    stop_event = asyncio.Event()

    expiry_task = asyncio.create_task(
        expiry_scheduler(stop_event)
    )

    logger.info("FoodBridge expiry scheduler started")

    try:
        yield

    finally:
        stop_event.set()
        await expiry_task

        logger.info("FoodBridge expiry scheduler stopped")


app = FastAPI(
    title="FoodBridge API",
    description="Intelligent surplus food redistribution platform",
    version="0.1.0",
    lifespan=lifespan
)
app.include_router(donations_router)


@app.get("/")
def home():
    return {
        "project": "FoodBridge",
        "message": "Connecting surplus food with communities in need"
    }


@app.get("/health")
def health_check():
    return {
        "status": "healthy"
    }

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"


@app.get("/dashboard", include_in_schema=False)
def dashboard():
    return FileResponse(FRONTEND_DIR / "index.html")


app.mount(
    "/static",
    StaticFiles(directory=FRONTEND_DIR),
    name="static",
)