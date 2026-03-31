import asyncio
import json
from app.agents.orchestrator import AgentOrchestrator
from app.agents.base import AgentInput
from app.database import connect_mongodb, disconnect_mongodb

async def run():
    await connect_mongodb()
    try:
        orch = AgentOrchestrator()
        print("====== TRIGGERING INTENTIONAL JSON ERROR ======")
        query = "What is the SCADA polling behavior?"
        # Run just the reasoning agent with a dummy context
        dummy_input = AgentInput(
            query=query,
            retrieved_chunks=[{"chunk_id": "1", "content": "Fake SCADA poll"}],
        )
        try:
            output = await orch.agents["reasoning_agent"].execute(dummy_input)
            print(f"Agent Status returned: {output.status}")
            print(f"Agent Errors returned: {output.errors}")
        except Exception as e:
            print(f"Exception raised: {e}")
            
    finally:
        await disconnect_mongodb()

if __name__ == "__main__":
    asyncio.run(run())
