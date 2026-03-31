import asyncio
import json
from app.database import connect_mongodb, disconnect_mongodb, get_collection, COLLECTIONS

async def read_report():
    await connect_mongodb()
    try:
        col = get_collection(COLLECTIONS["reports"])
        report = await col.find({}).sort("created_at", -1).limit(1).to_list(1)
        if report:
            r = report[0]
            print(json.dumps({
                "query": r.get("query"),
                "status": r.get("status"),
                "output": r.get("output", {})
            }, indent=2, default=str))
    finally:
        await disconnect_mongodb()

if __name__ == "__main__":
    asyncio.run(read_report())
