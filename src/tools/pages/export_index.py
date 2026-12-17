"""Freeze the local Param 2 reference vectors used by browser inference. No user input."""

import json
from pathlib import Path

import numpy as np

from app.config import load_settings
from app.content import load_content
from app.embedder import DIM, REVISION, LocalEmbedder
from app.matching import (
    ASK_URGENT_SHARE, CARD_INSTRUCTION, MAX_PASSAGES, MAX_RULES, PASSAGE_MARGIN,
    QUERY_INSTRUCTION, SURE_SHARE, TEMPERATURE, Matcher,
)

HERE = Path(__file__).parent


def export(out=HERE):
    content = load_content()
    model = LocalEmbedder(load_settings().model_path)
    matcher = Matcher(model, content)
    rows, metadata = [], []

    def append(group, uid, mode, vector):
        metadata.append([group, uid, mode])
        rows.append(vector)

    append("mean", "", "", matcher._mean)
    for uid, matrix in matcher._centred.items():
        for v in matrix:
            append("issue", uid, content.cards[uid]["mode"], v)
    for v in matcher._card_decoys:
        append("unrelated", "", "", v)
    for uid, v in zip(matcher._rule_ids, matcher._rule_vecs, strict=True):
        append("rule", uid, content.rules[uid]["mode"], v)
    for uid, v in matcher._variants:
        append("example", uid, content.rules[uid]["mode"], v)
    for v in matcher._rule_decoys:
        append("excluded", "", "", v)
    for uid, v in zip(matcher._passage_ids, matcher._passage_vecs, strict=True):
        append("summary", uid, content.passages[uid]["mode"], v)
    index = dict(revision=REVISION, dimension=DIM, rows=metadata, temperature=TEMPERATURE,
                 sure=SURE_SHARE, urgent=ASK_URGENT_SHARE, ruleFloor=content.cutoff,
                 summaryFloor=content.passage_cutoff, margin=PASSAGE_MARGIN, maxRules=MAX_RULES,
                 maxSummaries=MAX_PASSAGES, linked=[k for k, v in content.passages.items() if v.get("rule")],
                 reportInstruction=CARD_INSTRUCTION, queryInstruction=QUERY_INSTRUCTION)
    np.asarray(rows, dtype="<f4").tofile(out / "index.f32")
    (out / "index.json").write_text(json.dumps(index, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")
    print(f"Wrote {model.texts} references and the centering vector from {model.calls} local batches.")


if __name__ == "__main__":
    export()
