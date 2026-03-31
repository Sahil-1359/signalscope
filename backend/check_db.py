import asyncio
from motor.motor_asyncio import AsyncIOMotorClient

async def check():
    client = AsyncIOMotorClient("mongodb://localhost:27017")
    db = client["signalscope"]
    docs = await db["documents"].find().to_list(length=10)
    print(f"Num documents found: {len(docs)}")
    for d in docs:
        print(d.get("title", ""), d.get("status", ""))
    
loop = asyncio.get_event_loop()
loop.run_until_complete(check())
