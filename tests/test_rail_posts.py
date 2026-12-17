"""Exercise the external protocol using invented inputs and no provider connection."""
import json
from types import SimpleNamespace

import pytest

from app.content import load_content
from evaluation import rail_posts as rail


def row(text, category="security", label="complaint"):
    return {"Tweet": text, "Type": category, "Label": label}


def test_source_is_checked_before_decoding():
    with pytest.raises(ValueError, match="pinned"):
        rail.run(b"\xff")


def test_clean_and_minimal_paths_both_remove_contact_data():
    text = "@example PNR १२३४५६७८९० #IndianRailways #dirty coach Call 9876543210 a@example.org https://example.org"
    assert rail.clean(text) == "dirty coach Call"
    assert rail.redact(text) == "#IndianRailways #dirty coach Call"
    original = "मेरे डिब्बे में पानी नहीं है"
    assert rail.clean(original.encode("utf8").decode("latin1")) == original


def test_deduplication_is_order_independent_and_respects_label_conflicts():
    rows = [
        row("Travel is pleasant", label="praise"), row("Unknown problem", category="misc"),
        row("Someone took my suitcase."), row("Someone took my suitcase!"),
        row("The floor is wet", "cleanliness"), row("The floor is wet", "water availability"),
        row("The issue is in the reference set"),
        row("Missing bags and boxes from this end of coach"),
        row("Missing bags and boxes from this end of coach today"),
        row("Tiny"), row("text " * 110), row("Unreadable text with \ufffd"),
    ]
    refs = [set("the issue is in the reference set".split())]
    saved = rail.prepare(rows, refs)
    assert saved == rail.prepare(reversed(rows), refs)
    records, counts, checks = saved
    assert counts == {"source": 12, "retained": 2, "not_complaint": 1, "unmapped": 1,
                      "conflicting_copies": 2, "reference_overlap": 1, "near_copies": 1,
                      "exact_copies": 1, "too_short": 1, "too_long": 1, "residual_risk": 1}
    assert {desk for desk, _, _ in records} == {"rail-police"}
    assert checks["retained_with_5_indic_letters"] == 0


def test_inference_only_emits_aggregates(tmp_path, monkeypatch, fake, capsys):
    (tmp_path / "model.safetensors").touch()
    monkeypatch.setattr(rail, "load_settings", lambda: SimpleNamespace(model_path=tmp_path))
    monkeypatch.setattr(rail, "LocalEmbedder", lambda path: fake)
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    monkeypatch.setenv("TRANSFORMERS_OFFLINE", "1")
    records = [("rail-water", "sensitive example", "sensitive text")] * 27
    result = rail.score(records, load_content())
    assert "sensitive" not in json.dumps(result) + str(capsys.readouterr())
    assert result["paired"]["n"] == 25
    assert result["model_texts"] == 541 + 27 + 25
    assert sum(result["confusion"]["rail-water"].values()) == 27


def test_published_rail_aggregates_match_source_and_confusion_counts():
    from evaluation.rail_metrics import RESULTS, summary

    result = json.loads(RESULTS.read_text(encoding="utf-8"))
    assert (result["dataset"], result["revision"], result["sha256"]) == (rail.DATASET, rail.VERSION, rail.DIGEST)
    assert result["mapping"] == rail.DESKS and result["checkpoint"] == rail.REVISION
    assert result["funnel"]["source"] == 4535 and result["funnel"]["retained"] == 1414
    n = summary(result)["n"]
    paired = sum(min(rail.PAIRED_LIMIT, x) for x in result["by_desk"].values())
    assert result["paired"]["n"] == paired == 186
    assert result["model_texts"] == 541 + n + paired
    assert result["model_calls"] == 3 + (n + paired + rail.BATCH - 1) // rail.BATCH
    assert set(result) == {"dataset", "revision", "sha256", "mapping", "funnel", "diagnostics", "by_desk",
                           "checkpoint", "model_calls", "model_texts", "desks", "confusion", "paired"}
    for key in ("funnel", "diagnostics", "by_desk", "paired"):
        assert all(type(v) is int and v >= 0 for v in result[key].values())
    assert set(result["by_desk"]) == set(rail.DESKS.values())
    water = result["confusion"]["rail-water"]
    water["rail-water"] = water.get("rail-water", 0) + 1
    with pytest.raises(ValueError, match="Inconsistent"):
        summary(result)
