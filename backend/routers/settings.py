from fastapi import APIRouter

from lib import db
from models.expense import TaxSettings

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("/tax", response_model=TaxSettings)
async def get_tax_settings():
    return TaxSettings(**(await db.store.get_setting("tax") or {}))


@router.put("/tax", response_model=TaxSettings)
async def put_tax_settings(settings: TaxSettings):
    await db.store.set_setting("tax", settings.model_dump())
    return settings
