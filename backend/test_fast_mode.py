import requests, json

print("1. Fetching session token...")
login_resp = requests.post("http://localhost:8000/api/auth/login", json={"username":"testuser","password":"testpass123"})
if login_resp.status_code != 200:
    print("Login failed:", login_resp.text)
    exit(1)
token = login_resp.json().get("access_token")

print("2. Initiating Fast-Mode Query Stream...")
headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
payload = {
    "query": "What are the core simulated cyber attacks in the paper against the power grid?",
    "use_web_search": False,
    "fast_mode": True
}

try:
    with requests.post("http://localhost:8000/api/query/stream", headers=headers, json=payload, stream=True) as r:
        if r.status_code != 200:
            print("Query stream error:", r.status_code, r.text)
        
        for line in r.iter_lines():
            if line:
                line_str = line.decode('utf-8')
                if line_str.startswith("data: "):
                    content = line_str[6:]
                    try:
                        data = json.loads(content)
                        typ = data.get("type")
                        if typ == "progress":
                            print(f"[  STREAM  ] {data.get('stage')}: {data.get('message')}")
                        elif typ == "complete":
                            print("\n" + "="*50)
                            print("FINAL INTELLIGENCE REPORT:")
                            print("="*50)
                            print(json.dumps(data.get("report", {}), indent=2))
                            trace = [t.get('agent') for t in data.get("agent_trace", [])]
                            print(f"\n=> Status: {data.get('status')} | Agents Used: {trace}")
                        elif typ == "error":
                            print(f"[  ERROR   ] {data.get('failed_agent')}: {data.get('message')}")
                        else:
                            pass
                    except json.JSONDecodeError:
                        pass
except Exception as e:
    print("Exception running test:", str(e))
