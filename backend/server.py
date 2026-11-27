import os
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

load_dotenv(Path(__file__).resolve().parent / ".env")

from lib import db
from routers import expenses, settings, trips, usage
from seed import seed

api_router = APIRouter(prefix="/api")
api_router.include_router(expenses.router)
api_router.include_router(trips.router)
api_router.include_router(settings.router)
api_router.include_router(usage.router)


@api_router.get("/status")
async def status():
    return {"status": "ok", "service": "Ember Ledger"}


@asynccontextmanager
async def lifespan(_: FastAPI):
    await seed()
    yield
    if hasattr(db.store, "client"):
        db.store.client.close()


app = FastAPI(title="Ember Ledger API", lifespan=lifespan)
cors_origins = [
    origin.strip()
    for origin in os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(api_router)
