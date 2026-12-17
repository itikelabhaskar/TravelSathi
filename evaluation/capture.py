"""Re-run the public challenge with the pinned local model. Never reads API credentials.

Usage: python -m evaluation.capture .local/recheck
Output is written only to a new directory. Judge-facing results stay unchanged.
"""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

from app.config import load_settings
from app.content import load_content
from app.embedder import DIM, REVISION, LocalEmbedder
from app.matching import CARD_INSTRUCTION, Matcher
from app.privacy import mask
from evaluation import ROOT, SOURCE
from evaluation.run import load_rows

QUESTIONS = ROOT / "evaluation/challenge.csv"
CARDS = SOURCE / "app/content/cards.json"
INDEX = SOURCE / "tools/pages/index.f32"
FROZEN = {
    "questions": "fd8fac57215e72338f857b53e4b2351e1af8a2ea27a8e1694660618add54eab9",
    "cards": "349bf4fd629bc2540f7021dc7f1ff0073fcd6dea588d6de187897eda1f3f1378",
    "index": "ce1e7b23b3f4d4266774c87c2ffad075d89e4dd832f8926bdfbf31532259f526",
}
# cards.json when the saved run was captured. Only Tamil display labels changed after it;
# the examples Param 2 embeds are the same (see evaluation/challenge.md).
CAPTURED = {**FROZEN, "cards": "bd9cd67623077adbb608911af20399700603f0ad2b12d8527c3ae2ef521fb763"}


def verify_inputs():
    for name, path in (("questions", QUESTIONS), ("cards", CARDS), ("index", INDEX)):
        data = path.read_bytes()
        if name != "index":
            data = data.replace(b"\r\n", b"\n")
        if hashlib.sha256(data).hexdigest() != FROZEN[name]:
            raise ValueError(f"Frozen {name} changed. Create a new evaluation version.")


def capture(out: Path):
    verify_inputs()
    out.mkdir(parents=True, exist_ok=False)
    content = load_content()
    rows = load_rows(QUESTIONS)
    model = LocalEmbedder(load_settings().model_path)
    matcher = Matcher(model, content)
    vectors = []
    results = []
    for row in rows:
        found = matcher.suggest(mask(row["text"]), row["mode"])
        vectors.append(found.vector)
        raw = {k: float((v @ found.vector).max()) for k, v in matcher._card_vecs.items()
               if content.cards[k]["mode"] == row["mode"]}
        results.append({"id": row["id"], "top": [s.id for s in found.top[:2]],
                        "scores": [round(s.score, 6) for s in found.top[:2]],
                        "sure": found.sure, "ask_urgent": found.ask_urgent, "raw_cosine": max(raw, key=raw.get)})
    # The web index stores normalized centered examples. A length per example
    # recovers its original direction for the raw cosine control without a second matrix.
    lengths = np.linalg.norm(np.vstack(list(matcher._card_vecs.values())) - matcher._mean, axis=1)
    np.savez(out / "queries.npz", queries=np.asarray(vectors, dtype="<f4"), lengths=lengths.astype("<f4"))
    payload = {
        "checkpoint": REVISION, "instruction": CARD_INSTRUCTION, "dimensions": DIM,
        "sha256": {**FROZEN, "vectors": hashlib.sha256((out / "queries.npz").read_bytes()).hexdigest()},
        "calls": model.calls, "texts": model.texts, "predictions": results,
    }
    (out / "observed.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                                       encoding="utf-8", newline="\n")
    print(f"{len(rows)} queries, {model.calls} local batches, {model.texts} texts")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    capture(parser.parse_args().out)
