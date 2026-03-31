import asyncio, json, httpx

try:
    from datasets import Dataset
    from ragas import evaluate
    from ragas.metrics import faithfulness, answer_relevancy, context_recall, context_precision
    from ragas.llms import LangchainLLMWrapper
    from langchain_community.llms import Ollama
    from langchain_ollama import ChatOllama
    
    ragas_llm = LangchainLLMWrapper(ChatOllama(model="llama3.2"))
    faithfulness.llm = ragas_llm
    answer_relevancy.llm = ragas_llm
    context_recall.llm = ragas_llm
    context_precision.llm = ragas_llm
    RAGAS_AVAILABLE = True
except ImportError as e:
    print(f"RAGAS import failed: {e}")
    RAGAS_AVAILABLE = False

QUERY_URL = "http://localhost:8000/api/query"
TEST_FILE = "evals/test_queries.json"

async def run_single_query(client, question: str, token: str) -> dict:
    resp = await client.post(
        QUERY_URL,
        json={"query": question, "use_web_search": False, "fast_mode": True},
        headers={"Authorization": f"Bearer {token}"},
        timeout=300.0
    )
    if resp.status_code != 200:
        print(f"Server error: {resp.text}")
        return {"answer": "", "contexts": []}

    data = resp.json()
    report = data.get("final_report", {})
    return {
        "answer": report.get("summary", ""),
        "contexts": [
            c.get("content", "")
            for c in report.get("evidence_cards", [])[:5]
        ]
    }

async def collect_results(queries: list) -> list:
    results = []
    async with httpx.AsyncClient() as client:
        # Auth First
        auth_resp = await client.post("http://localhost:8000/api/auth/login", json={"username": "testuser", "password": "testpass123"})
        token = auth_resp.json().get("access_token")

        # Run sequentially because Ollama on local can only handle 1 compute stream effectively
        for q in queries:
            print(f"Running: {q['question'][:60]}...")
            try:
                result = await run_single_query(
                    client, q["question"], token
                )
                results.append({
                    "question": q["question"],
                    "answer": result["answer"],
                    "contexts": result["contexts"],
                    "ground_truth": q["ground_truth"]
                })
            except Exception as e:
                print(f"  FAILED: {e}")
                results.append({
                    "question": q["question"],
                    "answer": "",
                    "contexts": [],
                    "ground_truth": q["ground_truth"]
                })
    return results

def run_ragas(results: list) -> dict:
    if not RAGAS_AVAILABLE:
        return {
            "faithfulness": 0.0,
            "answer_relevancy": 0.0,
            "context_recall": 0.0,
            "context_precision": 0.0
        }
    
    try:
        dataset = Dataset.from_list(results)
        scores = evaluate(
            dataset,
            metrics=[
                faithfulness,
                answer_relevancy,
                context_recall,
                context_precision
            ]
        )
        return scores
    except Exception as e:
        print(f"Evaluate failed: {e}")
        return {
            "faithfulness": 0.0,
            "answer_relevancy": 0.0,
            "context_recall": 0.0,
            "context_precision": 0.0
        }

if __name__ == "__main__":
    with open(TEST_FILE) as f:
        queries = json.load(f)

    print(f"Running {len(queries)} eval queries...")
    results = asyncio.run(collect_results(queries))

    print("Scoring with RAGAS...")
    scores = run_ragas(results)

    output = {
        "scores": {k: round(float(v), 4) for k, v in scores.items()},
        "per_query": results
    }

    with open("evals/eval_report.json", "w") as f:
        json.dump(output, f, indent=2)

    print("\n=== RAGAS SCORES ===")
    for metric, score in output["scores"].items():
        bar = "#" * int(score * 20)
        print(f"{metric:<22} {score:.4f}  [{bar:<20}]")
