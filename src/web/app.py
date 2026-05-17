"""
MADO Web Dashboard - Flask-based visualization of multi-agent pipeline results.
Demo available at: http://localhost:5000
"""

import json
import os
import logging
from pathlib import Path

from flask import Flask, render_template, request, jsonify

from ..llm import LLMClient, TokenTracker
from ..orchestrator import Orchestrator, PipelineResult
from ..agents import AgentReport

logger = logging.getLogger("mado.web")

app = Flask(__name__)

TRACKER = TokenTracker(log_file=os.path.join(os.path.dirname(__file__), "..", "..", "token_usage.log"))


def _make_llm():
    return LLMClient(
        provider=os.getenv("MADO_PROVIDER", "anthropic"),
        model=os.getenv("MADO_MODEL", "claude-sonnet-4-6"),
        api_key=os.getenv("ANTHROPIC_API_KEY", ""),
        base_url=os.getenv("ANTHROPIC_BASE_URL", "https://api.anthropic.com"),
        tracker=TRACKER,
    )


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/analyze", methods=["POST"])
def analyze():
    """Run the multi-agent pipeline on provided code."""
    data = request.get_json()
    code = data.get("code", "")
    language = data.get("language", "python")
    file_path = data.get("file_path", "stdin")

    if not code.strip():
        return jsonify({"error": "No code provided"}), 400

    if len(code) > 100_000:
        return jsonify({"error": f"Code too large: {len(code)} chars (max 100k)"}), 400

    try:
        llm = _make_llm()
        orch = Orchestrator(llm, max_parallel=2)
        result = orch.analyze_file(file_path=file_path, code=code, language=language)
        return jsonify(result.to_dict())
    except Exception as e:
        logger.exception("Analysis failed")
        return jsonify({"error": str(e)}), 500


@app.route("/api/stats")
def stats():
    """Return current token usage statistics."""
    return jsonify({
        "total_tokens": TRACKER.total_tokens,
        "total_requests": len(TRACKER.records),
        "summary": TRACKER.summary(),
    })


@app.route("/api/health")
def health():
    """Health check endpoint."""
    return jsonify({
        "status": "ok",
        "provider": os.getenv("MADO_PROVIDER", "anthropic"),
        "model": os.getenv("MADO_MODEL", "claude-sonnet-4-6"),
    })


def main():
    logging.basicConfig(level=logging.INFO)
    port = int(os.getenv("PORT", 5000))
    print(f"\n  MADO Dashboard → http://localhost:{port}\n")
    app.run(host="0.0.0.0", port=port, debug=True)


if __name__ == "__main__":
    main()
