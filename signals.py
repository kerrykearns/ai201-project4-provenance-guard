"""
signals.py — detection signals for Provenance Guard.

Milestone 3 implements Signal 1 only: an LLM-based authorship classifier backed
by the Groq API (model: llama-3.3-70b-versatile). The function is designed to be
testable in isolation and to fail soft — any API or parsing error is returned as
a structured dict rather than raised.
"""

import json
import math
import os
import re

from dotenv import load_dotenv
from groq import Groq

# Load environment variables from .env (GROQ_API_KEY). The key is never
# hardcoded — it is read from the environment at call time.
load_dotenv()

# Model and decoding settings. A low temperature keeps the JSON output stable
# across repeated calls on the same input.
MODEL = "llama-3.3-70b-versatile"
TEMPERATURE = 0.1

# The model is instructed to return ONLY a JSON object. We still defensively
# strip markdown fences before parsing, since models occasionally add them.
SYSTEM_PROMPT = (
    "You are a text-authorship analyst. You judge whether a passage of text was "
    "most likely written by an AI language model or by a human. Respond with "
    "ONLY a JSON object and nothing else — no markdown formatting, no code "
    "fences, no preamble, no explanation outside the JSON. The object must have "
    'exactly these keys: {"ai_probability": <float between 0.0 and 1.0>, '
    '"reasoning": "<one sentence>"}. ai_probability is your estimated '
    "probability that the text is AI-generated, where 1.0 means almost certainly "
    "AI and 0.0 means almost certainly human."
)


def _strip_code_fences(raw: str) -> str:
    """Remove surrounding markdown code fences (```json ... ``` or ``` ... ```).

    Returns the inner content if a fenced block is found, otherwise the input
    stripped of surrounding whitespace.
    """
    text = raw.strip()
    # Match an optional language tag after the opening fence.
    fence = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, re.DOTALL | re.IGNORECASE)
    if fence:
        return fence.group(1).strip()
    return text


def score_llm_signal(text: str) -> dict:
    """Score `text` for likelihood of being AI-generated using the Groq LLM.

    On success returns: {"ai_probability": float, "reasoning": str}.
    On any failure (missing key, API error, malformed JSON) returns:
    {"ai_probability": None, "reasoning": "", "error": "<description>"}.
    """
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        return {
            "ai_probability": None,
            "reasoning": "",
            "error": "GROQ_API_KEY not found in environment",
        }

    # --- Call the Groq chat completions endpoint --------------------------
    try:
        client = Groq(api_key=api_key)
        completion = client.chat.completions.create(
            model=MODEL,
            temperature=TEMPERATURE,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": text},
            ],
        )
        raw_content = completion.choices[0].message.content
    except Exception as exc:  # network, auth, rate-limit, SDK errors, etc.
        return {
            "ai_probability": None,
            "reasoning": "",
            "error": f"Groq API call failed: {exc}",
        }

    # --- Parse the model output into a dict -------------------------------
    cleaned = _strip_code_fences(raw_content or "")
    try:
        parsed = json.loads(cleaned)
    except (json.JSONDecodeError, TypeError) as exc:
        return {
            "ai_probability": None,
            "reasoning": "",
            "error": f"Could not parse model JSON: {exc}",
        }

    # --- Validate the expected shape --------------------------------------
    if not isinstance(parsed, dict) or "ai_probability" not in parsed:
        return {
            "ai_probability": None,
            "reasoning": "",
            "error": "Model JSON missing 'ai_probability' field",
        }

    # --- Validate ai_probability is a numeric value in [0.0, 1.0] ---------
    ai_probability = parsed.get("ai_probability")
    # Reject booleans explicitly: bool is a subclass of int in Python, so
    # True/False would otherwise sneak through the isinstance check.
    if isinstance(ai_probability, bool) or not isinstance(ai_probability, (int, float)):
        return {
            "ai_probability": None,
            "reasoning": "",
            "error": f"ai_probability is not a number: {ai_probability!r}",
        }
    if not (0.0 <= ai_probability <= 1.0):
        return {
            "ai_probability": None,
            "reasoning": "",
            "error": f"ai_probability out of range [0.0, 1.0]: {ai_probability}",
        }

    return {
        "ai_probability": ai_probability,
        "reasoning": parsed.get("reasoning", ""),
    }


# =============================================================================
# Signal 2: Stylometric heuristics (pure Python, no external NLP libraries)
# =============================================================================

# Normalization caps: values at or above these are treated as fully "human-like"
# (variance) or fully "AI-like" (punctuation) after scaling into 0.0-1.0.
VARIANCE_NORM_CAP = 1.2
PUNCTUATION_NORM_CAP = 2.0

# Weights for combining the three normalized sub-scores. They sum to 1.0.
VARIANCE_WEIGHT = 0.4
TTR_WEIGHT = 0.4
PUNCTUATION_WEIGHT = 0.2

# Threshold below which the metrics are too data-starved to trust.
MIN_SENTENCES_FOR_CONFIDENCE = 3


def clamp(value: float, lo: float, hi: float) -> float:
    """Constrain `value` to the inclusive range [lo, hi]."""
    return max(lo, min(hi, value))


def score_stylometric_signal(text: str) -> dict:
    """Score `text` for AI-likeness using structural (stylometric) heuristics.

    Computes three metrics in pure Python — sentence-length variance,
    type-token ratio, and punctuation density — then normalizes and combines
    them into a single stylometric_ai_probability. Higher = more AI-like.

    Never raises on normal text input: any sub-metric that genuinely cannot be
    computed defaults to 0.0 rather than crashing.
    """
    text = text or ""

    # --- Split into sentences on . ! ? ------------------------------------
    # Consecutive terminators (e.g. "?!" or "...") collapse to one boundary.
    raw_sentences = re.split(r"[.!?]+", text)
    sentences = [s for s in raw_sentences if s.strip()]
    sentence_count = len(sentences)

    # --- Metric 1: sentence_length_variance (coefficient of variation) ----
    # CV = standard deviation / mean of per-sentence word counts.
    if sentence_count < 2:
        sentence_length_variance = 0.0
    else:
        word_counts = [len(s.split()) for s in sentences]
        mean_wc = sum(word_counts) / len(word_counts)
        if mean_wc == 0:
            sentence_length_variance = 0.0
        else:
            variance = sum((c - mean_wc) ** 2 for c in word_counts) / len(word_counts)
            std_dev = math.sqrt(variance)
            sentence_length_variance = std_dev / mean_wc

    # --- Metric 2: type_token_ratio ---------------------------------------
    # Lowercase, strip punctuation to spaces, split on whitespace.
    lowered = text.lower()
    depunctuated = re.sub(r"[^\w\s]", " ", lowered)
    words = depunctuated.split()
    total_words = len(words)
    if total_words == 0:
        type_token_ratio = 0.0
    else:
        type_token_ratio = len(set(words)) / total_words

    # --- Metric 3: punctuation_density ------------------------------------
    # Count commas, semicolons, and em-dashes, per sentence.
    punctuation_count = text.count(",") + text.count(";") + text.count("—")
    punctuation_density = punctuation_count / max(sentence_count, 1)

    # --- Normalize each metric into a 0.0-1.0 "AI-likeness" sub-score ------
    # Low variance -> AI-like, so invert. Low vocabulary diversity -> AI-like,
    # so invert. High punctuation density -> AI-like, so keep direction.
    variance_score = 1 - clamp(sentence_length_variance / VARIANCE_NORM_CAP, 0, 1)
    ttr_score = 1 - type_token_ratio
    punctuation_score = clamp(punctuation_density / PUNCTUATION_NORM_CAP, 0, 1)

    stylometric_ai_probability = (
        VARIANCE_WEIGHT * variance_score
        + TTR_WEIGHT * ttr_score
        + PUNCTUATION_WEIGHT * punctuation_score
    )

    # --- Data-confidence flag ---------------------------------------------
    # Variance and TTR statistics are unreliable on very short text.
    low_confidence_data = sentence_count < MIN_SENTENCES_FOR_CONFIDENCE

    return {
        "stylometric_ai_probability": stylometric_ai_probability,
        "sentence_length_variance": sentence_length_variance,
        "type_token_ratio": type_token_ratio,
        "punctuation_density": punctuation_density,
        "low_confidence_data": low_confidence_data,
    }
