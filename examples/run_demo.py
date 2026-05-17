"""
MADO Demo — Quick-start example with built-in sample code.
Run: python examples/run_demo.py
"""

import os
import sys
import json
import logging

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from llm import LLMClient, TokenTracker
from orchestrator import Orchestrator

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("mado.demo")

SAMPLE_FILES = {
    "src/api/user_handler.py": '''
import sqlite3
from flask import request, jsonify

DB = sqlite3.connect("users.db")
API_SECRET = "sk-proj-abc123def456"

def get_user(user_id):
    """Get user by ID — UNSAFE"""
    query = f"SELECT * FROM users WHERE id = {user_id}"
    cursor = DB.execute(query)
    row = cursor.fetchone()
    if row:
        return {"id": row[0], "name": row[1], "email": row[2]}
    return None

def create_user():
    data = request.get_json()
    name = data["name"]
    email = data["email"]
    # XSS vulnerability: name rendered unsanitized
    query = f"INSERT INTO users (name, email) VALUES ('{name}', '{email}')"
    DB.execute(query)
    DB.commit()
    return {"status": "created"}

def delete_user(user_id):
    query = f"DELETE FROM users WHERE id = {user_id}"
    DB.execute(query)
    return {"status": "deleted"}
''',
    "src/utils/auth.py": '''
import hashlib
import time

# Hardcoded credentials
ADMIN_PASSWORD = "admin@2024!"
API_KEY = "mimo-api-key-1234567890"

class AuthManager:
    def __init__(self):
        self.tokens = {}

    def login(self, username, password):
        # Insecure: no rate limiting, weak hash
        h = hashlib.md5(password.encode()).hexdigest()
        token = f"{username}:{h}:{int(time.time())}"
        self.tokens[username] = token
        return token

    def validate(self, token):
        # No expiration check
        return token in self.tokens.values()
''',
    "src/services/data_processor.py": '''
class DataProcessor:
    """Processes user data — complex nested logic."""

    def process_batch(self, items):
        results = []
        for item in items:
            if item.get("type") == "user":
                val = self._process_user(item)
                results.append(val)
            elif item.get("type") == "order":
                val = self._process_order(item)
                results.append(val)
            elif item.get("type") == "report":
                val = self._process_report(item)
                results.append(val)
        return results

    def _process_user(self, item):
        data = item.get("data", {})
        for k, v in data.items():
            if isinstance(v, str) and len(v) > 100:
                data[k] = v[:100]
        return data

    def _process_order(self, item):
        total = 0
        for product in item.get("products", []):
            price = product.get("price", 0)
            qty = product.get("quantity", 1)
            if qty > 0:
                total += price * qty
        return {"order_id": item.get("id"), "total": total}

    def _process_report(self, item):
        # Deeply nested — cyclomatic complexity high
        config = item.get("config", {})
        metrics = config.get("metrics", [])
        out = {}
        for m in metrics:
            if m["type"] == "count":
                out[m["name"]] = len(item.get("data", []))
            elif m["type"] == "sum":
                out[m["name"]] = sum(
                    x.get(m.get("field", "value"), 0)
                    for x in item.get("data", [])
                )
            elif m["type"] == "average":
                vals = [x.get(m.get("field", "value"), 0) for x in item.get("data", [])]
                out[m["name"]] = sum(vals) / len(vals) if vals else 0
        return out
''',
}


def main():
    api_key = os.getenv("ANTHROPIC_API_KEY", "")
    provider = os.getenv("MADO_PROVIDER", "anthropic")
    model = os.getenv("MADO_MODEL", "claude-sonnet-4-6")

    print("=" * 60)
    print("  MADO — Multi-Agent Dev Orchestrator Demo")
    print(f"  Provider: {provider} | Model: {model}")
    print("=" * 60)

    tracker = TokenTracker(log_file="./demo_tokens.log")
    llm = LLMClient(
        provider=provider,
        model=model,
        api_key=api_key,
        tracker=tracker,
    )

    orch = Orchestrator(llm, max_parallel=2)

    print(f"\n  Analyzing {len(SAMPLE_FILES)} files with 3-agent pipeline...\n")

    results = orch.analyze_files(SAMPLE_FILES, language="python")

    print("\n" + "=" * 60)
    for r in results:
        print(f"\n{'🟢' if r.status == 'ok' else '🟡' if r.status == 'warning' else '🔴'} {r.repo_path}")
        print(f"   Status: {r.status} | {r.total_tokens:,} tokens | {r.elapsed_seconds:.1f}s")
        print(f"   Summary: {r.summary}")
        print(f"   Action items: {len(r.consolidated_plan)}")
        for item in r.consolidated_plan[:3]:
            print(f"     [{item['priority']}] {item['description'][:80]}")
        if len(r.consolidated_plan) > 3:
            print(f"     ... and {len(r.consolidated_plan) - 3} more")

    print(f"\n{'=' * 60}")
    print(f"  {tracker.summary()}")
    print(f"  Demo complete. Run web UI: python -m src.web.app")
    print(f"{'=' * 60}")


if __name__ == "__main__":
    main()
