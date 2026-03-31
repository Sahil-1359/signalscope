import asyncio
from app.database import connect_mongodb, disconnect_mongodb, get_collection, COLLECTIONS

async def run():
    await connect_mongodb()
    try:
        col = get_collection(COLLECTIONS["reports"])
        report = await col.find({}).sort("created_at", -1).limit(1).to_list(1)
        if not report: 
            print("No report found.")
            return
        r = report[0]
        out = r.get("output", {})
        print("--- CLAIMS ---")
        for f in out.get("key_findings", []):
            if isinstance(f, dict):
                print(f.get("finding", f))
            else:
                print(f)
                
        print("\n--- CONFIDENCE ---")
        print(out.get("confidence_overall", "N/A"))
        
        print("\n--- GAPS ---")
        for g in out.get("gaps", []):
            print(g)
            
        print("\n--- CHUNKS SURVIVING DEDUPLICATION ---")
        print(len(r.get("chunk_ids_used", [])))

    finally:
        await disconnect_mongodb()

if __name__ == "__main__":
    asyncio.run(run())
