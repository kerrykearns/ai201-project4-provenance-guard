# Provenance Guard

## Architecture Overview

A creator submits a piece of text via `POST /submit` with a `creator_id`. 
The endpoint immediately generates a unique `content_id` , every downstream 
step (audit log, appeals) attaches to this identity before any analysis runs.

The raw text is then passed independently to two detection signals: an 
LLM-based classifier (Signal 1, Groq) that judges the text holistically for 
semantic and stylistic patterns associated with AI generation, and a 
stylometric heuristic function (Signal 2, pure Python) that measures 
structural properties , sentence length variance, vocabulary diversity, and 
punctuation density. Neither signal sees the other's output; they run on the 
same input independently, which is what makes their agreement or disagreement 
meaningful.

Both signal scores are passed to a confidence scoring function that combines 
them as a weighted average (65% LLM, 35% stylometric) into a single 
`confidence` score between 0.0 and 1.0, and maps it to one of three 
attribution categories: `likely_ai`, `uncertain`, or `likely_human`. That 
category is passed to a label generator, which returns one of three fixed 
plain-language strings , the actual text a reader on the platform sees.

Before the response is returned to the creator, the full decision , both 
individual signal scores, combined confidence, attribution, and label , is 
written to a structured audit log. The response includes `content_id`, 
`attribution`, `confidence`, `label`, `llm_score`, and `stylometric_score`.

If a creator believes their work was misclassified, they submit a `POST 
/appeal` with their `content_id` and a free-text explanation. The system 
locates the original classification record, appends a new linked appeal 
entry to the audit log with `status: "under_review"`, and returns a 
confirmation. The original record is never modified , it stays as the 
evidence a human reviewer weighs against the creator's reasoning.

The `POST /submit` endpoint is rate-limited to 10 requests per minute and 
100 per day. All endpoints return structured JSON.

## Appeals Workflow

A creator can contest a classification by submitting `POST /appeal` with 
their `content_id` and a free-text explanation. The system locates the 
original classification record, appends a new linked entry to the audit 
log with `status: "under_review"`, and returns a confirmation. The 
original record is never modified.

**Test appeal submitted during Milestone 5:**

Request:
```json
{
  "content_id": "25d4c15f-ca3b-4103-ae9c-40dd22784fe0",
  "creator_reasoning": "I wrote this myself from personal experience. 
  I am a non-native English speaker and my writing style may appear 
  more formal than typical."
}
```

Response:
```json
{
  "content_id": "25d4c15f-ca3b-4103-ae9c-40dd22784fe0",
  "message": "Your appeal has been received and is under review.",
  "status": "under_review"
}
```

**Corresponding audit log entry** (appeal sits alongside original 
classification, not replacing it):
```json
{
  "content_id": "25d4c15f-ca3b-4103-ae9c-40dd22784fe0",
  "creator_reasoning": "I wrote this myself from personal experience. 
  I am a non-native English speaker and my writing style may appear 
  more formal than typical.",
  "event_type": "appeal",
  "original_attribution": "likely_ai",
  "original_confidence": 0.7727,
  "status": "under_review",
  "timestamp": "2026-07-01T07:48:20.189038+00:00"
}
```

**Invalid content_id** returns 404 with no log entry written:
```json
{"error": "content_id not found"}
```

## Detection Signals
### Signal 1: LLM-Based Classification (Groq, llama-3.3-70b-versatile)

**What it measures.** This signal asks a large language model to evaluate 
the submitted text holistically and return an `ai_probability` between 0.0 
and 1.0. It captures semantic and stylistic patterns that are difficult to 
reduce to simple statistics: generic transitional phrasing ("it is important 
to note," "furthermore," "in conclusion"), excessively balanced or hedged 
argument structure, absence of a distinct authorial voice, and paragraph 
organization that is a little too tidy. These are properties a human reader 
might intuitively notice but couldn't easily count.

**Why we chose it.** It reasons over meaning, not just surface structure. 
Two texts can have identical sentence lengths and vocabulary diversity but 
feel completely different in register and voice , Signal 1 captures that 
difference; Signal 2 cannot.

**What it misses.** This signal pattern-matches against what AI text 
typically looks like, not against ground truth. A human who writes in a 
careful, neutral, hedge-heavy register , an academic, a professional 
copywriter, a non-native English speaker writing carefully , can be falsely 
flagged. AI text deliberately prompted toward a casual register, or lightly 
edited by a human afterward, can evade it. The signal also has run-to-run 
variance even at low temperature: the same text submitted twice can return 
different scores, as observed during testing (identical porch/sunset text 
scored 0.2 on one run and 0.4 four minutes later).

### Signal 2: Stylometric Heuristics (Pure Python)

**What it measures.** Three structural, countable properties computed 
directly from the text with no external libraries or API calls:

- **Sentence length variance** , the coefficient of variation of sentence 
  word-counts. AI text tends toward uniform sentence construction; human 
  writing mixes short emphatic sentences with longer explanatory ones.
- **Type-token ratio (TTR)** , unique words divided by total words. AI 
  output draws from a broad vocabulary but spreads it evenly; human writing 
  tends toward idiosyncratic repetition of favorite words and phrases.
- **Punctuation density** , commas, semicolons, and em-dashes per sentence. 
  AI-generated prose tends toward elaborated, clause-heavy construction that 
  produces more linking punctuation per sentence.

Combined as a weighted average: 40% variance, 40% TTR, 20% punctuation 
density (punctuation weighted lowest as it is the least theoretically 
grounded of the three).

**Why we chose it.** It is entirely independent of Signal 1 , it has no 
understanding of meaning whatsoever, only structure. That independence is 
what makes their combination informative: when both signals agree, that is 
corroboration from two unrelated methods. When they disagree, that 
disagreement is itself a signal that the case is genuinely ambiguous.

**What it misses.** It is unreliable on short text , variance and TTR need 
enough data points to be statistically meaningful, and submissions with 
fewer than 3 sentences are flagged internally with `low_confidence_data: 
true`. During testing, a clearly AI-generated 3-sentence paragraph scored 
only 0.387 on the stylometric signal , not enough to push the combined score 
above the `likely_ai` threshold despite the LLM signal returning 0.8. It 
also systematically conflates structural uniformity with AI generation: 
formal academic writing and careful non-native-English writing are also 
naturally uniform in sentence length and vocabulary spread, and this signal 
cannot distinguish them from AI output.

### Why These Two Together

Signal 1 is semantic; Signal 2 is structural. Neither one's output depends 
on the other. Where they agree, that agreement is meaningful corroboration. 
Where they disagree , the formal-writing case being the clearest example, 
where the LLM reads it as human but stylometrics reads it as uniform and 
AI-like , that disagreement routes the case to `uncertain` rather than 
forcing a confident verdict. That is the system working correctly, not a 
failure.

## Confidence Scoring

### How Signals Are Combined

Both signals produce independent 0.0–1.0 scores. They are combined as a 
weighted average:
combined_confidence = (0.65 × llm_ai_probability) + (0.35 × stylometric_ai_probability)
The LLM signal carries more weight (65%) because it reasons over meaning , 
a stronger basis for judgment than surface structure alone. The stylometric 
signal (35%) acts as corroborating structural evidence, not the primary 
basis for a verdict.

### Thresholds

| Range | Attribution |
|---|---|
| confidence ≥ 0.75 | `likely_ai` |
| 0.35 < confidence < 0.75 | `uncertain` |
| confidence ≤ 0.35 | `likely_human` |

The thresholds are deliberately asymmetric. A false positive , a real human 
creator's work labeled "likely AI-generated" , directly damages that 
person's credibility in front of an audience. The bar for asserting 
`likely_ai` is set higher (top 25% of the range) than the bar for 
`likely_human` (bottom 35%). The `uncertain` band covers the largest share 
of the range (40%) by design , the system defaults to honesty about 
ambiguity rather than forcing a confident-sounding verdict onto a genuinely 
borderline case.

### Validation , How We Confirmed Scores Are Meaningful

Four reference inputs were tested during Milestone 4, spanning the expected 
confidence range:

| Input type | LLM score | Stylometric | Combined | Attribution |
|---|---|---|---|---|
| Clearly human (casual ramen review) | 0.2 | 0.2463 | 0.2162 | `likely_human` |
| Clearly AI (paradigm-shift paragraph) | 0.8 | 0.3867 | 0.6554 | `uncertain` |
| Borderline: formal human writing | 0.7 | 0.3705 | 0.5847 | `uncertain` |
| Borderline: lightly edited AI | 0.2 | 0.3793 | 0.2628 | `likely_human` |

The clearly-AI 3-sentence paragraph landed as `uncertain` rather than 
`likely_ai` , not a bug, but Edge Case 1 (short text) from the design spec 
playing out in real data. The stylometric signal returned only 0.387 on a 
3-sentence paragraph because variance and TTR are statistically unreliable 
on minimal data. The system surfaced honest uncertainty rather than forcing 
a confident AI verdict on a borderline case. A longer AI-generated paragraph 
(8 sentences) later confirmed the `likely_ai` path with a combined score of 
0.7727.

### Two Example Submissions With Noticeably Different Scores

**Example 1 , High confidence, likely human (score: 0.2162)**

Input: *"ok so i finally tried that new ramen place downtown and honestly? 
underwhelming. the broth was fine but they put WAY too much sodium in it and 
i was thirsty for like three hours after..."*

LLM score: 0.2 , casual tone, colloquial expressions, personal anecdote 
all flagged as human-typical. Stylometric score: 0.2463 , high sentence 
length variance and strong vocabulary diversity confirm the same direction. 
Both signals agree strongly. Combined: **0.2162 → `likely_human`**.

**Example 2 , Lower confidence, uncertain (score: 0.5847)**

Input: *"The relationship between monetary policy and asset price inflation 
has been extensively studied in the literature. Central banks face a 
fundamental tension between their mandate for price stability and the 
unintended consequences of prolonged low interest rates..."*

LLM score: 0.7 , formal register and hedged academic language triggered 
AI-typical pattern matching, despite this being human-written. Stylometric 
score: 0.3705 , more neutral, since the text has enough sentences for 
variance to register properly. The two signals disagree: LLM leans AI, 
stylometric leans neutral. Combined: **0.5847 → `uncertain`**. 

This is Edge Case 2 from the design spec , formal human writing in an 
academic register triggering the LLM signal's false-positive pattern. The 
`uncertain` outcome is the correct response: the system acknowledged its 
own ambiguity rather than asserting a verdict it wasn't confident in.

## Transparency Label

The label returned by `/submit` is one of three fixed plain-language strings, 
selected by the `attribution` category. No raw scores or technical terms 
reach the reader , the label does the calibration work in plain language 
instead.

### The Three Variants

**High-confidence AI** (`attribution: "likely_ai"`):

> "This piece shows strong indicators of AI-generated text based on our 
> analysis. If you wrote this yourself, you can request a review."

**Uncertain** (`attribution: "uncertain"`):

> "Our system couldn't confidently determine whether this piece was 
> AI-generated or human-written. This reflects genuine ambiguity in the 
> analysis, not suspicion."

**High-confidence human** (`attribution: "likely_human"`):

> "This piece shows strong indicators of human authorship based on our 
> analysis."

### Design Reasoning

**Why the three variants differ in wording, not just an adjective.** Each 
label is written for a different situation a reader is actually in. 
`likely_human` is one clean sentence , there is nothing to qualify and no 
action needed. `uncertain` explicitly locates the ambiguity in the analysis, 
not the content, because without that clarification most readers interpret 
"uncertain" as quiet suspicion rather than honest ambiguity. `likely_ai` is 
the only variant that carries hedged, evidence-based language ("shows 
indicators of," not "this is AI-generated") and an explicit appeal pointer 
inline , because it is the only variant capable of real reputational damage 
if wrong, and the creator needs both the hedge and the recourse path 
visible at the point they see the verdict.

**Why no raw score is shown to the reader.** The confidence score is a 
weighted average of two signals that can disagree with each other. Showing 
a number like "0.62" to a non-technical reader implies a precision the 
system does not actually have , it suggests a validated statistical 
probability rather than an aggregate signal strength with known blind spots. 
Plain-language sentences communicate the right amount of uncertainty instead.

**Confirmed reachable during testing.** All three variants were triggered 
during Milestone 5 testing:
- `likely_human` , porch/sunset text, combined confidence 0.3426
- `uncertain` , AI paradigm-shift paragraph (3 sentences), combined 
  confidence 0.6554
- `likely_ai` , 8-sentence uniform AI paragraph, combined confidence 0.7727
## Rate Limiting

Rate limiting is applied to `POST /submit` only. `GET /log` and 
`POST /appeal` are not rate-limited , a creator checking their appeal status 
or a reviewer reading the log should never hit a wall.

### Limits Chosen
10 requests per minute

100 requests per day

Implemented with Flask-Limiter, keyed per client IP, using in-memory 
storage. Exceeding either limit returns HTTP 429 (Too Many Requests).

### Reasoning

**10 per minute** reflects realistic burst behavior for a legitimate creator. 
A writer submitting multiple drafts of the same piece in quick succession , 
revising and re-checking , might reasonably hit the endpoint several times 
within a minute. 10 leaves headroom for that without blocking normal use. 
An adversarial script flooding the endpoint to probe the classifier or 
exhaust Groq API quota would exceed 10 requests per minute immediately , 
that's the behavior this limit is designed to stop. The asymmetry matters: 
the limit is generous enough that a real user doing real work never hits it, 
but tight enough that automated abuse is blocked on the first burst.

**100 per day** reflects realistic volume for even a prolific creator. A 
writer submitting ten pieces a day across multiple revision cycles would 
stay well under 100. The day cap exists as a secondary defense against 
sustained low-and-slow abuse that stays under the per-minute limit , someone 
sending 9 requests per minute continuously would exhaust 100 in about 11 
minutes and be blocked for the rest of the day. It also protects Groq API 
usage, since every successful `/submit` call makes one external API call to 
the Groq endpoint.

### Evidence , Rate Limit Triggering

12 rapid requests were sent to `/submit` during testing. The first 10 
returned 200; requests 11 and 12 returned 429:

Request  1: 200

Request  2: 200

Request  3: 200

Request  4: 200

Request  5: 200

Request  6: 200

Request  7: 200

Request  8: 200

Request  9: 200

Request 10: 200

Request 11: 429

Request 12: 429
## Known Limitations

### 1. Short text makes the stylometric signal unreliable

Any submission with fewer than 3 sentences produces statistically 
meaningless variance and TTR scores , there simply aren't enough data 
points for coefficient of variation to capture anything real. This was 
observed directly during Milestone 4 testing: a clearly AI-generated 
3-sentence paragraph scored only 0.387 on the stylometric signal despite 
the LLM signal returning 0.8. The combined score landed at 0.655 → 
`uncertain` instead of `likely_ai`.

The system flags this internally with `low_confidence_data: true` in the 
stylometric result, but that flag does not currently change the scoring 
logic , the same weighted average runs regardless. A short poem, a 
one-paragraph excerpt, or a social media caption will always produce a 
stylometric score that reflects noise more than authorship. For these 
content types, the system is effectively running on Signal 1 alone, which 
means the asymmetric threshold design is the only protection against a 
false positive.

### 2. Formal and academic writing triggers LLM false positives

Careful, structurally uniform prose , academic writing, legal writing, 
professional copywriting, or writing by someone who is meticulous in a 
second language , shares surface features with AI-generated text that 
Signal 1 is trained to recognize. During testing, a formal human-written 
paragraph about monetary policy scored 0.7 on the LLM signal, pushing the 
combined score to 0.585 → `uncertain` despite being genuinely human-authored.

This is the most consequential limitation because it is the failure mode 
most likely to result in a false positive on a real creative platform , 
and a false positive is the worst outcome by design (see Confidence 
Scoring, asymmetric thresholds). The `uncertain` outcome in the monetary 
policy case is the system doing the right thing: surfacing ambiguity 
rather than asserting a wrong verdict. But a creator who writes naturally 
in a formal register will consistently see `uncertain` labels on their 
work, which may feel indistinguishable from quiet suspicion.

### 3. Lightly edited or casually prompted AI text evades detection

A creator who generates a draft with an LLM, prompts it toward an 
informal register, and makes a handful of personal edits produces text 
that neither signal handles well. Signal 1 no longer matches what it has 
learned to associate with AI-typical text; Signal 2 measures structure, 
not provenance. During testing, a lightly edited AI-output paragraph 
scored 0.2 on the LLM signal and 0.379 on stylometric , combined 0.263 
→ `likely_human`.

This is the accepted cost of the asymmetric threshold design. The system 
was deliberately calibrated to fail more often in this direction (diffuse 
harm to platform trust) than in the false-positive direction (concentrated 
harm to one creator's credibility). That tradeoff is a design choice, not 
an oversight , but it means the system should not be described as reliably 
catching AI content. It is more accurately described as reliably protecting 
human creators from wrongful flagging, at the cost of some AI content 
slipping through.

### 4. Run-to-run score variance from the LLM signal

Even at temperature 0.1, the LLM signal is not perfectly deterministic. 
During testing, the same porch/sunset text submitted twice four minutes 
apart returned scores of 0.2 and 0.4 , crossing the `likely_human` 
threshold boundary between runs. This means a creator who submits the 
same piece twice could receive different attributions, and a borderline 
case that lands as `uncertain` on one run might land as `likely_human` on 
another. This is a direct argument against automated re-classification on 
appeal: re-running the pipeline on the same text would not reliably 
resolve a contested case, it would mostly reproduce a verdict within a 
noise range.

## Spec Reflection

### One way the spec helped

The asymmetric threshold design in planning.md Section 2 , written before 
a single line of code existed , directly shaped every downstream decision 
in ways that would have been much harder to retrofit after the fact. The 
specific argument (a false positive costs a specific person their 
credibility; a false negative costs the platform diffuse trust) produced 
concrete numbers: `likely_ai` starting at 0.75 rather than 0.5, 
`likely_human` ending at 0.35, the `uncertain` band covering the largest 
share of the range by design. Those numbers then determined the label 
design (only `likely_ai` gets hedged language and an appeal pointer), the 
appeals workflow reasoning (appeal exists specifically because false 
positives are the worst outcome), and the Known Limitations framing (edge 
case 3 , lightly edited AI slipping through , is named as an accepted 
cost, not a bug to fix). Without the spec forcing that reasoning to exist 
before implementation, these pieces would likely have been built 
independently and probably inconsistently , the threshold might have been 
0.5 by default, the label text might not have included the appeal pointer, 
and the known-limitations section would have had no principled framing for 
why the system tolerates certain failures.

### One way implementation diverged from the spec

planning.md's Signal 2 description originally framed punctuation density 
as a measure of "rhythm consistency" , the idea that AI text has more 
consistent punctuation patterns across a piece than human writing does. 
During Milestone 4's setup, before any code was written for that signal, 
it became clear the metric as actually defined , commas, semicolons, and 
em-dashes divided by sentence count , produces a single per-text average. 
A single average measures overall density, not consistency over time. 
Those are genuinely different things: a text could have uniformly low 
punctuation (consistent but sparse) or wildly varying punctuation that 
averages out to a moderate density (inconsistent but average-looking). 
The metric couldn't distinguish them.

The resolution was to reframe the metric's justification rather than 
change the calculation: punctuation density is now justified as a proxy 
for elaborated, clause-heavy sentence construction (which AI prose tends 
toward), not as a consistency measure. That narrower, more honest 
justification also changed how much the metric should be trusted , it 
became the weakest of the three stylometric components and was weighted 
accordingly at 20%, rather than an equal third. The planning.md spec was 
updated to reflect this before the implementation prompt was written, 
so the code was built against the corrected version. The lesson: writing 
a spec that specifies both what a metric calculates AND what claim that 
calculation supports catches this kind of mismatch before it becomes a 
bug , in this case, a metric that would have been silently 
misinterpreted at the formula level.

## AI Usage

I personally designed the system architecture, wrote all of planning.md 
before any code existed, made every threshold and weighting decision, 
chose both detection signals and justified their combination, and ran all 
testing and verification. I used Claude Code specifically for code 
generation against sections of the pre-written spec , treating it as a 
tool that translates a detailed contract into code, not as a design 
decision-maker. Two specific instances where the output required review 
and correction:

### Instance 1: Signal 1 validation logic in signals.py

I directed Claude Code to add type and range validation for 
`ai_probability` inside `score_llm_signal` , checking that the model's 
returned value was a number between 0.0 and 1.0 before passing it 
downstream, and returning the same structured failure dict on any 
violation. The generated code added a check I hadn't specified: 

```python
if isinstance(ai_probability, bool) or not isinstance(ai_probability, (int, float)):
```

The explicit `isinstance(ai_probability, bool)` rejection wasn't in my 
prompt. I reviewed it rather than accepting it blindly, and kept it after 
understanding why it was there: in Python, `bool` is a subclass of `int`, 
so `isinstance(True, int)` evaluates to `True`. Without the explicit bool 
rejection, a model response of `{"ai_probability": true}` would silently 
pass the type check, get compared against `0.0 <= True <= 1.0` (which 
evaluates to `True` since Python treats `True` as 1), and a boolean would 
slip through the entire pipeline disguised as a valid score of 1.0. The 
generated code caught a real Python-specific edge case my prompt didn't 
anticipate. I verified this was correct before moving on , not just 
accepting it because it looked plausible.

### Instance 2: Confidence scoring logic in scoring.py

I directed Claude Code to implement `compute_confidence` in a new 
`scoring.py` file, combining both signal scores as a weighted average 
with named constants matching my planning.md spec exactly: `LLM_WEIGHT = 
0.65`, `STYLOMETRIC_WEIGHT = 0.35`, `LIKELY_AI_THRESHOLD = 0.75`, 
`LIKELY_HUMAN_THRESHOLD = 0.35`. The generated code matched all four 
constants correctly , I verified this line by line against planning.md 
Section 2's threshold table before running any tests, specifically because 
the Milestone 4 instructions warn that "AI tools sometimes implement 
reasonable-looking scoring that silently diverges from your specified 
ranges."

The generated code also added one thing I hadn't specified: 
`CONFIDENCE_PRECISION = 4` as a named module-level constant controlling 
the rounding precision in `round(combined, CONFIDENCE_PRECISION)`, rather 
than a bare `4` inline. I kept this as a genuine improvement , if the 
precision ever needed changing, there would be one place to update rather 
than hunting through the function body. I then ran the four Milestone 4 
reference inputs and manually verified the math: `(0.65 × 0.8) + (0.35 × 
0.3867) = 0.6554`, confirmed against the script output. The constants 
matching and the math checking out independently are what confirmed the 
implementation was correct , not just that it ran without errors.

### Instance 3: The duplicate decorator catch

When adding rate limiting to `app.py`, Claude Code produced a duplicate 
`@app.route("/submit", methods=["POST"])` decorator , the route decorator 
appeared twice in a row before `@limiter.limit(...)`. I caught this by 
reading the generated code before running the server, not by running it 
and debugging the error. Flask would have raised an `AssertionError` on 
startup about duplicate endpoint names , visible immediately, but only 
if you run it first. Reading before running is the literal instruction 
on the Project 4 page ("edit before using; don't paste blindly") and 
the reason these review steps exist in the workflow. I deleted the 
duplicate line directly in VS Code rather than re-prompting Claude Code 
for a two-line fix.