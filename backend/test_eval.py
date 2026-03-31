import asyncio
from app.agents.eval_agent import EvalAgent
from app.agents.base import AgentInput
from app.database import connect_mongodb, disconnect_mongodb, get_collection, COLLECTIONS

async def test():
    await connect_mongodb()
    col = get_collection(COLLECTIONS["reports"])
    report = await col.find({}).sort("created_at", -1).limit(1).to_list(1)
    
    # We don't have the original agent inputs natively, we have to fake it.
    # Actually, we can just look at the Python file again and spot the bug.
    
    await disconnect_mongodb()
