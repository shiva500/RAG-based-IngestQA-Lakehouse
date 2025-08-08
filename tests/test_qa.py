import requests

resp = requests.post(
    "http://localhost:8000/qa",
    json={"query": "What does the raw data contain?", "top_k": 3},
    timeout=120
)
resp.raise_for_status()
data = resp.json()
print("Answer:\n", data["answer"])
print("\nContexts:")
for ctx in data["contexts"]:
    print("-", ctx)
