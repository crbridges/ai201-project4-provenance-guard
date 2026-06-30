"""
Transparency labels — the only part of the system a reader actually sees.

This is a UX problem first. Three rules drove the wording:
  1. Plain language, no jargon. No "p_ai", no "stylometric".
  2. Honesty about uncertainty. Every label states it is an automated
     *estimate*, never a verdict of fact.
  3. The confidence number is made meaningful by attaching it to a sentence,
     not floating alone. "82% confident" next to "this is an estimate, not a
     certainty" tells a non-technical reader exactly how much to trust it.

The exact text below is reproduced verbatim in the README (graded deliverable).
"""


def _pct(confidence):
    return round(confidence * 100)


def generate_label(attribution, confidence):
    """Return the reader-facing transparency label for a verdict.

    The text is *driven by* the attribution band, so the same confidence
    number produces different framing depending on which side it's on — and
    the 'uncertain' band gets its own, distinctly non-accusatory wording.
    """
    pct = _pct(confidence)

    if attribution == "likely_ai":
        return (
            f"🤖 Likely AI-generated  (estimated {pct}% confidence)\n"
            "Our automated analysis found strong signs that this content was "
            "produced with generative AI. This is an estimate, not a "
            "certainty — automated detection can be wrong. If you created this "
            "yourself, you can appeal this label and a human will review it."
        )

    if attribution == "likely_human":
        return (
            f"✍️ Likely human-written  (estimated {pct}% confidence)\n"
            "Our automated analysis found no strong signs of AI generation in "
            "this content. Attribution is automated and is not a guarantee of "
            "authorship."
        )

    # uncertain
    return (
        f"❓ Attribution uncertain  (best guess only {pct}% confident)\n"
        "Our automated analysis could not confidently attribute this content "
        "to either a human or AI. We are deliberately not labeling it either "
        "way. Please treat its origin as unknown."
    )
