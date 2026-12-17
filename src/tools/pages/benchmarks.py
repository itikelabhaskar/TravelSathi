"""Build the human-readable report solely from aggregate counts."""
import json
from pathlib import Path
from string import Template

from evaluation.rail_metrics import RESULTS, summary

DESKS = {
    "rail-control": "Train delays", "rail-cleaning": "Cleaning", "rail-police": "Security",
    "rail-linen": "Bedding", "rail-catering": "Catering", "rail-water": "Water",
    "rail-medical": "Medical", "rail-electrical": "Electrical", "rail-ticketing": "Tickets &amp; seats",
}
LANGUAGES = {"en": "English", "hi": "Hindi", "mr": "Marathi", "ta": "Tamil", "te": "Telugu",
             "hi-Latn": "Hindi · Latin script", "ta-Latn": "Tamil · Latin script"}


def stat(title, hits, n):
    return (f'<div><span>{title}</span><strong>{hits / n:.1%}</strong>'
            f'<small>{hits:,} of {n:,}</small></div>')


def row(name, n, first, baseline, explanation, labels=("Param 2", "Character TF-IDF")):
    def bar(value, label):
        return (f'<span class="cell"><span class="sr">{label} </span><span class="track" aria-hidden="true">'
                f'<i style="width:{value / n:.2%}"></i></span>'
                f'<b>{value}/{n}</b> {value / n:.1%}</span>')

    return (f'<details><summary><span class="name">{name}</span>'
            f'{bar(first, labels[0])}{bar(baseline, labels[1])}</summary><p>{explanation}</p></details>')


def build_report(out):
    def read(filename):
        return json.loads(filename.read_text(encoding="utf-8"))

    rail = read(RESULTS)
    totals = summary(rail)
    by_desk = []
    for key, d in sorted(rail["desks"].items(), key=lambda item: -item[1]["n"]):
        missed = sorted(((v, DESKS[k]) for k, v in rail["confusion"][key].items() if k != key), reverse=True)
        errors = ", ".join(f"{name} ({count})" for count, name in missed) or "none"
        by_desk.append(row(DESKS[key], d["n"], d["first"], d["tfidf"],
                           f'The first two suggestions covered the expected desk {d["first_two"]} times. '
                           f'The app flagged {d["uncertain"]} as uncertain. Other first choices &mdash; {errors}.'))
    pair = rail["paired"]
    scores = read(RESULTS.parent / "open/scores.json")
    all_cases = scores["overall"]
    languages = []
    for key, name in LANGUAGES.items():
        d = scores["language"][key]
        languages.append(row(name, d["in_scope"], d["top1"], d["letters"],
                             f'The first two covered {d["top2"]} of {d["in_scope"]} issues. '
                             f'The urgent prompt appeared for {d["prompted"]} of {d["urgent"]} urgent cases '
                             f'and {d["false_prompts"]} of {d["ordinary"]} routine cases.'))
    profile = read(RESULTS.parent / "open/profile.json")
    cross = profile["cross_script"]
    widths = []
    for size, d in profile["widths"].items():
        widths.append(row(f"{int(size):,} dimensions", profile["in_scope"], d["first"], d["first_two"],
                          f'First choices differing from the full vector &mdash; {d["changed_first"]}. '
                          f'One float32 vector takes {int(size) * 4 // 1024} KiB at this width.',
                          labels=("Correct first", "Correct in first two")))
    # Only these aggregate artifacts go to Pages. The external corpus never enters the build.
    results = {"rail_posts": rail, "rail_summary": totals, "synthetic": scores, "profile": profile}
    (out / "benchmarks.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    html = Template(Path(__file__).with_suffix(".html").read_text(encoding="utf-8")).substitute(
        rail_stats="".join(stat(title, totals[k], totals["n"]) for title, k in (
            ("Param 2", "first"), ("Character TF-IDF", "tfidf"), ("Always predict delays", "majority"))),
        rail_rows="".join(by_desk), rail_n=f'{totals["n"]:,}', rail_two=f'{totals["first_two"]:,}',
        rail_macro=f'{totals["macro_first"]:.1%}', lexical_macro=f'{totals["macro_tfidf"]:.1%}',
        uncertain=totals["uncertain"], indic=rail["diagnostics"]["retained_with_5_indic_letters"],
        **{"pair_" + k: v for k, v in pair.items()},
        synthetic_stats="".join(stat(title, all_cases[k], all_cases["in_scope"]) for title, k in (
            ("Param 2", "top1"), ("Character TF-IDF", "letters"), ("Shared words", "words"))),
        cross_n=cross["total"]["n"], cross_first=cross["total"]["first"],
        cross_two=cross["total"]["first_two"], examples=cross["examples"],
        language_rows="".join(languages), width_rows="".join(widths), **profile["api"],
    )
    (out / "benchmarks.html").write_text(html, encoding="utf-8")
