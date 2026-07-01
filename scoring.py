"""
scoring.py — confidence scoring for Provenance Guard (Milestone 4).

Combines the two independent detection signals into a single confidence score
and an attribution category. This module is deliberately decoupled from
signals.py: it receives already-computed signal dicts as arguments and never
calls the signals itself, which keeps the combining logic testable in isolation.
"""

# Signal weights. The LLM signal reasons over meaning and carries more weight;
# the stylometric signal is corroborating structural evidence. Sum to 1.0.
LLM_WEIGHT = 0.65
STYLOMETRIC_WEIGHT = 0.35

# Attribution thresholds (see planning.md Section 2). Asymmetric by design:
# the bar for asserting "likely_ai" is higher than for "likely_human".
LIKELY_AI_THRESHOLD = 0.75
LIKELY_HUMAN_THRESHOLD = 0.35

# Number of decimal places the combined confidence is rounded to.
CONFIDENCE_PRECISION = 4


def compute_confidence(llm_result: dict, stylometric_result: dict) -> dict:
    """Combine two signal results into a confidence score and attribution.

    Expects:
      llm_result          -> dict with "ai_probability"
      stylometric_result  -> dict with "stylometric_ai_probability"

    If either signal failed (an "error" key is present, or its score is None),
    returns a structured error result rather than attempting to combine.
    """
    llm_score = llm_result.get("ai_probability")
    stylometric_score = stylometric_result.get("stylometric_ai_probability")

    # Edge case: a failed signal must not be combined into a real verdict.
    if (
        "error" in llm_result
        or "error" in stylometric_result
        or llm_score is None
        or stylometric_score is None
    ):
        return {
            "confidence": None,
            "attribution": "error",
            "llm_score": None,
            "stylometric_score": None,
            "error": "one or more signals failed",
        }

    # Weighted average of the two independent signals.
    combined = (LLM_WEIGHT * llm_score) + (STYLOMETRIC_WEIGHT * stylometric_score)

    # Map the combined score onto an attribution category.
    if combined >= LIKELY_AI_THRESHOLD:
        attribution = "likely_ai"
    elif combined <= LIKELY_HUMAN_THRESHOLD:
        attribution = "likely_human"
    else:
        attribution = "uncertain"

    return {
        "confidence": round(combined, CONFIDENCE_PRECISION),
        "attribution": attribution,
        "llm_score": llm_score,
        "stylometric_score": stylometric_score,
    }
