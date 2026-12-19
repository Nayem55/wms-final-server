"""Manager-style battery (round 1) for the Inventory Assistant.

Run inside the backend container from the repo root:
    docker compose exec -T backend python manager_battery.py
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
    ("Daily stock checks", [
        "How much stock do we have in total?",
        "What's in Warehouse A?",
        "Product C stock?",
        "Do we have any products running out?",
        "Which warehouse has the most Product B?",
        "Show stock for PROD-B-002",
    ]),
    ("Historical balances", [
        "What was the stock of Product A on 2026-09-22?",
        "and Product B on 2026-09-22?",
        "What about 2026-09-20?",
    ]),
    ("Movements", [
        "Show all movements",
        "only stock in",
        "total stock in this year",
        "Who moved stock recently?",
        "movements by Admin",
        "value of movements in September",
        "average stock out",
    ]),
    ("Pending and statuses", [
        "Anything waiting for approval?",
        "Show pending transfers",
    ]),
    ("Transfers", [
        "Did we transfer any stock between warehouses?",
        "total transfers this month",
    ]),
    ("Corrections and follow-ups", [
        "show stock for Product A",
        "no, just Warehouse B",
        "and what was it on 2026-09-21?",
    ]),
    ("General knowledge", [
        "What's the difference between stock in and stock out?",
        "How do I add new stock?",
    ]),
    ("Nonsense and edges", [
        "asdfghjkl",
        "show me everything you have",
        "show me the stock for Product A and Product B in Warehouse A and Warehouse B as of last month",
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
