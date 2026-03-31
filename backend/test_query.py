import asyncio
import json

from app.database import connect_mongodb, disconnect_mongodb
from app.query.service import QueryService

async def test():
    await connect_mongodb()
    try:
        qs = QueryService()
        user_id = "test_user"
        test_session_id = "test_session_123"
        
        print("\n\n=== RUNNING QUERY C (Web Search Test) ===")
        query_c = "What are the latest methods for detecting false data injection attacks in SCADA systems?"
        await qs.process_query(query=query_c, user_id=user_id, session_id=test_session_id, use_web_search=True)
    finally:
        await disconnect_mongodb()

if __name__ == "__main__":
    asyncio.run(test())
