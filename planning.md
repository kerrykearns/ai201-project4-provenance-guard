# Planning ,Provenance Guard

## 1. Detection Signals

### Signal 1: LLM-Based Classification (Groq, llama-3.3-70b-versatile)

What it measures: holistic semantic and stylistic patterns in the text generic 
transitional phrasing, overly balanced/hedged argument structure, absence of a 
distinct authorial voice, suspiciously tidy paragraph organization. Output: a 
probability-style score plus a short reasoning string.

Why it differs between human and AI writing: left unguided, an LLM defaults to a 
neutral, comprehensive register that covers a topic evenly and avoids unqualified 
claims. Human writing, especially informal writing, commits to a point of view, 
skips unnecessary transitions, and leaves things under-explained in ways that 
assume shared context with the reader.

Blind spot: this signal pattern-matches against what AI text typically looks like, 
not against ground truth. A human writing in a careful, neutral, hedge-heavy 
register ,an academic, someone writing carefully in a second language, a 
professional copywriter ,can be falsely flagged. AI text deliberately prompted 
toward a casual register, or lightly edited by a human afterward, can evade it.

### Signal 2: Stylometric Heuristics (Pure Python)

What it measures: structural, countable properties sentence length variance, 
type-token ratio (vocabulary diversity), and punctuation density. Computed 
directly from the text, no external calls.

Why it differs between human and AI writing: AI-generated text tends toward 
uniformity across these dimensions similar sentence lengths, evenly spread 
vocabulary, consistent punctuation rhythm. Human writing is burstier a mix of 
short and long sentences, idiosyncratic word repetition, punctuation that shifts 
with mood or pacing.

Blind spot: no understanding of meaning at all. Unreliable on short text, since 
variance and vocabulary-diversity statistics need enough data points to be 
meaningful. Conflates structural uniformity in general with AI-generation, even 
though formal academic writing and careful non-native-English writing are also 
naturally uniform.

### Combining the Three Stylometric Metrics into One Score

Each raw metric is normalized to its own 0–1 "AI-likeness" sub-score, then 
combined as a weighted average:

- variance_score = 1 − clamp(sentence_length_variance / 1.2, 0, 1)
  (low variance → high AI-likeness; 1.2 is treated as a typical upper bound 
  for human sentence-length variability)
- ttr_score = 1 − type_token_ratio
  (low vocabulary diversity → high AI-likeness; already bounded 0–1)
- punctuation_score = clamp(punctuation_density / 2.0, 0, 1)
  (more linking punctuation per sentence → weakly AI-leaning, reflecting a 
  tendency toward elaborated, clause-heavy construction — not a rhythm or 
  consistency measure, despite this signal's earlier framing)

stylometric_ai_probability = (0.4 × variance_score) + (0.4 × ttr_score) + (0.2 × punctuation_score)

Punctuation is weighted lowest because it's the least theoretically grounded 
of the three — sentence-length variance and vocabulary diversity are 
established stylometric indicators; punctuation density as a single 
per-text average is a weaker proxy. This mirrors the same reliability-based 
weighting principle used for the top-level LLM/stylometric combination in 
Section 2.

### Why These Two Together

Signal 1 is semantic; Signal 2 is structural. Neither one's output depends on the 
other, which is what makes them distinct rather than two versions of the same 
approach. Where they agree, that's corroboration from two unrelated methods. 
Where they disagree, that disagreement is itself a signal that a case is 
genuinely ambiguous.

### Combining Signals

combined_confidence = (0.65 × llm_ai_probability) + (0.35 × stylometric_ai_probability)

See Section 2 (Uncertainty Representation) for the reasoning behind this 
weighting and the thresholds applied to the result.

## 2. Uncertainty Representation

**What a score means.** `combined_confidence` is not a literal statistical 
probability, it's an aggregate signal strength. Values near the extremes mean 
both signals agree and agree strongly; values near the middle mean the signals 
are weak, or disagree with each other. A score of 0.6 should be read as "leans 
toward AI-generated, but not strongly enough to act on" not as "60% chance 
this is AI."

**How raw signals are combined.** Both signals already output a 0.0-1.0 value 
independently. They're combined as a weighted average:

combined_confidence = (0.65 × llm_ai_probability) + (0.35 × stylometric_ai_probability)

The LLM signal gets more weight because it reasons over meaning, a stronger 
basis for judgment than surface structure alone. The stylometric signal acts as 
corroborating evidence, not the primary basis for a verdict.

**Thresholds.**

| Range | Attribution |
|---|---|
| confidence ≥ 0.75 | likely_ai |
| 0.35 < confidence < 0.75 | uncertain |
| confidence ≤ 0.35 | likely_human |

**Why these thresholds are asymmetric, not a 50/50 split.** A false positive 
a real human creator's work labeled "likely AI-generated" directly damages 
that person's credibility in front of an audience, and the only recourse is an 
appeal that doesn't auto-resolve; it just opens a review queue. A false 
negative (AI text slipping through as "likely human") is a real failure too, 
but it harms the platform's general trustworthiness rather than any one 
person's reputation. Because the two error types don't cost the same thing, 
the bar for asserting likely_ai is set deliberately higher ,only the top 25% 
of the range ,than the bar for likely_human, which covers the bottom 35%. 
Uncertain, the honest non-committal outcome, covers the largest share of the 
range (40%) by design.

## 3. Transparency Label Design

**Why this is a separate problem from the confidence score.** The confidence 
score is for the system's internal logic ,it determines which threshold 
bucket a submission falls into. The label is for a stranger reading someone 
else's creative work with no context on how the system works. A raw number 
like "0.71" implies more precision than the system actually has ,the score 
is a weighted average of two signals that can disagree, not a validated 
probability. Plain-language sentences communicate the right amount of hedge 
instead.

**Design rules:**
- No jargon ,no "classifier," "logit," "probability score," or signal names 
  reach the reader.
- The three variants differ in actual wording and tone, not just an adjective.
- Per the false-positive asymmetry in Section 2: the likely_ai label carries 
  hedged, evidence-based language ("shows indicators of," not "this is") and 
  an explicit, visible appeal pointer, since it's the variant capable of real 
  reputational damage if wrong. likely_human carries neither, since a wrong 
  call there harms general platform trust rather than one person.
- The uncertain label explicitly locates the ambiguity in the analysis, not 
  the content ,otherwise it reads as quiet suspicion rather than honest 
  ambiguity.

**Label text:**

| Attribution | Label text |
|---|---|
| likely_ai | "This piece shows strong indicators of AI-generated text based on our analysis. If you wrote this yourself, you can request a review." |
| likely_human | "This piece shows strong indicators of human authorship based on our analysis." |
| uncertain | "Our system couldn't confidently determine whether this piece was AI-generated or human-written. This reflects genuine ambiguity in the analysis, not suspicion." |

**Validation:** tested by reading the three variants to someone outside the 
project with no framing beyond "imagine this appeared on something you 
wrote," then asking what they understood and what they'd do next. 
[fill in what they actually said once you've run it]

## 4. Appeals Workflow

**Why this matters here specifically.** Section 2 established that a false 
likely_ai verdict causes real reputational harm, and automated re-classification 
is out of scope per the project spec ,which makes the appeal the only actual 
recourse for the exact risk the threshold design was built around. This section 
treats it accordingly, not as a bolt-on contact form.

**Who can submit an appeal.** Any creator holding the content_id from their 
original /submit response. Scope note: this project does not verify that the 
appealing creator_id matches the original submitter ,a real deployment would 
add that check; it's deliberately out of scope here.

**What information they provide.** content_id (locates the original decision) 
and creator_reasoning, free text. Free text rather than a fixed reason list, 
since the most likely false-positive scenarios (Section 5) are specific and 
personal in ways a dropdown can't anticipate ,free text lets the creator make 
their actual case.

**What the system does on receipt:**
1. Looks up the original decision by content_id; returns a clear error if not 
   found, rather than creating an appeal record with nothing behind it.
2. Updates status from "classified" to "under_review" ,updates in place, does 
   not delete the original record, since that record is the evidence a reviewer 
   needs.
3. Appends a new audit log entry (event_type: "appeal") containing content_id, 
   creator_reasoning, timestamp, and the new status ,linked to, not replacing, 
   the original classification entry.
4. Returns a confirmation to the creator: {content_id, status: "under_review", 
   message}.

Automated re-classification is intentionally out of scope: signals are 
deterministic-ish on the same input, so simply re-running the pipeline would 
mostly reproduce the same verdict rather than resolve the dispute. Resolution 
requires a human weighing the creator's specific context, which step 3 exists 
to hand them.

**What a human reviewer sees in the appeal queue.** Filtering the audit log for 
status == "under_review" surfaces, per case: the original text/excerpt, the 
original attribution and combined confidence, both individual signal scores 
shown separately (not just the combined number), the creator's reasoning, and 
both timestamps. Signal scores stay separate specifically so a reviewer can spot 
patterns like the Section 5 edge cases ,e.g. a low LLM score paired with a high 
stylometric score is a strong indicator the case matches the formal-writing/
non-native-speaker false-positive pattern already anticipated in this document.

## 5. Anticipated Edge Cases

**Edge case 1: A short piece using deliberate repetition and simple vocabulary 
as a craft choice** (a refrain-based poem, a piece written in a deliberately 
plain, childlike register). Type-token ratio will genuinely come back low here 
,the calculation isn't wrong, the inference is. Signal 2 reads low vocabulary 
diversity as AI-like because generic AI output often repeats common words 
from a narrow range; it can't distinguish that from repetition used 
deliberately as a literary device. If the piece is also short, sentence-length 
variance is additionally unreliable on top of being misleading in direction 
(Section 1, Signal 2 blind spot) ,compounding a directional bias with a 
noise problem, rather than introducing a separate issue.

**Edge case 2: Formal or academic writing, including by non-native English 
speakers.** This is the scenario already used to derive the thresholds in 
Section 2 and the reviewer guidance in Section 4 ,named here explicitly 
because it's the system's most consequential failure mode, not a minor one. 
Careful, structurally uniform, hedge-heavy prose is exactly what both signals 
are built to associate with AI generation, even when it's an authentic, 
deliberate human style. Unlike edge case 1, this isn't a vocabulary problem ,
it's a sentence-structure-and-register problem, and it can mislead Signal 1 
and Signal 2 simultaneously, which is why it carries more weight than a 
single-signal failure.

**Edge case 3: AI-generated text that has been lightly edited or casually 
prompted.** Named in Signal 1's blind spot (Section 1) but worth tracing as 
its own scenario: a creator generates a draft with an LLM, prompts it toward 
an informal register, then makes a handful of personal edits. The result no 
longer matches what Signal 1 has learned to associate with "AI-typical" text, 
and Signal 2 was never measuring provenance to begin with ,it measures 
structure, not origin. This can land as likely_human or uncertain despite 
genuine AI involvement.

**Why these three together matter.** Edge cases 1 and 2 are over-flagging 
risks ,they cost a specific human creator their credibility, the exact harm 
Section 2's asymmetric thresholds were built to minimize. Edge case 3 is the 
opposite: an under-flagging risk, where the system's deliberate bias toward 
giving creators the benefit of the doubt lets genuine AI content through 
labeled human or uncertain. This isn't an oversight ,it's the accepted cost 
of the asymmetric design in Section 2, made concrete. The system is built to 
fail more often in this direction (diffuse harm to platform trust) than the 
other (concentrated harm to one creator).

## Architecture

### Submission Flow Narrative

When a creator submits a piece of text, the /submit endpoint first generates a 
unique content_id for it, every later step needs something to attach itself to, 
including the audit log entry and any future appeal, so identity comes before 
analysis.

The raw text is then passed, unchanged, to two detection signals independently. 
The first is an LLM call to Groq that judges the text holistically and returns an 
ai_probability with a short reasoning. The second is a set of stylometric 
heuristics computed in pure Python that returns its own, separate 
stylometric_ai_probability. Neither signal sees the other's output. They run on 
the same input in parallel, which is what keeps them genuinely independent rather 
than one downstream of the other.

Once both signals have returned, a confidence scoring component combines the two 
numbers into a single combined confidence score and an attribution category 
(likely_ai, uncertain, or likely_human). That score and category are then passed 
to a label generator, which maps them to one of three fixed, plain-language label 
texts, the actual sentence a reader on the platform would see.

Before the response is sent back to the creator, the full decision both 
individual signal scores, the combined confidence, the attribution, and the label
is written to the audit log. This has to happen before the response goes out, 
not after, so that no classification decision can exist without a corresponding 
record of it. The response returned to the creator includes the content_id, 
attribution, confidence, label, and both individual signal scores.

SUBMISSION FLOW
================

Creator
  |
  | POST /submit { text, creator_id }
  v
[/submit handler]
  |
  | generates content_id (uuid)
  v
  +------------------------------------------------+
  |   raw text sent to both signals,                |
  |   independently and in parallel                 |
  +------------------------------------------------+
  |                                    |
  | raw text                          | raw text
  v                                    v
[Signal 1: Groq LLM]          [Signal 2: Stylometrics]
  |                                    |
  | ai_probability                    | stylometric_ai_probability
  | + reasoning                       | + metrics
  |                                    |
  +-----------------+------------------+
                     |
                     | both signal scores
                     v
            [Confidence Scoring]
                     |
                     | combined confidence (0-1) + attribution category
                     v
            [Label Generator]
                     |
                     | label text (1 of 3 fixed variants)
                     v
            [Audit Log]
                     |
                     | full decision record written
                     v
  Response: { content_id, attribution, confidence,
              label, llm_score, stylometric_score }


APPEAL FLOW
============

Creator
  |
  | POST /appeal { content_id, creator_reasoning }
  v
[/appeal handler]
  |
  | looks up content_id
  v
[Original record found?]
  |
  | yes              | no --> return error, no appeal record created
  v
[Status Update]
  |
  | status: "classified" -> "under_review"
  v
[Audit Log]
  |
  | appends appeal entry (content_id, creator_reasoning, timestamp, status)
  | linked to, not replacing, the original classification entry
  v
Response: { content_id, status: "under_review", message }


## AI Tool Plan
## AI Tool Plan

**Why this plan exists.** Each row is decided before any prompt is written. 
Scoping: deciding in advance exactly which spec piece feeds each milestone 
stops a prompt from generating more than that milestone needs ,Milestone 3 
should not produce scoring logic just because it would be easy to ask for at 
the same time, per the project's own "don't build all the features at once" 
guidance. Verification: defined before any code exists, "I'll check the 
generated thresholds numerically match Section 2's table" is a real test. 
Defined after looking at code that already looks plausible, it quietly 
becomes "does this look about right?" ,the exact failure mode the project 
warns about at Milestone 4, where reasonable-looking scoring can silently 
diverge from a specified range.

### M3 ,Submission endpoint + first signal

- Spec sections provided: Section 1, Signal 1 subsection only (Signal 2 
  doesn't exist yet) + the Submission Flow diagram.
- What I'll ask it to generate: app.py with a POST /submit route stub and a 
  GET /log stub; signals.py with score_llm_signal(text) implementing Signal 
  1's exact output contract from Section 1; audit_log.py with 
  write_log_entry() and get_log().
- How I'll verify: call score_llm_signal() directly with 2-3 test inputs and 
  inspect the raw returned dict before wiring it into the endpoint ,confirm 
  the keys match Section 1's stated output format (ai_probability, 
  reasoning) exactly. Then test /submit via curl and confirm content_id, a 
  placeholder attribution, and placeholder confidence/label all appear; 
  confirm GET /log shows the resulting entry.

### M4 ,Second signal + confidence scoring

- Spec sections provided: Section 1 in full (Signal 2 + the combining 
  formula) + Section 2 (full threshold table and asymmetry reasoning) + the 
  Submission Flow diagram.
- What I'll ask it to generate: score_stylometric_signal(text), matching 
  Section 1's exact output contract; compute_confidence(), implementing the 
  65/35 weighted average and the threshold table as named constants, not 
  hardcoded inline values.
- How I'll verify: run the four reference inputs (clearly-AI, clearly-human, 
  formal-human borderline, lightly-edited-AI borderline) and check three 
  things ,scores move in the expected direction; the formal-human case 
  actually produces an elevated stylometric score, testing whether Edge Case 
  2's predicted failure shows up in real output; and the threshold constants 
  in the generated code numerically match 0.75 and 0.35 from Section 2's 
  table exactly, checked line by line.

### M5 ,Production layer

- Spec sections provided: Section 3 (full label table) + Section 4 (all four 
  appeal steps and reviewer-queue fields) + both diagrams ,submission 
  diagram for label wiring, appeal diagram specifically for the found/
  not-found branch.
- What I'll ask it to generate: generate_label(confidence, attribution), 
  returning the exact strings from Section 3's table, wired into /submit; 
  POST /appeal implementing the four numbered steps from Section 4, 
  including the not-found error path.
- How I'll verify: submit inputs landing in all three attribution buckets 
  and confirm returned label text matches Section 3's table 
  character-for-character, not a paraphrase. Run the appeal curl test, then 
  GET /log, and confirm status under_review, creator_reasoning, and a link 
  to the original entry all appear without the original being overwritten. 
  Separately test the not-found branch with a fake content_id, since that 
  path is the one most likely to be silently skipped by generated code that 
  assumes the ID always exists.