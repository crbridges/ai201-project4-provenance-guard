"""
Confidence scoring: turn two independent signals into one calibrated verdict.

Design decision made BEFORE the math (per the spec hint): we decided what we
want the numbers to *mean* to a user, then built the function to deliver it.

  - combined `p_ai`  = estimated probability the text is AI-generated [0, 1].
  - `attribution`    = one of likely_ai / likely_human / uncertain, chosen by
                       the ASYMMETRIC thresholds in config (false-positive guard).
  - `confidence`     = how sure we are *of the verdict we are reporting*, i.e.
                       the probability mass behind the chosen class. Always in
                       [0.5, 1.0]. This is what the user sees: "we're 0.88
                       confident this is human" reads honestly to a non-techie,
                       whereas a raw 0.12 would not.
"""

import config


def combine_signals(llm_score, stylometric_score):
    """Weighted average of the two signals -> combined p_ai in [0, 1]."""
    p_ai = (config.LLM_WEIGHT * llm_score
            + config.STYLOMETRY_WEIGHT * stylometric_score)
    return round(max(0.0, min(1.0, p_ai)), 4)


def classify(p_ai):
    """Map combined p_ai to (attribution, confidence).

    Note the asymmetry: anything from 0.50 up to AI_THRESHOLD (0.72) is
    reported as 'uncertain', not 'likely_ai'. That is the whole point of the
    false-positive guard — moderately AI-looking human writing gets the
    benefit of the doubt and a path to context, not an accusation.
    """
    if p_ai >= config.AI_THRESHOLD:
        attribution = "likely_ai"
        confidence = p_ai
    elif p_ai <= config.HUMAN_THRESHOLD:
        attribution = "likely_human"
        confidence = 1.0 - p_ai
    else:
        attribution = "uncertain"
        # In the gray zone, confidence is the lean of the more likely class.
        confidence = max(p_ai, 1.0 - p_ai)
    return attribution, round(confidence, 4)


def score_text(llm_result, stylometric_result):
    """Top-level scoring entry point. Returns a dict the endpoint, label
    generator, and audit log all read from."""
    p_ai = combine_signals(llm_result["score"], stylometric_result["score"])
    attribution, confidence = classify(p_ai)
    return {
        "p_ai": p_ai,
        "attribution": attribution,
        "confidence": confidence,
        "llm_score": round(llm_result["score"], 4),
        "stylometric_score": round(stylometric_result["score"], 4),
        "llm_available": llm_result.get("available", False),
        "weights": {
            "llm": config.LLM_WEIGHT,
            "stylometry": config.STYLOMETRY_WEIGHT,
        },
    }
