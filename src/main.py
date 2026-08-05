from fastapi import FastAPI

from src.adapters.api.routes import router
from src.config import configure_logging

configure_logging()

app = FastAPI(title="Entso-E Day-Ahead Market Data Service")
app.include_router(router)
