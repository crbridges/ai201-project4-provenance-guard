"""
Provenance Guard — Flask API.

Endpoints
  POST /submit   classify a piece of text  (rate-limited)
  POST /appeal   contest a classification
  GET  /log      recent audit-log entries   (for grading/docs visibility)
  GET  /queue    appeals currently under review (the reviewer's view)
  GET  /health   liveness check

A submission flows: text -> Signal 1 (LLM) + Signal 2 (stylometry) ->
combined confidence score -> attribution band -> transparency label ->
audit log -> JSON response.
"""

import uuid

from dotenv import load_dotenv
from flask import Flask, jsonify, request
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

import config
import detection
import labels
import scoring
import storage

load_dotenv()  # pull GROQ_API_KEY from .env before any signal runs

app = Flask(__name__)

# In-memory storage_uri is required by Flask-Limiter >= 3.x. Fine for local
# dev / grading; a real deployment would point this at Redis so limits hold
# across multiple worker processes.
limiter = Limiter(
    get_remote_address,
    app=app,
    default_limits=[],
    storage_uri="memory://",
)

storage.init_db()


# --- Error handlers: always return JSON, never HTML ------------------------

@app.errorhandler(429)
def ratelimit_handler(error):
    return jsonify({
        "error": "rate_limit_exceeded",
        "message": "Too many submissions. Please slow down.",
        "limit": str(error.description),
    }), 429


# --- Endpoints -------------------------------------------------------------

@app.route("/submit", methods=["POST"])
@limiter.limit(config.SUBMIT_RATE_LIMITS)
def submit():
    """Classify submitted text. Body: {"text": str, "creator_id": str}."""
    body = request.get_json(silent=True) or {}
    text = (body.get("text") or "").strip()
    creator_id = (body.get("creator_id") or "").strip()

    if not text:
        return jsonify({"error": "missing_field",
                        "message": "'text' is required."}), 400
    if not creator_id:
        return jsonify({"error": "missing_field",
                        "message": "'creator_id' is required."}), 400

    # --- Run both signals ---
    llm_result = detection.llm_signal(text)
    stylometric_result = detection.stylometric_signal(text)

    # --- Combine into a calibrated verdict ---
    result = scoring.score_text(llm_result, stylometric_result)

    # Attach full evidence so the audit log captures *why*, not just *what*.
    result["signals"] = {
        "llm": {
            "score": result["llm_score"],
            "reasoning": llm_result.get("reasoning", ""),
            "available": llm_result.get("available", False),
        },
        "stylometry": {
            "score": result["stylometric_score"],
            "metrics": stylometric_result["metrics"],
        },
    }

    content_id = str(uuid.uuid4())
    label = labels.generate_label(result["attribution"], result["confidence"])

    timestamp = storage.record_submission(content_id, creator_id, text, result)

    return jsonify({
        "content_id": content_id,
        "creator_id": creator_id,
        "attribution": result["attribution"],
        "confidence": result["confidence"],
        "label": label,
        "timestamp": timestamp,
        "status": "classified",
        "signals": result["signals"],
        "score_detail": {
            "combined_p_ai": result["p_ai"],
            "llm_score": result["llm_score"],
            "stylometric_score": result["stylometric_score"],
            "weights": result["weights"],
        },
    }), 200


@app.route("/appeal", methods=["POST"])
def appeal():
    """Contest a classification. Body: {"content_id", "creator_reasoning"}."""
    body = request.get_json(silent=True) or {}
    content_id = (body.get("content_id") or "").strip()
    reasoning = (body.get("creator_reasoning") or "").strip()

    if not content_id:
        return jsonify({"error": "missing_field",
                        "message": "'content_id' is required."}), 400
    if not reasoning:
        return jsonify({"error": "missing_field",
                        "message": "'creator_reasoning' is required."}), 400

    original = storage.file_appeal(content_id, reasoning)
    if original is None:
        return jsonify({"error": "not_found",
                        "message": f"No submission with id {content_id}."}), 404

    return jsonify({
        "content_id": content_id,
        "status": "under_review",
        "message": ("Appeal received. This content is now under review by a "
                    "human moderator. Thank you for the additional context."),
        "original_decision": {
            "attribution": original["attribution"],
            "confidence": original["confidence"],
        },
        "appeal_reasoning": reasoning,
    }), 200


@app.route("/log", methods=["GET"])
def log():
    """Recent audit-log entries. In production this would require auth;
    here it exists for documentation and grading visibility."""
    limit = request.args.get("limit", default=50, type=int)
    return jsonify({"entries": storage.get_recent_log(limit)}), 200


@app.route("/queue", methods=["GET"])
def queue():
    """The appeal reviewer's view: everything currently under review."""
    return jsonify({"under_review": storage.get_appeal_queue()}), 200


@app.route("/", methods=["GET"])
def index():
    """Landing route so the base URL is informative, not a bare 404."""
    return jsonify({
        "service": "Provenance Guard",
        "status": "ok",
        "endpoints": {
            "POST /submit": "Classify text. Body: {text, creator_id}",
            "POST /appeal": "Contest a verdict. Body: {content_id, creator_reasoning}",
            "GET /log": "Recent audit-log entries (?limit=)",
            "GET /queue": "Items currently under review",
            "GET /health": "Liveness check",
        },
        "note": "POST endpoints reject browser GETs with 405 — use curl or Postman.",
    }), 200


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "ok"}), 200


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)
