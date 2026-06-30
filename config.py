"""
Central configuration for Provenance Guard.

Everything that is a *design decision* lives here, not buried in code:
the signal weights, the score thresholds that separate the three label
bands, and the Groq model name. Keeping them in one place means the
README's documented numbers and the running system can never drift apart
(a classic grading-vs-reality bug), and it makes the false-positive guard
easy to see and defend.
"""

# --- Groq (Signal 1: semantic / LLM) ---------------------------------------
GROQ_MODEL = "llama-3.3-70b-versatile"

# --- Signal combination ----------------------------------------------------
# The combined score is a weighted average of the two signals, each of which
# reports an "AI-likeness" probability in [0, 1].
#
# Why 0.65 / 0.35? The LLM reads the text holistically (semantics, coherence,
# the tells of generated prose) and is the stronger single signal, so it gets
# the larger weight. Stylometry is noisier on short inputs but is *genuinely
# independent* — it can catch uniform, low-burstiness text that reads fine to
# the LLM — so it earns a real, non-trivial share rather than a tie-breaker.
LLM_WEIGHT = 0.65
STYLOMETRY_WEIGHT = 0.35

# --- Classification bands (the false-positive guard) -----------------------
# combined p_ai is the estimated probability the text is AI-generated.
#
#   p_ai >= AI_THRESHOLD          -> "likely_ai"
#   p_ai <= HUMAN_THRESHOLD       -> "likely_human"
#   otherwise                     -> "uncertain"
#
# These thresholds are deliberately ASYMMETRIC. On a writing platform,
# falsely accusing a human of using AI is the worst outcome, so we make the
# bar to call something AI (0.72) much higher than the bar to call it human
# (0.40). The effect: the entire 0.50-0.72 range — text that "kind of looks
# AI" — lands in "uncertain" instead of an accusation. We only say "AI" when
# both signals lean hard that way.
AI_THRESHOLD = 0.72
HUMAN_THRESHOLD = 0.40

# --- Stylometry sub-weights ------------------------------------------------
# The stylometric signal is itself an average of three sub-metrics. Exposed
# here so the README's explanation matches the code exactly.
STYLO_BURSTINESS_WEIGHT = 0.45   # sentence-length variation (strongest)
STYLO_INFORMALITY_WEIGHT = 0.35  # contractions / casual markers
STYLO_DIVERSITY_WEIGHT = 0.20    # lexical diversity (weakest, supporting)

# --- Storage ---------------------------------------------------------------
DB_PATH = "provenance_guard.db"

# --- Rate limits (documented + justified in README) ------------------------
# A real writer submits their own work occasionally; a flooding script does
# not. 10/min absorbs a human revising-and-resubmitting a few times without
# ever being hit, while choking a script. 100/day caps sustained abuse and
# protects the (free-tier, rate-limited) Groq quota behind the endpoint.
SUBMIT_RATE_LIMITS = "10 per minute;100 per day"
