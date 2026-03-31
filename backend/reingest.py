import asyncio
import sys
import os

from app.database import get_collection, COLLECTIONS, connect_mongodb, disconnect_mongodb
from app.embeddings.vector_store import get_vector_store
from app.ingestion.routes import _chunk_and_store
from app.config import get_settings

async def rebuild():
    await connect_mongodb()
    try:
        settings = get_settings()
        print("===============================")
        print(f"NEW CONFIGURATION")
        print(f"Chunk Size: {settings.chunk_size}")
        print(f"Chunk Overlap: {settings.chunk_overlap}")
        print("===============================\n")
        
        # Wipe Chroma
        print("[1/4] Wiping ChromaDB collection...")
        vs = get_vector_store()
        try:
            vs.client.delete_collection(settings.chroma_collection_name)
        except Exception as e:
            print(f"Note: Collection may not exist yet or error deleting: {e}")
        
        # Re-init empty collection
        vs._collection = None
        _ = vs.collection
        
        # Wipe Mongo chunks
        print("[2/4] Wiping MongoDB chunks...")
        chunks_col = get_collection(COLLECTIONS["chunks"])
        await chunks_col.delete_many({})
        
        # Re-embed all documents
        print("[3/4] Re-fetching Raw Documents from DB...")
        docs_col = get_collection(COLLECTIONS["documents"])
        docs = await docs_col.find({}).to_list(length=None)
        
        print(f"[4/4] Re-embedding {len(docs)} documents (this may take a minute)...")
        
        for doc in docs:
            doc_id = str(doc["_id"])
            source_id = str(doc.get("source_id", ""))
            content = doc.get("content", "")
            title = doc.get("title", "Untitled")
            
            print(f"      -> Chunking '{title[:40]}'...")
            if not content: continue
            count = await _chunk_and_store(doc_id, source_id, content)
            print(f"         Done: created and embedded {count} chunks.")
            
        print("\n===============================")
        print("SAMPLE CHUNK VERIFICATION:")
        sample = await chunks_col.find_one({})
        if sample:
            print(f"Chunk text ({len(sample['content'])} chars):\n\"{sample['content']}\"")
        else:
            print("Warning: No chunks found!")
        print("===============================")
    finally:
        await disconnect_mongodb()

if __name__ == "__main__":
    asyncio.run(rebuild())
