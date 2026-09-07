---
title: "How Much Evidence Is Enough? Determining the Minimum Message Budget for Classifying Online Money Gaming Channels on Telegram"
institution: "Centre for Development of Advanced Computing (C-DAC), Hyderabad"
draft: "0.1 — working draft"
date: "2026-09-03"
---

<!--
DRAFT STATUS. Chapters 1, 3 and 5 are written. Chapter 2 is an outline with the topics that
must be covered and NO invented citations — every reference has to be sourced before this
leaves the building. Chapter 4 carries the pilot measurement and is marked as such.

Front matter (title page with the C-DAC logo, list of figures, list of tables, contents,
pagination) is produced at render time, not written here. See `scripts/study_report.py`.
-->

# Chapter 1 — Introduction

## 1.1 Background

Telegram is a widely used messaging platform whose combination of large public broadcast
channels, private invite-only groups and minimal identity requirements has made it a common
distribution surface for the promotion of online money gaming. In the Indian context this
category covers activities that are unlawful under state and central legislation: sports
betting, casino and slot play, card and lottery games, colour- and crash-prediction games,
fantasy contests played for stake, and the resale of betting accounts, commonly advertised as
"IDs".

Telegram exposes a documented client protocol, MTProto, through which a client may read the
message history of a channel it can address. This work uses Telethon, a Python implementation
of that protocol, as the collection layer of a breadth-first crawler: a channel's recent
messages are read, every onward reference to another channel is extracted (forwards, `@`
mentions, `t.me` links and invite hashes), the channel is scored, and references judged worth
following are queued.

The system in question has been in continuous operation and, at the time of writing, holds
**13,480 known channels, of which 6,318 have been crawled**, and **1,729,105 stored messages
across 6,294 channels** (measured 2026-09-03).

## 1.2 Motivation

Collection is not free. Telegram rate-limits aggressively, and the operations that expand a
crawl — resolving a username, checking an invite — are the ones most likely to attract a
multi-hour flood wait. The crawler therefore operates under a self-imposed per-account budget,
and its throughput is bounded by that budget rather than by bandwidth or storage.

Within that constraint, one parameter governs how much of each channel is read:
`MESSAGES_PER_CHANNEL`. **It was set to 300 without measurement.** The figure is arbitrary. It
has nonetheless shaped the entire corpus: 3,457 channels hold at least 300 stored messages and,
before the collection described in Chapter 3, only 27 held 1,000.

That is a self-obscuring parameter. The corpus produced under a cap of 300 cannot be used to
evaluate whether 300 was correct, because the evidence that would settle the question is
precisely the evidence the cap declined to collect. Establishing the right value therefore
requires deliberate over-collection on a sample, which is what this study does.

The question has direct operational consequence. Reading fewer messages per channel means more
channels per unit of budget; reading more means better-founded verdicts on each. Approximately
**87% of crawl budget currently lands on channels that are subsequently classified as
irrelevant**, so the trade is not academic.

## 1.3 Overview of this report

The study asks two questions and keeps them separate.

**Q1 — the machine question.** Given the first *N* most recent messages of a channel, how well
does automated classification agree with a human judgement made from the full available
history, as *N* varies?

**Q2 — the human question.** How far into a channel's history must a trained analyst read
before they are able to decide? This is measured as a *stopping point* rather than a fixed
budget, because a reader does not consume a quota — they stop when the evidence is conclusive.

Q2 supplies the ceiling for Q1. Without it, a classifier scoring poorly at *N* = 5 cannot be
distinguished from a problem that is genuinely unanswerable at *N* = 5.

Chapter 2 reviews related work. Chapter 3 sets out the corpus, the sampling design, the
labelling protocols and the analysis plan. Chapter 4 reports results. Chapter 5 states the
conclusions, the recommended value of `MESSAGES_PER_CHANNEL`, and the limitations.

---

# Chapter 2 — Literature Review

> **DRAFT NOTE.** This chapter is an outline of the ground that must be covered. **No citations
> have been inserted, deliberately.** Every reference below must be located and read before it
> is cited; a plausible-looking bibliography assembled without that step is worse than none.

## 2.1 Illicit activity on messaging platforms
Studies of Telegram as a distribution channel for illicit goods and services; measurement
methodology used in that literature; how channel discovery is typically bootstrapped.
`[REFERENCES PENDING]`

## 2.2 Online gambling promotion and its regulation in India
The relevant statutory position: the Public Gambling Act, state-level amendments, the
skill-versus-chance distinction and its treatment in Indian courts, and recent central
legislation and advisories on online money gaming. `[REFERENCES PENDING — statutory sources
must be cited to their text, not to secondary reporting]`

## 2.3 Text classification under limited evidence
Learning curves and sample-size effects in text classification; early-stopping and
cascade classifiers; the general finding that performance saturates and the specific question
of where. `[REFERENCES PENDING]`

## 2.4 Keyword and lexicon methods versus learned representations
Strengths and known failure modes of lexicon matching for adversarial domains, including
vocabulary drift and deliberate obfuscation. Relevant to this corpus, where operators title
channels in mathematical-bold Unicode and concatenate brand names. `[REFERENCES PENDING]`

## 2.5 Human annotation, inter-rater reliability, and gold standards
Cohen's and Fleiss' kappa; the effect of annotator disagreement on measured classifier
performance; the argument that human agreement bounds achievable accuracy. `[REFERENCES
PENDING]`

## 2.6 Time-to-event and censored observations
Survival analysis where an event may not be observed within the observation window. Directly
applicable here: a positive verdict has an event time, a negative verdict is right-censored.
`[REFERENCES PENDING]`

## 2.7 Gap addressed by this work
To the authors' knowledge no published work establishes an evidence budget for channel-level
classification on Telegram, nor compares a machine learning curve against a measured human
stopping-point distribution on the same channels. `[VERIFY THIS CLAIM BEFORE PUBLICATION]`

---

# Chapter 3 — Methodology

## 3.1 Collection

Messages were collected with Telethon over MTProto. Channels enter the corpus through a
breadth-first frontier: a seed set nominated by analysts, expanded by following references
extracted from the messages of channels already read.

Two properties of the collection layer bear on the design.

**Per-account addressing.** Telegram issues an access key (`access_hash`) per account per
channel. A channel resolved by one account cannot be read by another. This constrains which
channels could be re-collected for this study (§3.3).

**Media is not required.** Message text, extracted indicators, onward references and the media
*count* are identical whether or not attachments are downloaded; only the stored bytes differ.
Measured on a channel where 2,118 of 2,120 stored posts carry an attachment, 150 messages took
**132 s with downloads and 2.3 s without — a factor of 58.** All collection for this study was
performed with downloads disabled.

## 3.2 The sampling frame

The study cohort is **1,000 channels**, drawn once on 2026-09-02 with a fixed random seed
(0.42) so that the sample is reproducible from the same corpus.

Channels were eligible if they had been crawled and held at least 100 stored messages. The
sample is **stratified on the incumbent classifier's own output**, with the following
allocation:

| Stratum | Classifier label | Sampled | Design weight |
|---|---|---|---|
| gambling | High Risk (Gambling) | 300 | 1.98 |
| medium | Medium Risk | 150 | 2.15 |
| crypto | Crypto (non-gambling) | 250 | 5.45 |
| clean | Low Risk / Clean | 280 | 6.04 |
| other | everything else | 20 | 1.90 |

Two points about this, both of which a reader will reasonably challenge.

**Stratifying on the classifier's output is not circular.** It determines only which channels
are *looked at*. It does not determine the label: the classifier's verdict is withheld from the
annotator (§3.4), and the design weight recorded against each row restores population
prevalence in analysis.

**The gambling and medium strata are deliberately over-sampled.** Drawn proportionally, 1,000
channels would have yielded roughly 105 positive cases, and every per-stratum interval in
Chapter 4 would have been too wide to support a conclusion.

## 3.3 Deliberate over-collection

To evaluate budgets above 300 the cohort had to be re-read more deeply. A `FETCH_HISTORY` task
was queued for each cohort channel with a limit of 1,000 messages and media downloads disabled.

Three properties of that job are worth recording because each would otherwise contaminate the
result:

1. **No resolve budget was consumed.** Every cohort channel already held an access key, so the
   re-collection cost nothing in the operation that constrains crawl throughput.
2. **The tasks were queued at `DISCOVERED` origin, not `ANALYST_REQUEST`.** A read passes its
   origin to everything it discovers, less a decay term. Queued at the higher tier, a thousand
   deep reads would have placed their discoveries ahead of the entire pending frontier,
   silently reordering the production crawl as a side effect of the experiment.
3. **235 channels were withdrawn.** The only account holding an access key for them had been
   deactivated, so no active crawler could read them. They remain in the cohort at their
   existing depth; they cannot reach the upper rungs. The withdrawal is recorded against each
   task rather than the tasks being deleted.

Collection status is reported in Chapter 4. `[FINAL COUNTS PENDING]`

## 3.4 The labelling criterion

All annotators answer one question, served to the screen from a single definition in the
source rather than written into the interface:

> Does this channel promote online money gaming — betting, casino, slots, poker, card or
> lottery games, sports or fantasy wagering, colour and crash prediction, or the sale of
> betting IDs?

Two clarifications are shown alongside it, and both were added in response to observed
disagreement during the first pass.

**Audience is not part of the question.** A channel promoting an international casino is a
positive case even though it is not what enforcement would act upon. Whether a channel targets
an Indian audience is recorded separately, as a channel attribute. Folding the two into one
button would make an out-of-scope casino and a cryptocurrency trading channel indistinguishable
in the data.

**The following are not money gaming:** cryptocurrency trading, OTC desks, airdrops and pump
calls; stock, forex and commodity tips; general promotion, referral and earning schemes with no
stake; and video gaming with nothing wagered.

**Information withheld from the annotator.** The classifier's label, risk score and reasons;
the niche-match flag; the India-targeting flag; and Telegram's restriction status. The first
group is withheld because an annotator who can see the machine's answer drifts toward agreeing
with it, which would reintroduce the circularity the gold set exists to remove. Restriction
status is withheld because Telegram's own reason text reads `law (India)` on 23 corpus
channels, which discloses the answer for precisely the cases that matter most.

## 3.5 Protocol A — full-window labelling

Each channel is presented with its title, username, member count, language, bio, and **25 posts
spread evenly across the whole stored window**. The annotator answers *yes*, *no* or
*can't tell*.

The spread is deliberate: the most recent 25 posts describe the last week, so a channel that ran
betting promotions for a year and has since gone quiet would read as clean from its tail.

This pass answers *"what is this channel"* and its output is the **reference standard** against
which Protocol B and the classifier ladder are both scored.

**Completed 2026-09-02:** 1,000 channels, one annotator. 164 *yes*, 834 *no*, 2 *can't tell*.

**A correction applied to this pass is recorded in the data.** Forty-two channels whose titles
named a gambling product outright had been judged *no* under an earlier, unwritten reading of
the criterion in which non-India-facing channels were excluded. On review against the criterion
as now written, 22 were changed to *yes* and 20 were confirmed as *no* — the latter being
mostly clubs advertising poker explicitly played for no stake, industry-facing marketing
channels, and one keyword false positive. **These 22 rows carry `source = 'assistant'`** and can
be excluded from any analysis; the count is reported wherever the reference standard is used.

## 3.6 Protocol B — progressive labelling

This is the protocol that answers Q2.

The annotator is shown the **five most recent posts** and may request more. Requesting more
steps through a fixed ladder — 5, 10, 25, 50, 100, 200, 300, 500, 700, 900, 1,000 — identical
to the budgets at which the classifier is evaluated (§3.7), so the two curves are directly
comparable. Revealing is an explicit action rather than a scroll, so that the recorded number
reflects evidence the annotator asked for rather than text that passed under their eyes.

Recorded per judgement: the verdict, the rung, the messages actually shown, the words actually
shown, and the elapsed time.

Three design decisions:

**Most recent *N*, newest first.** This is what the crawler reads. An annotator shown a spread
across the whole history would be answering a different question from the classifier being
compared with them.

**A negative verdict requires at least 25 messages.** Positive and negative evidence are not
symmetric. A *yes* has a natural stopping point — the first conclusive post. A *no* has none:
absence cannot be demonstrated, only run out of. A *no* at five messages therefore carries
almost no information while being the least effortful response available, and is refused.

**"Ran out" and "did not help" are distinguished.** The requested rung and the messages
actually shown are stored separately. A channel holding 180 posts, judged at rung 300, is not
evidence that further reading would not have helped; it is evidence that there was nothing
further to read. Conflating the two would understate the value of depth on exactly the
channels the production cap truncates.

### 3.6.1 Annotator allocation

`[TO BE CONFIRMED]` Proposed: eight annotators, of whom all eight judge a **shared core of 150
channels** and four continue through the remaining channels, split without overlap. The shared
core supports a Fleiss' kappa across all eight raters and permits leave-one-rater-out
robustness checks; the split provides coverage without paying for redundancy that adds little.

One annotator additionally repeats Protocol B on the shared core having already completed
Protocol A on it. Because this is the same person judging the same channels under both
protocols, it isolates the protocol effect from the person effect.

## 3.7 The classifier ladder

For each cohort channel and each budget *N*, the incumbent heuristic classifier is re-run over
**only the most recent *N* messages**, and its verdict compared with the reference standard.

Every input is cut to the budget, not only the message text. The classifier also consumes the
media count and the set of domains observed; supplying the full domain set alongside a
truncated text set would credit it with evidence the budget did not buy. The channel title,
username and bio are free at every rung, because the crawler holds them from the resolve before
reading any message — which is why the curve begins above chance.

Image OCR text is excluded. It is not a message, has no position in the history, and cannot be
truncated to a message budget honestly. Production scoring includes it, so absolute figures
here run slightly below production; a sensitivity run with OCR included is reported in §4.6.
`[PENDING]`

## 3.8 Analysis plan

Fixed before the full data were collected.

**Primary outcome (Q2):** the distribution of stopping points, reported separately for positive
and negative verdicts. Positives are event times. Negatives are **right-censored** at the rung
reached; a Kaplan–Meier estimator is used so that a channel ruled out at rung 300 contributes
"not yet decided by 300" rather than being dropped or counted as an event.

**Primary outcome (Q1):** agreement between classifier and reference standard as a function of
*N*, reported as precision, recall and F1 against the positive class, with bootstrap confidence
intervals over channels.

**Reported in both units.** Messages and words. 15% of stored messages carry no text at all,
and the median message holds 15 words against a mean of 44, so a budget expressed in messages
varies by roughly an order of magnitude in the information it delivers.

**Weighting.** Population-level figures apply the design weights of §3.2. Per-stratum figures
are unweighted and stated as such.

**The recommendation for `MESSAGES_PER_CHANNEL`** is the smallest *N* at which the estimated
proportion of positive channels already identified reaches 95%, subject to the classifier curve
not still improving materially at that point.

---

# Chapter 4 — Results and Analysis

> **DRAFT STATUS.** §4.2 is a pilot on 98 channels and is labelled throughout as preliminary.
> All other sections await the completion of collection and of Protocol B.

## 4.1 Corpus and collection

`[PENDING — final table: channels queued, collected, withdrawn, failed; resulting depth
distribution across the cohort]`

Interim, 2026-09-03: 355 of 763 eligible channels re-collected; 226 cohort channels now hold at
least 1,000 stored messages, against 12 before the exercise began.

## 4.2 The classifier ladder — preliminary

**Pilot only: 98 labelled channels, positive class taken as High Risk (Gambling) or Medium Risk
per the crawler's own expansion rule.**

| *N* | Mean words | Precision | Recall | F1 |
|---|---|---|---|---|
| 5 | 275 | 0.83 | 0.53 | **0.65** |
| 10 | 496 | 0.83 | 0.53 | **0.65** |
| 25 | 1,231 | 0.71 | 0.53 | 0.61 |
| 50 | 2,435 | 0.67 | 0.53 | 0.59 |
| 100 | 4,817 | 0.52 | 0.58 | 0.55 |
| 200 | 9,299 | 0.46 | 0.58 | 0.51 |
| 300 | 13,303 | 0.39 | 0.58 | 0.47 |

Two observations, both preliminary.

**Agreement is highest at the smallest budget and declines monotonically.** Recall is
approximately flat (0.53 → 0.58): the great majority of channels this classifier will ever
identify are identified within the first five messages. Precision falls from 0.83 to 0.39.

**The mechanism is visible in the scores.** Mean risk score by budget:

| *N* | Reference-negative channels | Reference-positive channels | Separation |
|---|---|---|---|
| 5 | 1.4 | 31.3 | 22× |
| 50 | 4.3 | 36.4 | 8× |
| 300 | 14.5 | 44.5 | 3× |

The classifier accumulates keyword evidence without normalising by text volume. Supplying
13,303 words rather than 275 raises the score of negative channels roughly tenfold while
raising that of positive channels by a factor of 1.4. Against a fixed decision threshold the
separation collapses.

If this survives the full sample, the conclusion is not that 300 is too small but that **it is
too large for this classifier**, and the remedy is a design change — normalise the score by
volume, or score a fixed-size window — rather than a change to the collection budget.

## 4.3 The human stopping point
`[PENDING — Protocol B]` Kaplan–Meier curve; median and 90th percentile messages-to-decision
for positive verdicts; censoring pattern for negatives; the same in words.

## 4.4 Human agreement
`[PENDING]` Fleiss' kappa on the shared core; pairwise agreement; the *can't tell* rate as a
function of rung, which is the most direct available measure of insufficient evidence.

## 4.5 Machine against human ceiling
`[PENDING]` The two curves on one axis. Headroom at each budget.

## 4.6 Sensitivity
`[PENDING]` With and without OCR text; excluding the 22 assistant-corrected reference rows;
per-stratum breakdown; weighted against unweighted.

---

# Chapter 5 — Conclusions and Future Work

## 5.1 Conclusions
`[PENDING — must follow from Chapter 4 and not precede it]`

The recommendation on `MESSAGES_PER_CHANNEL` will be stated here with its supporting interval
and the conditions under which it holds.

## 5.2 Threats to validity

Written now, deliberately, so that the results are read against them rather than after them.

**The cohort is drawn from crawled channels**, so it inherits whatever selection bias the
existing frontier carries. It describes the channels this crawler reaches, not Telegram.

**The reference standard is one annotator** for the full 1,000. Protocol B introduces
additional raters, but the reference itself remains single-rater outside the shared core.

**Twenty-two reference labels were produced by an automated assistant** under human
instruction, and are flagged as such. Every analysis that uses the reference standard reports
results with and without them.

**Median judgement time on the first pass was 1.0 s**, with 48% of judgements made in under one
second. This is consistent with rapid recognition by an experienced analyst — a large fraction
of the corpus is Russian-language cryptocurrency promotion, which is dismissed on sight — but it
means the first pass cannot be characterised as a careful reading of 25 posts in every case.
Protocol B, which records reading depth explicitly, is the corrective.

**The classifier evaluated is one specific heuristic.** Conclusions about the shape of the
curve may not transfer to a learned classifier.

**Collection continued during labelling.** A channel judged early may hold more messages later.
This does not invalidate a recorded stopping point, but it means depth availability differs
across the labelling period, and the date of each judgement is retained.

## 5.3 Future work

**Volume normalisation.** If §4.2 holds, the immediate change is to the scoring function rather
than the budget.

**A learned representation.** Local sentence embeddings with a classification head, evaluated
on the same cohort and the same ladder. Deferred until the reference standard is multi-rater;
with roughly 164 positive cases the interval on any such estimate would be wide.

**Two-stage collection.** If the stopping-point distribution is as skewed as the pilot suggests,
a cheap first pass over many channels followed by deep reading of only the undecided ones
dominates a fixed budget for every channel.

**Extension beyond message text.** Image OCR is collected but not yet part of the ladder.

---

# References

`[PENDING — see the note at the head of Chapter 2. No reference is to be listed here until it
has been read.]`
