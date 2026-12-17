# External check on Indian Railways posts

Protocol fixed before inference on 17 December 2026. The matcher, reference examples and thresholds are those of TravelSathi `6248c45`. No new examples enter the product. The [evaluation script](rail_posts.py) reads a pinned CSV in memory and writes only aggregate counts.

## Question

Given a post that the source classifies as a railway complaint in one of eight mappable categories, does TravelSathi's first suggestion point to the corresponding desk? This measures category agreement. A tweet may describe a station, policy or several issues at once. Its source label is a proxy for a desk, not a verified dispatch or resolution.

## Data and limits

[Faiz Mubeen's Indian Railways complaint dataset](https://huggingface.co/datasets/faizmubeen/indian_railways_complaint_tweets/tree/f2a3e5f9491324a9acaf4210558ad413583860c5) is described by its publisher as Twitter posts mentioning Indian Railways. The card marks the dataset as MIT and English. We cannot independently establish passenger status, individual permissions, original collection dates, annotator agreement or whether each label is human-assigned. We use it only for offline, aggregate evaluation. The repository and hosted app include no source posts, account names, post identifiers or derived vectors from this corpus. The source's licence tag does not establish rights to redistribute individual posts.

- Snapshot SHA-256: `cf8fb6b9743e7cfdb51d26358149799cc1719770e89979992de2dfe5c9ad891c`
- Keep only rows with source label `complaint`. Match the exact source type to one desk. All other labels are excluded before scoring. Never infer ground truth from keywords.
- Punctuality → control, cleanliness → cleaning, security → police, bed roll → linen, electrical equipment → electrical, catering and vending service → catering, water availability → water, medical assistance → medical. All eleven rail issue cards remain candidates, including seat issues. Several electrical cards map to one desk.
- Mask identifiers, remove links, mentions and digit-bearing tokens, repair encoding, normalize Unicode and whitespace, and remove generic rail tags. Keep topical hashtag text. Reject texts with fewer than three words or twelve letters, over 500 characters, or detected residual contact or encoding problems. These heuristics cannot reliably remove names or every identifier.
- Group by normalized text, drop groups with conflicting labels, keep one representative of exact duplicates, and screen for token-set Jaccard overlap of at least 0.85 against the reference and development sets and earlier retained posts. Process groups in deterministic digest order. This cannot rule out paraphrases or pretraining overlap.
- Primary measure: first suggested desk agreement on **all 1,414 retained posts**. Compare character TF-IDF over the same issue examples and an always-most-frequent-desk reference. Report macro recall across the eight source categories, counts by desk, top-two issue coverage at desk level, uncertainty and a confusion matrix. Count uncertain predictions in the denominator.
- Secondary check: before prediction, take up to 25 cases per desk in the same hash order. Compare the same 186 posts with privacy filtering only versus additional encoding and boilerplate cleanup. Report improvements and regressions. Never embed unredacted text. No tuning or relabelling after results.

The source is overwhelmingly Latin script. This evaluation cannot establish accuracy on multilingual conversations, duplicate incidents, real-world outcomes or airlines. The [multilingual synthetic challenge](challenge.md) measures different behavior.
