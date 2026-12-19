"""Manager-style battery (round 2) for the Inventory Assistant.

Run inside the backend container from the repo root:
    docker compose exec -T backend python manager_battery2.py
"""
import json
import urllib.request

BASE = "http://127.0.0.1:5000"


def call(path, payload=None, token=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        BASE + path,
        data=data,
        method="POST" if data else "GET",
        headers={"Content-Type": "application/json"},
    )
    if token:
        req.add_header("Authorization", "Token " + token)
    with urllib.request.urlopen(req, timeout=180) as resp:
        return json.loads(resp.read().decode())


login = call("/api/v1/auth/login/", {"phone_number": "admin@gmail.com", "password": "admin"})
token = login["token"]

SESSIONS = [
    ("Months and values", [
        "value of movements in September",
        "movements in October",
        "who handled the movements in September?",
        "show stock for Product A as of September",
        "show movements in September 2025",
    ]),
    ("Comparisons and low stock", [
        "Which warehouse has the most Product B?",
        "which warehouse has the most stock",
        "Which warehouse has the least stock?",
        "Do we have any products running out?",
        "products running low in Warehouse A",
    ]),
    ("Approvals, transfers, everything", [
        "Anything waiting for approval?",
        "Is anything awaiting approval?",
        "Did we transfer any stock between warehouses?",
        "show me everything you have",
        "value of stock for Product A",
    ]),
    ("Follow-ups and language edges", [
        "show stock for Product A",
        "what about September?",
        "may we check stock",
        "show movements in May",
        "list the products",
    ]),
]

for session_name, questions in SESSIONS:
    print(f"\n===== {session_name} =====", flush=True)
    history = []
    previous_question = ""
    for message in questions:
        result = call(
            "/api/v1/inventory/assistant/",
            {
                "question": message,
                "page": 1,
                "previous_question": previous_question,
                "resolved_lookup": "",
                "history": history,
            },
            token,
        )
        kind = result.get("kind")
        text = (result.get("message") or "").replace("\n", " ")
        print(f"\nQ: {message}", flush=True)
        print(f"  [{kind}] {text[:240]}", flush=True)
        for table in result.get("tables") or []:
            print(f"  <{table['title']}> cols={table['columns']}", flush=True)
            for row in table["rows"][:6]:
                print(f"     {row}", flush=True)
        if kind == "inventory":
            previous_question = result.get("resolved_lookup") or message
        history.append({"role": "user", "content": message[:1200]})
        if result.get("message"):
            history.append({"role": "assistant", "content": result["message"][:1200]})
        history = history[-6:]
