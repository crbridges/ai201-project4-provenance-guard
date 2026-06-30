"""
Calibration harness — run this directly to inspect how each signal scores
the spec's reference inputs BEFORE trusting the endpoint.

    python test_signals.py

With no GROQ_API_KEY set, the LLM signal degrades to a neutral 0.5 and you're
seeing the STYLOMETRIC axis only. Add your key to .env and re-run to see the
full two-signal verdict (and to capture the real numbers for your README).
"""

from dotenv import load_dotenv

load_dotenv()  # read GROQ_API_KEY from .env, same as the server does

import detection
import scoring
import labels

CASES = {
    "Clearly AI": (
        "Artificial intelligence represents a transformative paradigm shift in "
        "modern society. It is important to note that while the benefits of AI "
        "are numerous, it is equally essential to consider the ethical "
        "implications. Furthermore, stakeholders across various sectors must "
        "collaborate to ensure responsible deployment."
    ),
    "Clearly human": (
        "ok so i finally tried that new ramen place downtown and honestly? "
        "underwhelming. the broth was fine but they put WAY too much sodium in "
        "it and i was thirsty for like three hours after. my friend got the "
        "spicy version and said it was better. probably won't go back unless "
        "someone drags me there"
    ),
    "Borderline: formal human": (
        "The relationship between monetary policy and asset price inflation has "
        "been extensively studied in the literature. Central banks face a "
        "fundamental tension between their mandate for price stability and the "
        "unintended consequences of prolonged low interest rates on equity and "
        "real estate valuations."
    ),
    "Borderline: lightly edited AI": (
        "I've been thinking a lot about remote work lately. There are genuine "
        "tradeoffs — flexibility and no commute on one side, isolation and "
        "blurred work-life boundaries on the other. Studies show productivity "
        "varies widely by individual and role type."
    ),
}


def main():
    for name, text in CASES.items():
        llm = detection.llm_signal(text)
        sty = detection.stylometric_signal(text)
        result = scoring.score_text(llm, sty)
        label = labels.generate_label(result["attribution"], result["confidence"])

        print("=" * 72)
        print(name)
        print(f"  llm_score        : {result['llm_score']}  "
              f"(available={result['llm_available']})")
        print(f"  stylometric_score: {result['stylometric_score']}")
        print(f"  combined p_ai    : {result['p_ai']}")
        print(f"  -> {result['attribution']}  (confidence {result['confidence']})")
        print(f"  stylometry metrics: {sty['metrics']}")
        print(f"  LABEL: {label.splitlines()[0]}")
    print("=" * 72)


if __name__ == "__main__":
    main()
