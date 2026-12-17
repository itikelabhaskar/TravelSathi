# Public issue matching challenge

This is a synthetic, open regression set for TravelSathi at `51569b2`. It is separate from the historical sealed comparison. Its author knew the categories. The cases were prepared with AI assistance and have no independent language review. They are not passenger records.

## Protocol fixed before inference

- [182 prompts](challenge.csv) in English, Hindi, Marathi, Tamil, Telugu, romanized Hindi and romanized Tamil. Each group contains one new message for every one of the 11 rail and 11 air issues plus four out-of-scope messages. The 28 negatives mix unrelated questions with similar complaints in the wrong setting.
- Each group has equal weight. Score every row and preserve the mistakes. No tuning, dropping hard rows or relabelling after inference. The 22 issue descriptions guided the labels. The vocabulary, checkpoint, thresholds and matching algorithm stay fixed.
- Check normalization, identifier masking and overlap with index examples, exclusions, development messages, saved replay inputs and the additional flight cases. Reject a character similarity of at least 0.75 or a word-set Jaccard score of at least 0.60. Four close messages were replaced before freezing. Similarity screening cannot prove independence or rule out paraphrases.
- The primary measure is correct first suggestion out of 154 in-scope reports. Also measure top two, uncertainty on all 28 negatives, urgent prompts on 28 urgent reports and false prompts on ordinary reports. Break results down by language and mode. Compare the same in-scope examples against shared-word overlap and character TF-IDF. Report a controlled comparison with vector centering removed and all examples unchanged.
- Compare predicted issue labels for pairs in the same travel mode across different language labels, excluding urgent and off-topic messages. Report precision, recall and F1 for matching the same issue. This tests suggestion agreement, not automatic merging. In the product passengers confirm the issue, and deterministic trip, location and time gates decide whether to join.
- Preserve the checkpoint revision, row IDs, input fingerprints, ranked outputs and failure cases. A score is a relative share, not a probability of safety or a measure of real passenger outcomes.

## Frozen inputs

SHA-256 for UTF-8 with LF line endings, or raw bytes for the matrix.

| Input | SHA-256 |
| --- | --- |
| `evaluation/challenge.csv` | `fd8fac57215e72338f857b53e4b2351e1af8a2ea27a8e1694660618add54eab9` |
| `src/app/content/cards.json` | `349bf4fd629bc2540f7021dc7f1ff0073fcd6dea588d6de187897eda1f3f1378` |
| `src/tools/pages/index.f32` | `ce1e7b23b3f4d4266774c87c2ffad075d89e4dd832f8926bdfbf31532259f526` |

Tamil display labels in `cards.json` changed on 17 December, after the run, which recorded `bd9cd67623077adbb608911af20399700603f0ad2b12d8527c3ae2ef521fb763`. The examples Param 2 embeds are unchanged: with every `label` removed (compact JSON, sorted keys), both versions hash to `e62b2581cf8f365821791983ceb4d01f4ae5d3bacb4ca1f5670633474d2ed1b4`.


## Results

Prompts were committed at `a79d9dd` before inference. All groups have 22 in-scope queries and four unrelated queries. There are four urgent cases per group. Each CSV row has a stable case ID.

| Language and script | First / 22 | Top two / 22 | TF-IDF first / 22 | Raw cosine first / 22 | Unrelated flagged / 4 | Urgent prompted / 4 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| English | 21 | 22 | 18 | 21 | 4 | 4 |
| Hindi | 20 | 22 | 14 | 20 | 4 | 4 |
| Marathi | 20 | 21 | 10 | 21 | 4 | 4 |
| Tamil | 22 | 22 | 3 | 21 | 4 | 4 |
| Telugu | 19 | 21 | 17 | 20 | 4 | 3 |
| Romanized Hindi | 21 | 21 | 19 | 21 | 4 | 4 |
| Romanized Tamil | 17 | 18 | 19 | 16 | 4 | 4 |

On rail reports the first choice was correct for 69/77 and the top two contained the answer for 74/77. On flights those counts were 71/77 and 73/77. Seven in-scope messages were marked uncertain. The 28 unrelated prompts all triggered uncertainty. An uncertain response can still display options.

The shared-word baseline ranked 74/154 correctly and character TF-IDF ranked 100/154 correctly. Shared words requires a positive Jaccard overlap. TF-IDF uses character sequences of length two through four and a maximum over examples. Ties use the original card order. Both use the same mode and examples as the product. TF-IDF beat Param 2 by two first choices on romanized Tamil. This set has only 22 examples for each label, so avoid generalizing that difference.

**Centering control.** Dropping only the mean subtraction and subsequent renormalization changed the first choice on 13 queries. Five changes helped, five hurt and three were wrong either way. Each configuration ranked 140 first. This comparison keeps the examples fixed, unlike the earlier v1-to-v2 comparison in which both the catalogue and method changed.

**Cross-language pairs.** Of 3,402 pairs of ordinary, same-mode reports with different language labels, 378 shared an expected issue. Param 2 had 307 true matches, 65 false matches and 71 misses, for 82.5% precision, 81.2% recall and F1 of 0.819. TF-IDF had 176 true matches, 217 false matches and 202 misses, for F1 of 0.457. The groups include native and romanized forms of the same language. The test compares labels only. Actual grouping also requires a confirmed issue, the same trip and location, and the 90-minute window.

**Two failure cases.** Use `python -m evaluation.challenge --case C002` to inspect a Hindi cooling complaint that ranked excessive cold first. Case C060 missed the urgent question on a Telugu report of a fight. Both cases have the correct category second. [Browser tests](../tests/test_challenge.py) check that the chosen second category reaches the right desk, and that no report is filed before the passenger acts.

## Additional checks on the same cases

These are exploratory comparisons after the original run. No card, threshold or deployed vector changed. Run `python -m evaluation.profile` to regenerate [the profile](open/profile.json) from saved vectors and API timings.

**Can we retrieve across scripts?** Restrict the index to 197 issue examples in which every letter is Latin, including romanized Hindi and Tamil. Refit the mean on those examples only. All 22 categories remain available. Test only the 88 in-scope Hindi, Marathi, Tamil and Telugu messages that have no Latin letters. Rank within the correct mode at 2,048 dimensions.

| Group | Correct first | In first two |
| --- | ---: | ---: |
| Hindi | 19/22 | 21/22 |
| Marathi | 20/22 | 21/22 |
| Tamil | 20/22 | 22/22 |
| Telugu | 19/22 | 21/22 |
| Combined | **78/88** | **85/88** |

The full index scored 81/88 first on these same prompts. Tamil-script examples cover only two issue categories in that index. This limits direct character matching in Tamil. The restricted run tests script transfer. It cannot establish performance on unseen languages or naturally occurring passenger messages.

**Vector width.** Following [BharatGen's prefix method](https://bharatgen.com/blogs/introducing-param-2-embedding-model/), keep the first coordinates of the original unit vectors and normalize each prefix. Recompute the reference mean, subtract it from examples and queries, then normalize again. Use the same 154 in-scope cases throughout. Storage is per float32 vector excluding metadata. The rerun measures ranking only, with no fresh inference.

| Dimensions | Per vector | First | In first two | First choices changed from 2,048 |
| ---: | ---: | ---: | ---: | ---: |
| 2,048 | 8 KiB | 140 | 147 | 0 |
| 1,024 | 4 KiB | 142 | 147 | 4 |
| 512 | 2 KiB | 140 | 147 | 9 |
| 256 | 1 KiB | 141 | 147 | 4 |

**Observed latency.** For the 182 serial calls in the [saved API run](open/event-api.json), client time was 734 ms at p50 and 1,672 ms at p95. We use nearest rank on whole milliseconds from request start through JSON decoding. This includes the local server, network, provider and ranking. Hardware behind the API is unknown. These numbers cannot be compared directly with BharatGen's GPU-only setup or used as a forecast for the Space.

## Reproduce the run

1. Follow the [root setup](../README.md#run-locally) for Python 3.12 and the import path. For a quick offline check install `requirements-test.txt` and run `python -m evaluation.challenge --compare-api`. Use `--language ta-Latn`, `--mode air`, `--errors` or `--json` to inspect a subset or see every recorded miss.
2. The verifier checks file fingerprints and row order, reconstructs the raw cosine control using the per-example lengths and the mean, and independently recalculates the scores against the [shipped matrix](../src/tools/pages/index.f32). No inference occurs. The full test suite also compares browser results with the stored model run on every prompt. Scores allow for float rounding. IDs and decisions must agree exactly.
3. For fresh inference, install `requirements-dev.txt`, download the pinned model as described in the README, and run `python -m evaluation.capture .local/recheck`. Choose an unused folder. Then run `python -m evaluation.challenge --from-dir .local/recheck --compare-api`. The reference run used CPU float32 and the checkpoint pinned in [observed.json](open/observed.json). A different device can cause numerical differences.
4. To compare with your own authorized event API, start an API-backed server at `127.0.0.1:8000` and run `python -m evaluation.live --challenge`. This sends 182 requests and prints JSON. Existing results remain unchanged. The saved [API run](open/event-api.json) used the same matcher and returned the same ordered pair on every case. On C123, a damaged bag in Telugu, only the API marked the prediction uncertain. Both backends got the first category wrong. The service does not advertise an exact checkpoint revision.
