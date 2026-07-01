"""
app.py — Flask entry point for Provenance Guard.

Milestone 4: both detection signals are wired in and combined into a real
confidence score via compute_confidence.
  POST /submit  — runs Signal 1 (LLM) + Signal 2 (stylometric), returns
                  combined confidence, attribution, and placeholder label.
  GET  /log     — returns recent audit-log entries.
"""

import uuid

from flask import Flask, jsonify, request

from audit_log import get_log, write_log_entry
from scoring import compute_confidence
from signals import score_llm_signal, score_stylometric_signal
from labels import generate_label
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

app = Flask(__name__)
limiter = Limiter(
    get_remote_address,
    app=app,
    default_limits=[],
    storage_uri="memory://",
)


@app.route("/submit", methods=["POST"])
@limiter.limit("10 per minute;100 per day")
def submit():
    """Accept a text submission, score it with both signals, and record it.

    Expected JSON body: {"text": str, "creator_id": str}.
    Generates a unique content_id so later steps (real signals, audit records,
    appeals) have a stable identity to attach to.
    """
    data = request.get_json(silent=True) or {}
    text = data.get("text")
    creator_id = data.get("creator_id")

    content_id = str(uuid.uuid4())

    # Run both independent signals on the raw text, then combine.
    llm_result = score_llm_signal(text)  # Signal 1: Groq LLM
    stylometric_result = score_stylometric_signal(text)  # Signal 2: stylometry
    scoring_result = compute_confidence(llm_result, stylometric_result)

    # If either signal failed, no real classification happened — return 502 and
    # deliberately write nothing to the audit log, so the log never contains a
    # decision that was never actually made.
    if scoring_result["attribution"] == "error":
        return (
            jsonify(
                {
                    "error": "Detection signal unavailable",
                    "details": scoring_result.get("error", "unknown error"),
                }
            ),
            502,
        )

    attribution = scoring_result["attribution"]
    confidence = scoring_result["confidence"]

    # Real, audience-facing label text is a Milestone 5 concern.
    label = generate_label(attribution)

    # Record the decision before responding (write_log_entry stamps the time).
    write_log_entry(
        {
            "content_id": content_id,
            "creator_id": creator_id,
            "attribution": attribution,
            "confidence": confidence,
            "llm_score": scoring_result["llm_score"],
            "stylometric_score": scoring_result["stylometric_score"],
            "status": "classified",
        }
    )

    return jsonify(
        {
            "content_id": content_id,
            "attribution": attribution,
            "confidence": confidence,
            "label": label,
            "llm_score": scoring_result["llm_score"],
            "stylometric_score": scoring_result["stylometric_score"],
        }
    )


@app.route("/appeal", methods=["POST"])
def appeal():
    """Accept a creator's appeal against a prior classification.

    Expected JSON body: {"content_id": str, "creator_reasoning": str}.
    Looks up the original decision in the audit log; if found, appends a new
    appeal entry (the original is never modified). The log file is the only
    storage.
    """
    data = request.get_json(silent=True) or {}
    content_id = data.get("content_id")
    creator_reasoning = data.get("creator_reasoning")

    # 1. Locate the original classification record by content_id. Prefer an
    #    entry that carries an attribution (the classification record) so a
    #    prior appeal entry for the same id doesn't shadow the original.
    entries = get_log(limit=1000)
    matched = None
    for entry in entries:
        if entry.get("content_id") == content_id and "attribution" in entry:
            matched = entry
            break

    if matched is None:
        return jsonify({"error": "content_id not found"}), 404

    # 2. Append a new appeal entry — the original record is left untouched, as
    #    it is the evidence a human reviewer needs. Timestamp is added by
    #    write_log_entry.
    write_log_entry(
        {
            "event_type": "appeal",
            "content_id": content_id,
            "creator_reasoning": creator_reasoning,
            "status": "under_review",
            "original_attribution": matched.get("attribution"),
            "original_confidence": matched.get("confidence"),
        }
    )

    # 3. Confirm receipt to the creator.
    return jsonify(
        {
            "content_id": content_id,
            "status": "under_review",
            "message": "Your appeal has been received and is under review.",
        }
    )


@app.route("/log", methods=["GET"])
def log():
    """Return the most recent audit-log entries."""
    return jsonify({"entries": get_log()})


if __name__ == "__main__":
    # Debug server for local development only.
    app.run(debug=True, port=5000)
