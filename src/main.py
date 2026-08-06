from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI

from src.adapters.api.v1.routes import router
from src.config import configure_logging

configure_logging()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # One AsyncClient for the whole app lifetime: pools/reuses TCP+TLS
    # connections to ENTSO-E across requests instead of paying a fresh
    # handshake for every fetch (see EntsoEClient._request).
    async with httpx.AsyncClient(timeout=30.0) as http_client:
        app.state.entsoe_http_client = http_client
        yield


app = FastAPI(title="Entso-E Day-Ahead Market Data Service", lifespan=lifespan)
app.include_router(router, prefix="/api/v1")


@app.get("/health")
async def health_check():
    return {"status": "ok!"}
