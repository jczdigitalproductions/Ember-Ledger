import json

from fastapi import APIRouter
from fastapi.responses import Response

from lib import usage

router = APIRouter(prefix="/usage", tags=["usage"])


@router.get("")
async def usage_summary(recent: int = 25):
    """Muse Ember spend, token totals, and the most recent trace rows."""
    return await usage.summary(max(0, min(recent, 500)))


@router.get("/trace.jsonl")
async def usage_trace():
    """The full prompt/token trace: one JSON line per Muse Ember call."""
    rows = await usage.rows()
    body = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    return Response(
        content=body,
        media_type="application/x-ndjson",
        headers={"Content-Disposition": 'attachment; filename="muse_trace.jsonl"'},
    )
