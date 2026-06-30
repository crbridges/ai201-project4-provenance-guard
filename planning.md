# Provenance Guard — Planning & Specification

This document is the spec I wrote **before** implementation. It is also my
prompting tool: each implementation milestone took a named section below (plus
the architecture diagram) and handed it to an AI coding assistant to generate
against.

---

## 1. Architecture narrative

A single piece of text travels through the system like this:

1. A creator (or the platform on their behalf) sends the text to **`POST /submit`**
   with a `creator_id`. The endpoint is **rate-limited** before any work happens.
2. The text is fanned out to **two independent detection signals**:
   - **Signal 1 — LLM (Groq):** reads the text holistically and returns an
     estimated probability that it is AI-generated, plus a one-sentence rationale.
   - **Signal 2 — Stylometry (pure Python):** measures structural statistics
     (sentence-length burstiness, informality rate, lexical diversity) and
     returns its own AI-likeness probability.
3. The two probabilities are merged by the **confidence scorer** into a single
   `combined p_ai`, then mapped through **asymmetric thresholds** into one of
   three attribution bands and a `confidence` value.
4. The band drives the **transparency label** — the plain-language text a
   reader sees.
5. The decision (verdict, confidence, both signal scores, full evidence) is
   written to the **append-only audit log**, and the content's current state is
   stored in the `submissions` table.
6. The endpoint returns `content_id`, `attribution`, `confidence`, `label`, and
   the signal detail.

If a creator disputes a verdict, they call **`POST /appeal`** with the
`content_id` and their reasoning. The system flips the content's status to
`under_review`, appends an **appeal** event to the audit log (carrying the
original decision *and* the rebuttal so a reviewer sees both), and confirms
receipt. No automated re-classification — a human owns the final call.

---

## 2. Architecture

```
                              POST /submit  { text, creator_id }
                                       │
                          ┌────────────▼─────────────┐
                          │   Rate limiter            │  10/min; 100/day
                          │   (Flask-Limiter)         │  429 if exceeded
                          └────────────┬──────────────┘
                                       │ raw text
                       ┌───────────────┴────────────────┐
                       │                                 │
              ┌────────▼─────────┐             ┌─────────▼──────────┐
              │ SIGNAL 1: LLM    │             │ SIGNAL 2: Stylometry│
              │ (Groq llama-3.3) │             │ (pure Python)       │
              │  semantic read   │             │  structural stats   │
              └────────┬─────────┘             └─────────┬──────────┘
                  llm_score [0..1]               stylometric_score [0..1]
                       │                                 │
                       └───────────────┬─────────────────┘
                                       │
                          ┌────────────▼─────────────┐
                          │ CONFIDENCE SCORING        │
                          │ p_ai = 0.65·llm + 0.35·sty│
                          │ asymmetric thresholds →   │
                          │  attribution + confidence │
                          └────────────┬──────────────┘
                          attribution + confidence
                                       │
                          ┌────────────▼─────────────┐
                          │ TRANSPARENCY LABEL        │
                          │ 1 of 3 plain-text variants│
                          └────────────┬──────────────┘
                                       │ verdict + label + signal evidence
                          ┌────────────▼─────────────┐
                          │ AUDIT LOG (append-only)   │◄── also writes
                          │ + submissions (state)     │    submission state
                          └────────────┬──────────────┘
                                       │
                              JSON response to caller
                          { content_id, attribution,
                            confidence, label, signals }


   APPEAL FLOW
   POST /appeal { content_id, creator_reasoning }
        │  look up original decision
        ▼
   submissions.status ──► "under_review"
        │
        ▼
   AUDIT LOG  ◄── append "appeal" event
              (original verdict + creator_reasoning, status=under_review)
        │
        ▼
   JSON confirmation { status: under_review, original_decision, ... }
        │
        └──► GET /queue  surfaces all under_review items to a human reviewer
```

**Narrative:** The submission flow runs both signals in the endpoint, combines
them into one calibrated `p_ai`, picks an attribution band, generates the
matching label, and records everything before responding. The appeal flow never
re-runs detection — it changes state to `under_review`, logs the contest beside
the original decision, and exposes it on `/queue` for a human.

---

## 3. The five required questions

### Q1 — Detection signals

| | Signal 1: LLM (Groq) | Signal 2: Stylometry |
|---|---|---|
| **Measures** | Semantic & stylistic coherence — does the prose *read* as generated? | Measurable structure — sentence-length variation, informality rate, lexical diversity |
| **Output** | Float `p_ai` in `[0, 1]` + one-sentence rationale | Float `p_ai` in `[0, 1]` + raw metric values |
| **Why it differs** | AI prose tends toward generic transitions, hedged balance, over-even rhythm, and absence of lived specificity | AI text is statistically *uniform* (low sentence-length variance, formal voice, few contractions); human text is *bursty* and informal |
| **Blind spot** | Can be fooled by lightly-edited AI or by formal-but-human writing; depends on an external API (quota/latency/outage) | Short texts give too few sentences to measure burstiness; non-native-English humans may write formally and score AI-ish; a human deliberately writing uniformly defeats it |

**Combination:** weighted average, `p_ai = 0.65·llm_score + 0.35·stylometric_score`.
LLM gets the larger weight (stronger single signal); stylometry gets a real,
non-trivial share because it is *independent* and catches uniformity the LLM may
wave through.

### Q2 — Uncertainty representation

I decided what the number should **mean** before computing it. The reported
`confidence` is *how sure the system is of the verdict it is stating* — the
probability mass behind the chosen class, always in `[0.5, 1.0]`. "We're 88%
confident this is human" is honest and legible to a non-technical reader; a raw
`p_ai = 0.12` is not.

A confidence of ~0.6 means: *the signals lean slightly one way, but not enough
to commit* — which is why it lands in the **uncertain** band, not a verdict.

Mapping from combined `p_ai` (the **asymmetric** false-positive guard):

| combined `p_ai` | attribution | rationale |
|---|---|---|
| `≥ 0.72` | **likely_ai** | High bar — we only accuse when both signals lean hard |
| `0.40 – 0.72` | **uncertain** | The whole "kind of looks AI" zone defers to a human |
| `≤ 0.40` | **likely_human** | Lower bar — easier to clear someone than to accuse |

The asymmetry is the point: the uncertain band is far wider on the AI-leaning
side (0.50–0.72) than the human side, so moderately-AI-looking writing gets the
benefit of the doubt.

### Q3 — Transparency label (three variants, verbatim)

> **High-confidence AI**
> `🤖 Likely AI-generated  (estimated {N}% confidence)`
> Our automated analysis found strong signs that this content was produced with generative AI. This is an estimate, not a certainty — automated detection can be wrong. If you created this yourself, you can appeal this label and a human will review it.

> **High-confidence human**
> `✍️ Likely human-written  (estimated {N}% confidence)`
> Our automated analysis found no strong signs of AI generation in this content. Attribution is automated and is not a guarantee of authorship.

> **Uncertain**
> `❓ Attribution uncertain  (best guess only {N}% confident)`
> Our automated analysis could not confidently attribute this content to either a human or AI. We are deliberately not labeling it either way. Please treat its origin as unknown.

`{N}` is the confidence as a whole-number percent.

### Q4 — Appeals workflow

- **Who:** any creator who believes their content was misclassified, identified
  by the `content_id` from their `/submit` response.
- **They provide:** `content_id` + `creator_reasoning` (free text).
- **System does:** look up the original decision → set `submissions.status =
  "under_review"` → append an `appeal` event to the audit log carrying the
  original verdict *and* the reasoning → return confirmation. **No automated
  re-classification.**
- **Reviewer sees (`GET /queue`):** every `under_review` item with its text,
  original attribution, confidence, and both signal scores — enough context to
  judge the contest without re-running anything.

### Q5 — Anticipated edge cases (specific, not generic)

1. **Repetitive, simple-vocabulary poetry.** A poem built on refrain and short,
   even lines produces *low* sentence-length burstiness and *low* lexical
   diversity — exactly the structural fingerprint my stylometry reads as
   AI-like. A perfectly human poem could be pushed toward the uncertain/AI band
   on the structural axis. (Mitigated by the LLM signal and the high AI bar.)
2. **Non-native-English formal writing.** A human writing carefully in a second
   language often uses formal connectives and few contractions — informality
   and burstiness both read AI-ish. This is the canonical false-positive risk,
   and it is exactly why the AI threshold is 0.72 and why the appeal path exists.
3. **Very short submissions (< 2 sentences).** Burstiness needs ≥ 2 sentences;
   below that the stylometric sub-metrics return neutral 0.5, so the verdict
   leans almost entirely on the LLM. The system should (and does) tend toward
   *uncertain* here rather than committing.

---

## 4. API surface (the contract)

| Method | Path | Accepts | Returns |
|---|---|---|---|
| POST | `/submit` | `{ text, creator_id }` | `{ content_id, attribution, confidence, label, signals, score_detail }` |
| POST | `/appeal` | `{ content_id, creator_reasoning }` | `{ content_id, status:"under_review", original_decision, ... }` |
| GET | `/log` | `?limit=` | `{ entries: [...] }` |
| GET | `/queue` | — | `{ under_review: [...] }` |
| GET | `/health` | — | `{ status:"ok" }` |

---

## 5. AI Tool Plan

**M3 — submission endpoint + first signal.**
Provide: §3-Q1 (detection signals) + the §2 diagram. Ask for: the Flask app
skeleton with a `POST /submit` stub and the `llm_signal()` function returning a
`{score, reasoning, available}` dict. Verify: call `llm_signal()` directly on a
few inputs and confirm the return shape matches the spec before wiring it in.

**M4 — second signal + confidence scoring.**
Provide: §3-Q1 + §3-Q2 (uncertainty) + the diagram. Ask for: `stylometric_signal()`
and the `combine_signals()` / `classify()` logic. Verify: the generated
thresholds must match 0.72 / 0.40 exactly (AI tools love to invent their own);
run `test_signals.py` and confirm clearly-AI vs clearly-human produce different
bands.

**M5 — production layer.**
Provide: §3-Q3 (label variants) + §3-Q4 (appeals) + the diagram. Ask for:
`generate_label()` mapping confidence→text and the `POST /appeal` endpoint.
Verify: confirm all three label strings match this doc verbatim, and that an
appeal flips status to `under_review` and appears in `/log` and `/queue`.

---

## 6. Stretch features

None attempted yet. *(Update this section before starting any stretch feature,
per the rubric.)*
