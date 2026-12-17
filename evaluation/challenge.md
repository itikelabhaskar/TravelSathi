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
| `src/app/content/cards.json` | `bd9cd67623077adbb608911af20399700603f0ad2b12d8527c3ae2ef521fb763` |
| `src/tools/pages/index.f32` | `ce1e7b23b3f4d4266774c87c2ffad075d89e4dd832f8926bdfbf31532259f526` |
