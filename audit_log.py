"""
audit_log.py — append-only audit trail for Provenance Guard.

Storage is a JSON Lines file (one JSON object per line). This keeps the log
human-readable, append-friendly, and trivially parseable line by line, with no
database dependency at this milestone.
"""

import json
import os
from datetime import datetime, timezone

# Log file lives alongside this module so the path is stable regardless of the
# directory the app is launched from.
LOG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "audit_log.jsonl")


def write_log_entry(entry: dict) -> None:
    """Append a single entry to the audit log as one JSON line.

    A UTC timestamp (ISO 8601) is added under "timestamp" if the caller did not
    already supply one, so every record is time-stamped without overwriting an
    intentional value.
    """
    # Copy so we never mutate the caller's dict as a side effect.
    record = dict(entry)
    if "timestamp" not in record:
        record["timestamp"] = datetime.now(timezone.utc).isoformat()

    # Append mode + newline per record = JSON Lines.
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")


def get_log(limit: int = 20) -> list:
    """Return the most recent `limit` entries, newest-last, as a list of dicts.

    Returns an empty list (never raises) if the log file does not exist yet,
    so callers can treat "no log" and "empty log" identically.
    """
    if not os.path.exists(LOG_PATH):
        return []

    entries = []
    with open(LOG_PATH, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue  # tolerate blank lines
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                # Skip a corrupt line rather than failing the whole read.
                continue

    # Most recent `limit` entries, preserving chronological order.
    return entries[-limit:]
