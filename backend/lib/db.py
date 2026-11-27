import asyncio
import json
import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

DATA_PATH = Path(os.getenv("LEDGER_DATA_PATH", Path(__file__).resolve().parents[1] / "data.json"))
MONGO_URL = os.getenv("MONGO_URL")
DB_NAME = os.getenv("DB_NAME", "ember_ledger")


class JsonStore:
    """Durable local store used when no MongoDB URL is configured."""

    def __init__(self, path: Path):
        self.path = path
        self.receipts_path = path.parent / "receipts"
        self.lock = asyncio.Lock()

    async def _read(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"expenses": [], "trips": [], "settings": {}}
        return await asyncio.to_thread(self._read_sync)

    def _read_sync(self) -> dict[str, Any]:
        with self.path.open(encoding="utf-8") as file:
            data = json.load(file)
        return {
            "expenses": data.get("expenses", []),
            "trips": data.get("trips", data.get("mileage", [])),
            "settings": data.get("settings", {}),
        }

    async def _write(self, data: dict[str, Any]) -> None:
        await asyncio.to_thread(self._write_sync, data)

    def _write_sync(self, data: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        with temporary.open("w", encoding="utf-8") as file:
            json.dump(data, file, ensure_ascii=False, default=str, indent=2)
        temporary.replace(self.path)

    async def list(self, collection: str) -> list[dict[str, Any]]:
        async with self.lock:
            return (await self._read())[collection]

    async def get(self, collection: str, item_id: str) -> dict[str, Any] | None:
        async with self.lock:
            return next(
                (item for item in (await self._read())[collection] if item.get("id") == item_id),
                None,
            )

    async def insert(self, collection: str, item: dict[str, Any]) -> None:
        async with self.lock:
            data = await self._read()
            data[collection].append(item)
            await self._write(data)

    async def replace(self, collection: str, item_id: str, item: dict[str, Any]) -> bool:
        async with self.lock:
            data = await self._read()
            for index, current in enumerate(data[collection]):
                if current.get("id") == item_id:
                    data[collection][index] = item
                    await self._write(data)
                    return True
            return False

    async def delete(self, collection: str, item_id: str) -> bool:
        async with self.lock:
            data = await self._read()
            remaining = [item for item in data[collection] if item.get("id") != item_id]
            if len(remaining) == len(data[collection]):
                return False
            data[collection] = remaining
            await self._write(data)
            return True

    async def get_setting(self, key: str) -> dict[str, Any] | None:
        async with self.lock:
            return (await self._read())["settings"].get(key)

    async def set_setting(self, key: str, value: dict[str, Any]) -> None:
        async with self.lock:
            data = await self._read()
            data["settings"][key] = value
            await self._write(data)

    async def save_receipt(
        self, receipt_id: str, filename: str, content: bytes, mime_type: str, extension: str
    ) -> str:
        await asyncio.to_thread(self._save_receipt_sync, receipt_id, content)
        return receipt_id

    def _save_receipt_sync(self, receipt_id: str, content: bytes) -> None:
        self.receipts_path.mkdir(parents=True, exist_ok=True)
        (self.receipts_path / f"{receipt_id}.blob").write_bytes(content)

    async def read_receipt(self, receipt_id: str) -> bytes | None:
        return await asyncio.to_thread(self._read_receipt_sync, receipt_id)

    def _read_receipt_sync(self, receipt_id: str) -> bytes | None:
        path = self.receipts_path / f"{receipt_id}.blob"
        return path.read_bytes() if path.is_file() else None

    async def delete_receipt(self, receipt_id: str) -> None:
        await asyncio.to_thread(self._delete_receipt_sync, receipt_id)

    def _delete_receipt_sync(self, receipt_id: str) -> None:
        path = self.receipts_path / f"{receipt_id}.blob"
        if path.is_file():
            path.unlink()


class MongoStore:
    def __init__(self, url: str, name: str):
        from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorGridFSBucket

        self.client = AsyncIOMotorClient(url, serverSelectionTimeoutMS=5000)
        self.db = self.client[name]
        self.receipts = AsyncIOMotorGridFSBucket(self.db, bucket_name="receipts")

    async def ensure_indexes(self) -> None:
        await self.db.expenses.create_index("id", unique=True, name="expense_id")
        await self.db.expenses.create_index("tax_year", name="expense_tax_year")
        await self.db.expenses.create_index(
            "file_hash",
            unique=True,
            name="expense_file_hash",
            partialFilterExpression={"file_hash": {"$type": "string"}},
        )
        await self.db.trips.create_index("id", unique=True, name="trip_id")
        await self.db.trips.create_index("tax_year", name="trip_tax_year")
        await self.db.settings.create_index("key", unique=True, name="setting_key")

    async def list(self, collection: str) -> list[dict[str, Any]]:
        return await self.db[collection].find({}, {"_id": 0}).to_list(None)

    async def get(self, collection: str, item_id: str) -> dict[str, Any] | None:
        return await self.db[collection].find_one({"id": item_id}, {"_id": 0})

    async def insert(self, collection: str, item: dict[str, Any]) -> None:
        await self.db[collection].insert_one(item)

    async def replace(self, collection: str, item_id: str, item: dict[str, Any]) -> bool:
        result = await self.db[collection].replace_one({"id": item_id}, item, upsert=False)
        return result.matched_count > 0

    async def delete(self, collection: str, item_id: str) -> bool:
        result = await self.db[collection].delete_one({"id": item_id})
        return result.deleted_count > 0

    async def get_setting(self, key: str) -> dict[str, Any] | None:
        item = await self.db.settings.find_one({"key": key}, {"_id": 0})
        return item.get("value") if item else None

    async def set_setting(self, key: str, value: dict[str, Any]) -> None:
        await self.db.settings.update_one({"key": key}, {"$set": {"value": value}}, upsert=True)

    async def save_receipt(
        self, receipt_id: str, filename: str, content: bytes, mime_type: str, extension: str
    ) -> str:
        return str(
            await self.receipts.upload_from_stream(
                filename,
                content,
                metadata={"content_type": mime_type},
            )
        )

    async def read_receipt(self, receipt_id: str) -> bytes | None:
        from bson import ObjectId

        try:
            stream = await self.receipts.open_download_stream(ObjectId(receipt_id))
        except Exception as error:
            from gridfs.errors import NoFile

            if isinstance(error, (NoFile, ValueError)):
                return None
            raise
        return await stream.read()

    async def delete_receipt(self, receipt_id: str) -> None:
        from bson import ObjectId
        from gridfs.errors import NoFile

        try:
            await self.receipts.delete(ObjectId(receipt_id))
        except (NoFile, ValueError):
            return


store = MongoStore(MONGO_URL, DB_NAME) if MONGO_URL else JsonStore(DATA_PATH)
