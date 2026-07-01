"""
labels.py — transparency label generation for Provenance Guard (Milestone 5).

Maps an attribution category to the fixed, plain-language sentence a reader on
the platform actually sees. The wording (not just an adjective) differs per
category by design — see planning.md Section 3.
"""

# Fixed label text per attribution category. Keyed by the exact attribution
# strings produced by scoring.compute_confidence.
LABELS = {
    "likely_ai": (
        "This piece shows strong indicators of AI-generated text based on our "
        "analysis. If you wrote this yourself, you can request a review."
    ),
    "likely_human": (
        "This piece shows strong indicators of human authorship based on our "
        "analysis."
    ),
    "uncertain": (
        "Our system couldn't confidently determine whether this piece was "
        "AI-generated or human-written. This reflects genuine ambiguity in the "
        "analysis, not suspicion."
    ),
}

# Fallback for any unrecognized attribution value.
UNAVAILABLE_LABEL = "Attribution status unavailable."


def generate_label(attribution: str) -> str:
    """Return the plain-language transparency label for `attribution`.

    Returns the fallback string if `attribution` is not one of the three
    known categories.
    """
    return LABELS.get(attribution, UNAVAILABLE_LABEL)
