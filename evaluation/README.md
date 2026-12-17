# Evaluation of the issue matching

[Interactive report](https://itikelabhaskar.github.io/TravelSathi/benchmarks.html) · [Public rail posts](rail-posts.md) · [Synthetic language challenge](challenge.md) · [Vector sizes and API latency](open/profile.json)

The rail dataset tests agreement with the publisher’s categories at desk level. The synthetic set tests issue selection in multiple languages, including urgent and unrelated inputs. The different labels and populations make their accuracy percentages unsuitable for direct comparison.

## Start with the open challenge

[The public challenge](challenge.md) covers the current 22 issues. It includes every prompt, its expected label, the observed outputs and the local embedding vectors. Start here to check the results without the event key or model weights.

Run from the repository root with Python 3.12 and the virtual environment active. Set `PYTHONPATH=src` as described in the [setup instructions](../README.md#run-locally).

```sh
python -m pip install -r requirements-test.txt
python -m evaluation.challenge
python -m evaluation.challenge --mode rail --language te --errors
python -m evaluation.challenge --case C060
python -m evaluation.profile
python -m evaluation.rail_metrics
```

The command validates the fingerprints, recalculates the matches and rescans both text baselines. It uses saved query vectors, so these checks do not establish that a new checkpoint will behave identically. The [capture instructions](challenge.md#reproduce-the-run) explain how to rerun inference.

## What we checked before scoring

The [reference audit](audit.py) covers all 541 inputs. There are 366 positive issue examples, 81 unrelated examples, 32 rights inputs and 62 texts for 31 source-linked passages. Eight repeats across separate retrieval pools leave 533 distinct normalized strings. No duplicate competes in its own pool and no distinct pair reached 90% character similarity under the audit. These checks cannot detect every semantic duplicate.

- The examples are short utterances or complete clauses. They already fit in 8–102 tokens including the model prefix, so splitting them further risks separating a condition from its outcome. Use the optional tokenizer argument to check lengths against the local checkpoint.
- The review flagged limited Tamil-script coverage and a distinction worth testing with staff. One example in the aircraft cleanliness category describes the airport washroom near a gate. A terminal operator and a cabin crew would need separate routing in a real service. We kept the reference snapshot fixed for this evaluation.
- The script count is a proxy. It cannot distinguish Marathi from Hindi, or English from romanized inputs. We have no independent fluent-speaker sign-off for every language.
- See the [source ledger](../docs/source-ledger.csv) for attribution and handling. The [external post filters](rail-posts.md#what-survived-cleaning) apply only to the offline study. Passenger input retains useful facts such as the duration of a delay.

## Historical comparison

The early experiments below tested 21 issues. The sealed run predates the 22nd category. The original CSV is withheld. Its fingerprint and per-error records can be inspected, but the sealed run cannot be reproduced from this repository alone. The four development sets remain available. Running the current model on them can produce different results because the shipped catalogue has changed.

### Development experiments

```
python -m evaluation.run                 # tuning sets, v1 and v2, writes results.json
python -m evaluation.overlap             # checks that no card example copies a tuning text
python -m pytest -q tests/test_evaluation.py tests/test_matching.py
```

The tuning runner requires local dependencies and weights with `PARAM_BACKEND=local`. It writes `results.json`, so use a disposable checkout to preserve the original report. Overlap checks and standard tests do not load weights.

## Protocol

1. `fresh.csv` was written by a text generator during dataset preparation from issue names only. It was a test set once. Its rows were looked at while v2 was built, so it is now a tuning set and its scores are labelled "tuned on".
2. A second set (the blind set) was written the same way before any tuning. Its SHA-256 is in `blind.sha256`. It was held back during tuning. `run.py --blind` refuses to run on a file with another hash.
3. Tuning data: `fresh.csv`, `tune.csv` (203 texts written for this work, before any card was changed), `fixtures/replay.csv` and `fixtures/heldout.csv`. All four are labelled "tuned on".
4. Allowed changes: more example phrases and decoys in several languages and in Latin-letter Hindi and Tamil. Also plain arithmetic on Param 2 vectors: centring, mean of the top-k scores, a margin or threshold, a softmax temperature. Not allowed: another model, a trained classifier or fitted weights, keyword or regex rules, changing a label in a tuning set.
5. No example phrase may copy or lightly reword a tuning text. `evaluation/overlap.py` checks this (character similarity of 0.75 or word overlap of 0.6 counts as a copy), and a test runs it on the shipped cards.
6. Settings were chosen by leave-one-language-out cross-validation over all tuning texts (12 language labels). For each held-out language the settings were fitted on the other languages. We prefer the simplest setting whose score is within noise of the best.
7. About three rounds of tuning were done, then the cards were frozen. The blind set is scored once, v1 next to v2.

Tuning texts: 125 fresh (105 in-scope, 20 off-topic), 203 tune (155 in-scope, 48 off-topic), 30 replay and 40 heldout (all in-scope). Together 398 texts, 330 in-scope and 68 off-topic.

## What changed

Cards (`src/app/content/cards.json`, examples and decoys only): from 47 to 349 example phrases, and from 10 to 81 decoys. The new phrases cover all 11 labels, Hinglish and Tanglish typing. The decoys are off-topic texts that share words with the cards (hotel AC, bus, home water, stolen phone at a stadium). One old example was removed because it copied a tuning text. `cards_v1.json` is the old file.

Matcher (`src/app/matching.py`):

- Centring: the mean of the card example vectors is subtracted from every example, decoy and query vector, and each result is scaled to length 1. The stored report vectors stay raw, because `src/app/main.py` compares them with each other.
- Each card keeps its best example score (the maximum).
- The scores of the cards of the travel mode and the best decoy score go through one softmax with temperature 0.03. `Scored.score` is the card's share (0 to 1). The off-topic part is the rest.
- sure: the best card holds at least 0.5 and more than the off-topic part.
- Danger question: asked when the shares of the urgent cards add up to 0.2 or more. v1 asked when either of the two best cards was urgent.

v1 in the comparison is the cards in `cards_v1.json` with the old rule: raw cosine, maximum per card, "sure" when the best card beats the best decoy, danger question when one of the top two cards is urgent.

## Controlled comparisons

Historical cross-validation on the 21-card catalogue. Log loss is lower when better.

| Idea | Log loss | Notes |
| --- | --- | --- |
| Raw cosine, maximum, softmax | 0.453 | v1 style scoring |
| Centring, maximum (chosen) | 0.136 | far better than raw, outside noise |
| Centring, mean of top 2 | 0.138 | no gain over the maximum |
| Centring, mean of top 3 | 0.167 | worse, more reports marked not sure |
| Centring, mean of top 2 for cards and for decoys | 0.125 | within noise of the chosen one, so not used |
| Off-topic bias of plus or minus 0.02 | 0.137 to 0.139 | no gain |

The temperature was 0.03 in every fold (grid 0.02 to 0.08). More examples and decoys did most of the work for Hinglish, Tanglish and off-topic texts. Centring made the shares usable: without it the top cards score 0.88 and 0.89 and no temperature separates them.

## Results on the tuning sets (tuned on)

These sets were used to choose v2. They show that the changes work on texts like these, and nothing else.

| Set | Version | top-1 | top-2 | off-topic flagged | danger caught | false danger | in-scope uncertain | wrong merges |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| fresh | v1 | 97/105 | 100/105 | 15/20 | 19/20 | 7/85 | 3/105 | 42 |
| fresh | v2 | 101/105 | 102/105 | 19/20 | 20/20 | 0/85 | 2/105 | 18 |
| tune | v1 | 145/155 | 152/155 | 24/48 | 28/29 | 5/126 | 1/155 | 85 |
| tune | v2 | 151/155 | 154/155 | 45/48 | 29/29 | 1/126 | 2/155 | 29 |
| replay | v1 | 30/30 | 30/30 | none | none | 0/30 | 0/30 | 0 |
| replay | v2 | 30/30 | 30/30 | none | none | 0/30 | 1/30 | 0 |
| heldout | v1 | 40/40 | 40/40 | none | 4/4 | 1/36 | 1/40 | 0 |
| heldout | v2 | 39/40 | 40/40 | none | 4/4 | 0/36 | 0/40 | 3 |

Hinglish on fresh: top-1 6/9 for v1, 8/9 for v2. Grouping by top-1 card on fresh: F1 0.833 for v1, 0.922 for v2.

v2 is worse than v1 on three tuning cells: one in-scope replay report marked uncertain, one heldout top-1 miss, and 3 wrong merges on heldout.

Across all tuning sets, top-1 and top-2 are not lower for any language except two single texts: one Hindi top-1 miss (30/31 against 31/31) and one English top-2 miss (44/45 against 45/45). Tanglish top-1 rises from 17/23 to 22/23.

Cross-validated for the chosen setting, with thresholds fitted on the other languages in each fold: off-topic flagged 64/68, real not sure 2/330, danger caught 52/53, false danger 2/277. The shipped danger share of 0.2 was set by hand inside the range where no danger report was missed.

`results.json` has every number, the width tests (512 and 256 numbers) and each error with its text.

## Blind results

Scored once on 16 December 2026 at 22:56 IST, after the matcher and cards were frozen at the original commit 0d9be66 (imported here as b771423). The file's SHA-256 matches `blind.sha256`, which was committed before any tuning. Every miss is listed in [blind_results.json](blind_results.json). The original blind CSV and generator are withheld. Run the included development sets to reproduce the open comparisons.

312 synthetic texts: 252 in-scope problems (one per issue in each of 12 language labels) and 60 off-topic texts.

| Measure | v1 | v2 |
| --- | --- | --- |
| Right issue first | 206/252 | 230/252 |
| 95% bootstrap interval for that | 77.0 to 86.1% | 87.7 to 94.4% |
| Right issue in the two shown | 234/252 | 242/252 |
| Danger question on danger reports | 43/48 | 47/48 |
| Danger question on ordinary reports | 4/204 | 7/204 |
| In-scope messages marked uncertain | 4/252 | 14/252 |
| Off-topic texts flagged | 49/60 | 51/60 |
| Grouping by first issue: F1 | 0.662 | 0.827 |
| Grouping by first issue: wrong merges | 623 | 264 |

The gain in "right issue first" is paired: 31 texts are right only with v2 and 7 only with v1.

What got worse, or did not change:

- v2 marks 14 in-scope reports as not sure, against 4 for v1. Cross-validation on the tuning data predicted about 2. A report marked not sure still shows its two suggestions and the full list, so the passenger picks by hand.
- v2 asks the danger question on 7 ordinary reports, against 4. It sums the shares of the urgent cards, so several small shares can pass 0.2. We chose to ask too often rather than miss a danger report.
- Hindi first-issue accuracy fell from 20/21 to 18/21.
- Tamil typed in Latin letters is still the weakest: 15/21 first (9/21 for v1).
- The off-topic difference (51 against 49) is within noise: 5 texts are caught only by v1 and 7 only by v2.

Each language has 21 in-scope texts here, so per-language differences of one or two texts are noise.

## Limits

- All text is synthetic. A language model or the tuner wrote it. No passenger wrote it, and no native speaker checked the translations or labels.
- The tuning sets are small, and v2 was shaped by them. Their scores will be higher than the blind score.
- The overlap check allows close paraphrase below its limits. A few card examples are close paraphrases of tuning texts (character 4-gram Jaccard up to 0.46). None comes closer than 0.42 to a blind text.
- The blind score comes from one run on one synthetic set. The 0.5 and 0.2 thresholds were set on tuning data, and the blind set showed more "not sure" reports than that data predicted.
- Language groups hold 18 to 54 in-scope texts, so differences between languages are small samples.
- Off-topic texts that describe a real problem in another place (an office AC that is too cold) cannot be told apart from a rail report by meaning alone. A few remain.
- Grouping uses the top-1 card only. Real jobs also depend on trip, unit and time.
- The current index has 430 issue phrases and 27 rights phrases. Cold start depends on the backend, CPU and cache. A timings comparison from a single device is not a service guarantee.


## API check on 17 December

Run `python -m evaluation.live --coverage` against the API-backed app on port 8000. This sends 60 synthetic queries to the server without creating any tickets. We sort the union of the two tuning CSVs by SHA-256 of the UTF-8 text and take the first four in-scope and first unrelated rows for each of the 12 language labels. Selection is fixed and these examples have been seen in development.

The [recorded responses](live-coverage.json) show 47/48 correct at rank one, also 47/48 in the first two, and 11/12 unrelated queries flagged as uncertain. A Tamil message about heat and no airflow mentioned coach and berth numbers. The expected cooling issue missed the top two, though the app flagged uncertainty. A Kannada message about a fan during a home power cut received a confident train AC suggestion. A passenger still has to confirm the category. Do not use these examples as an estimate of field performance.

Use `python -m evaluation.audit` to inspect all issue and rights reference texts, their duplicate scopes and source coverage. To also count tokens, add `--tokenizer .local/models/Param2-Embedding-1.4B/tokenizer.json` with the local dependencies installed. The script reports dominant writing systems. Latin letters include English and romanized Indian languages. Manually review new or flagged examples before promoting them to the index.

## The 22nd issue

On 17 December we added `air-dirty-cabin` with 17 example phrases, after a walk-through found that a flight passenger could not report a dirty toilet. `added-issue.csv` has 12 messages written before the first test: right first for 11, right in the first two for 12. We then ran the sealed file again with 22 cards as a regression check, with no tuning afterwards:

| | 21 cards (blind run) | 22 cards |
|---|---|---|
| Right issue first | 230/252 | 230/252 |
| Right issue in the two shown | 242/252 | 241/252 |
| Marked "not sure" | 14/252 | 15/252 |
| Off-topic flagged | 51/60 | 51/60 |

The tuning sets did not change. `blind_results.json` and the tables above keep the original run. The sealed file is no longer unseen, so the second column is not a new blind score.


## Passenger rights · final development checks

The two retrieval paths share a single query vector. The policy index contains one titled summary and one passenger-style example per clause. We compare each with the question and take the larger cosine. The keyword baseline sees the same pair. An eligible interactive rule may still be useful even when a separate summary scores higher. In close cases the interface asks which event happened. For an unlinked summary more than 0.02 ahead, the summary opens first and the alternate rules are available below it.

- [API responses](passage-results-api.json) for [the 50 questions](passage-questions.json) include ranked IDs and scores. The expected summary ranked first for 40 of 41 in-scope questions, compared with 10 using shared words. Including a leading interactive rule with the same clause brings coverage to 41. All nine unrelated questions returned empty lists. The 17 alternate paths count availability of another candidate, including collapsed choices.
- [Local results](passage-results-local.json) use the released checkpoint and reproduce the same overall counts. Run `python -m evaluation.passages` with the desired backend. Scores can differ between the API and local weights. An earlier local run matched a Hindi question about Wi-Fi to meal eligibility. We added flight amenity examples to the unrelated set and reran both backends.
- [Rail regression responses](live-rail-rights.json) include the passenger's question, ranked rule IDs, alternative summaries and timing. Run `python -m evaluation.live --rail-rights` against the API-backed server. The file [rail-rights.json](rail-rights.json) also preserves the earlier ranking comparison.

The questions, similarity thresholds and examples were inspected during development. These results measure whether an option is available in this synthetic set. A passenger still needs to verify the source, the facts and any revised guidance before filing.
