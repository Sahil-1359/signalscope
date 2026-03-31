import asyncio
from app.database import connect_mongodb, disconnect_mongodb, get_collection, COLLECTIONS

async def run():
    await connect_mongodb()
    try:
        col = get_collection(COLLECTIONS["reports"])
        # get last report
        report = await col.find({}).sort("created_at", -1).limit(1).to_list(1)
        if not report: 
            print("No report found.")
            return
        
        r = report[0]
        # To find eval_error, we can check the agenttrace if present
        print(f"Status: {r.get('status')}")
        
        # let's look at the actual pipeline log!
        print("\n\n-- Errors --")
        for k, v in r.items():
            if k == 'agent_trace':
                for t in v:
                    if t.get('agent') == 'eval_agent':
                        print("EVAL TRACE:", t)
            if k == 'output':
                 pass # Too long
    finally:
        await disconnect_mongodb()

if __name__ == "__main__":
    asyncio.run(run())
