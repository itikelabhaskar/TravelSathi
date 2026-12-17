# External check on Indian Railways posts

Protocol fixed before inference on 17 December 2026. The matcher, reference examples and thresholds are those of TravelSathi `6248c45`. No new examples enter the product. The [evaluation script](rail_posts.py) reads a pinned CSV in memory and writes only aggregate counts.

## Question

Given a post that the source classifies as a railway complaint in one of eight mappable categories, does TravelSathi's first suggestion point to the corresponding desk? This measures category agreement. A tweet may describe a station, policy or several issues at once. Its source label is a proxy for a desk, not a verified dispatch or resolution.

## Results

The first issue led to the expected desk on **1,149 of 1,414 posts (81.3%)**. Character TF-IDF matched 845 (59.8%) on the same examples, and always choosing the most common category matched 751 (53.1%). The first two suggestions included the expected desk on 1,293 posts (91.4%). All 341 uncertain matches remain in these denominators.

| Source category | Posts | Param 2 first | Recall | In first two | TF-IDF first | Uncertain |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Punctuality | 751 | 710 | 94.5% | 737 | 587 | 131 |
| Cleanliness | 219 | 147 | 67.1% | 176 | 65 | 68 |
| Security | 124 | 74 | 59.7% | 104 | 25 | 33 |
| Bed roll | 102 | 62 | 60.8% | 84 | 59 | 32 |
| Electrical equipment | 93 | 61 | 65.6% | 85 | 54 | 39 |
| Catering and vending service | 70 | 48 | 68.6% | 56 | 20 | 23 |
| Water availability | 44 | 36 | 81.8% | 40 | 30 | 13 |
| Medical assistance | 11 | 11 | 100.0% | 11 | 5 | 2 |

**How much does the mix matter?** Delays account for more than half the sample. Macro recall, the mean of the eight per-category recalls, is **74.8%** for Param 2 and **48.3%** for character TF-IDF. Excluding delays as a diagnostic leaves 439/663 and 258/663 respectively. Different categories can share some wording. See the [confusion matrix](rail-results.json), with source desks as rows and predicted desks as columns. Omitted cells are zero.

**Where confirmation matters.** Of 124 security posts, 20 ranked delays first and 17 ranked a seat issue first. Even two suggestions missed security on 20 posts. A source label does not tell us whether an emergency was underway. We cannot infer emergency recall from the prompt counts or from 11 medical cases. A person should be able to choose a different issue or reach help directly.

**Does cleaning change the answer?** On the same 186 inputs the privacy-only path matched 133 (71.5%) and additional encoding and boilerplate cleanup matched 137 (73.7%). Eight wrong answers became correct and four correct answers became wrong. This small net gain of four is inconclusive. Both paths used the same screened and deduplicated messages, so the comparison does not isolate the value of deduplication, privacy masking or any single transformation.

[Explore per-category errors](https://itikelabhaskar.github.io/TravelSathi/benchmarks.html#rail) · [Source filters and scoring](rail_posts.py) · [Offline verification](rail_metrics.py)

## Data and limits

[The Indian Railways complaint dataset by faizmubeen](https://huggingface.co/datasets/faizmubeen/indian_railways_complaint_tweets/tree/f2a3e5f9491324a9acaf4210558ad413583860c5) is described by its publisher as Twitter posts mentioning Indian Railways. The card marks the dataset as MIT and English. We cannot independently establish passenger status, individual permissions, original collection dates, annotator agreement or whether each label is human-assigned. We use it only for offline, aggregate evaluation. The repository and hosted app include no source posts, account names, post identifiers or derived vectors from this corpus. The source's licence tag does not establish rights to redistribute individual posts.

- Snapshot SHA-256: `cf8fb6b9743e7cfdb51d26358149799cc1719770e89979992de2dfe5c9ad891c`
- Keep only rows with source label `complaint`. Match the exact source type to one desk. All other labels are excluded before scoring. Never infer ground truth from keywords.
- Punctuality → control, cleanliness → cleaning, security → police, bed roll → linen, electrical equipment → electrical, catering and vending service → catering, water availability → water, medical assistance → medical. All eleven rail issue cards remain candidates, including seat issues. Several electrical cards map to one desk.
- For the cleaned variant, repair encoding, normalize Unicode and whitespace, mask identifiers and remove links, mentions, digit-bearing tokens and generic rail tags. Keep topical hashtag text. Reject texts with fewer than three words or twelve letters, over 500 characters, or detected residual contact or encoding problems. These heuristics cannot reliably remove names or every identifier.
- Group by normalized text, drop groups with conflicting labels, keep one representative of exact duplicates, and screen for token-set Jaccard overlap of at least 0.85 against the reference and development sets and earlier retained posts. Process groups in deterministic digest order. This cannot rule out paraphrases or pretraining overlap.
- Primary measure: first suggested desk agreement on **all 1,414 retained posts**. Compare character TF-IDF over the same issue examples and an always-most-frequent-desk reference. Report macro recall across the eight source categories, counts by desk, top-two issue coverage at desk level, uncertainty and a confusion matrix. Count uncertain predictions in the denominator.
- Secondary check: before prediction, take up to 25 cases per desk in the same hash order. Compare the same 186 posts with privacy filtering only versus additional encoding and boilerplate cleanup. Report improvements and regressions. Never embed unredacted text. No tuning or relabelling after results.

The source is overwhelmingly Latin script. This evaluation cannot establish accuracy on multilingual conversations, duplicate incidents, real-world outcomes or airlines. The [multilingual synthetic challenge](challenge.md) measures different behavior.


## What survived cleaning

| Step | Removed | Remaining |
| --- | ---: | ---: |
| Pinned source | — | 4,535 |
| Retain complaints | 1,920 | 2,615 |
| Require a source category with a direct desk mapping | 1,152 | 1,463 |
| Length and residual-risk checks | 1 + 8 | 1,454 |
| Collapse exact copies | 24 | 1,430 |
| Remove near-duplicates | 16 | 1,414 |

Of the 1,463 eligible inputs, 859 had a link or mention and 229 changed during Unicode or typography repair. These counts overlap. Every retained message had a hashtag before the additional cleanup. Public social media can differ from an in-app form, and generic tags can obscure a short issue. Only three cleaned messages had at least five letters in the Unicode range U+0900 to U+0DFF. That check says nothing about languages written with Latin letters.

## Reproduction

From the repository root, follow the [Python setup](../README.md#run-locally). With the test dependencies, verify the committed [aggregate](rail-results.json) locally or recheck the selection against the source.

```sh
python -m evaluation.rail_metrics
python -m evaluation.rail_posts --download
```

For a full rerun, install `requirements-dev.txt` and download the [pinned checkpoint](../README.md#run-locally) first. The following command fetches the CSV, verifies the digest before parsing, and runs inference on the local model. Use `--file PATH` instead of `--download` to supply the original file locally.

```sh
python -m evaluation.rail_posts --download --score
```

The reference run used Python 3.12, PyTorch 2.14.0 on an Intel Core i9-13980HX CPU in float32, Transformers 5.17.0 and ftfy 6.3.1. The matcher centered 2,048-dimensional vectors using the issue examples. All candidate comparisons used the same report instruction. The 541 initialization inputs and 1,600 query inputs made 103 local adapter calls. Small numerical differences across devices can change close rankings. The offline aggregate check validates counts and arithmetic. Independent verification of predictions requires rerunning the model, since we do not publish post-level data.
