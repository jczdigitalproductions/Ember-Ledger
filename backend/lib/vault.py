import mimetypes
from pathlib import Path
from uuid import uuid4

from lib import db


async def store_receipt(content: bytes, filename: str, mime_type: str) -> str:
    extension = Path(filename).suffix.lower()
    if not extension:
        extension = mimetypes.guess_extension(mime_type) or ".bin"
    receipt_id = str(uuid4())
    return await db.store.save_receipt(receipt_id, filename, content, mime_type, extension)


async def read_receipt(receipt_id: str) -> bytes | None:
    return await db.store.read_receipt(receipt_id)


async def delete_receipt(receipt_id: str | None) -> None:
    if receipt_id:
        await db.store.delete_receipt(receipt_id)
