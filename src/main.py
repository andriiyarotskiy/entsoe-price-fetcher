from fastapi import FastAPI

from src.adapters.api.v1.routes import router
from src.config import configure_logging

configure_logging()

app = FastAPI(title="Entso-E Day-Ahead Market Data Service")
app.include_router(router, prefix="/api/v1")
