"""Build the static GitHub Pages copy of TravelSathi. Plain Python, no model, no extra packages.

    python tools/pages/build.py [OUT]      (default: _site)

Copies app/static (as it is at build time), writes the passenger, staff and demo pages at the site root, makes
paths relative so the site works under /<repo>/, and adds the in-browser backend with the precomputed Param 2 results.
"""

import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT.parent))
sys.path.insert(0, str(ROOT))

from app.content import passage, public_passage  # noqa: E402  (standard library only)
from tools.pages.benchmarks import build_report  # noqa: E402

STATIC = ROOT / "app" / "static"
CONTENT = ROOT / "app" / "content"
HERE = Path(__file__).parent
PAGES = {
    "welcome.html": "index.html",
    "about.html": "about.html",
    "index.html": "passenger.html",
    "desk.html": "desk.html",
    "crew.html": "crew.html",
    "demo.html": "demo.html",
}
SCRIPTS = ("pages-rules.js", "pages-store.js", "live.js", "backend.js")
SKIP_STATIC = {"sw.js", "manifest.webmanifest", "staff.html", *PAGES}


def public_content() -> dict:
    """Same shape as GET /api/content, plus what the browser backend needs (steps, rules of each card)."""
    read = lambda name: json.loads((CONTENT / name).read_text(encoding="utf-8"))  # noqa: E731
    cards, rules, ui = read("cards.json"), read("rules.json"), read("ui.json")
    extracts = read("passages.json")
    keys = ("id", "mode", "title", "source", "clause", "checkable", "facts")
    return {
        "languages": ui["languages"], "strings": ui["strings"],
        "trips": {t["id"]: t for t in read("trips.json")},
        "cards": [{k: c[k] for k in ("id", "mode", "label", "urgent", "desk", "due_min") if k in c} for c in cards["cards"]],
        "desks": read("desks.json"), "facts": rules["facts"],
        "rules": [{k: r[k] for k in keys} for r in rules["rules"]],
        "passages": [public_passage(passage(p, extracts["documents"])) for p in extracts["passages"]],
        "_pages": {"staff": read("staff.json"), "steps": rules["steps"], "card_rules": {c["id"]: c.get("rules", []) for c in cards["cards"]}},
    }


def fix_url(value: str) -> str | None:
    """A site-absolute URL as a relative one. None means: drop the element (it needs the server)."""
    if value == "https://itikelabhaskar.github.io/TravelSathi/benchmarks.html":
        return "benchmarks.html"
    if not value.startswith("/") or value.startswith("//"):
        return value
    if value.startswith("/api/"):
        return None
    if value.startswith("/static/"):
        return value[1:]
    path, sep, qs = value.partition("?")
    routes = (
        ("/rail/analytics", "desk.html", "screen=analytics"),
        ("/rail/queue", "desk.html", "screen=queue"),
        ("/rail/crew", "crew.html", ""),
        ("/rail", "desk.html", ""),
        ("/welcome", "index.html", ""),
        ("/about", "about.html", ""),
        ("/staff", "desk.html", "screen=queue"),
        ("/demo", "demo.html", ""),
        ("/manifest.webmanifest", "manifest.webmanifest", ""),
    )
    for old, new, extra in routes:
        if path == old or path.startswith(old + "/"):
            tail = path[len(old):]
            parts = [p for p in (extra, qs) if p]
            return new + tail + ("?" + "&amp;".join(parts) if parts else "")
    return "passenger.html" + (f"?{qs}" if qs else "") + value[len(path) + (1 + len(qs) if sep else 0):]   # "/" and "/?lang=ta"


def fix_html(html: str) -> str:
    html = re.sub(r"<link\b[^>]*\bhref=\"/api/[^>]*>\s*", "", html)
    html = re.sub(r'\b(href|src)="([^"]*)"', lambda m: f'{m[1]}="{fix_url(m[2])}"', html)
    # Hugging Face embeds Pages in a separately cached frame. Refresh the
    # transport whenever its code or ranking assets change, including on mobile.
    version = hashlib.sha256()
    for asset in (*SCRIPTS, "index.f32", "index.json", "rank.js", "data.json"):
        version.update((HERE / asset).read_bytes())
    tag = version.hexdigest()[:12]
    scripts = "".join(f'<script src="{s}?v={tag}"></script>\n' for s in SCRIPTS)
    html = re.sub(r"<meta charset=[^>]*>", lambda m: m[0] + "\n" + scripts, html, count=1)
    return html.replace("<html ", "<html data-replay ", 1)


def fix_css(css: str) -> str:
    return re.sub(r"url\((['\"]?)/static/", r"url(\1", css)


def fix_js(js: str) -> str:
    return re.sub(r"([\"'])/static/([^\"']+)\1", r'new URL("\2", import.meta.url).href', js)


def leftovers(out: Path) -> list[str]:
    """Absolute paths that would break under a subpath."""
    bad = []
    for path in out.rglob("*"):
        if path.suffix in {".html", ".css", ".js", ".webmanifest"} and path.name not in SCRIPTS:
            text = path.read_text(encoding="utf-8")
            if path.suffix == ".js":
                text = re.sub(r"//.*", "", text)
            for m in re.finditer(r"""(?:["'(=])/(?:static|staff|demo|rail|welcome|about)\b[^"')\s]*""", text):
                bad.append(f"{path.relative_to(out)}: {m[0]}")
    return bad


def build(out: Path) -> Path:
    data = HERE / "data.json"
    if not data.exists():
        sys.exit("tools/pages/data.json is missing: run tools/pages/precompute.py locally first")
    # Refuse to replace an unrelated folder, even if it was passed accidentally.
    if out.is_symlink() or getattr(out, "is_junction", lambda: False)():
        raise ValueError("The build directory cannot be a link")
    if out.resolve() in (ROOT, ROOT.parent, Path.cwd().resolve(), Path.home().resolve()) or out.resolve() in ROOT.parents:
        raise ValueError("Refusing to overwrite a source or parent directory")
    if out.exists() and any(out.iterdir()):
        if not all((out / file).is_file() for file in ("pages-store.js", ".nojekyll", "pages-content.json")):
            raise ValueError("Use an empty directory or an existing TravelSathi build")
        shutil.rmtree(out)
    shutil.copytree(STATIC, out / "static", ignore=lambda d, names: [n for n in names if n in SKIP_STATIC and Path(d) == STATIC])
    for path in (out / "static").iterdir():
        if path.suffix == ".css":
            path.write_text(fix_css(path.read_text(encoding="utf-8")), encoding="utf-8")
        elif path.suffix == ".js":
            path.write_text(fix_js(path.read_text(encoding="utf-8")), encoding="utf-8")
    for src, dst in PAGES.items():
        (out / dst).write_text(fix_html((STATIC / src).read_text(encoding="utf-8")), encoding="utf-8")
    (out / "welcome.html").write_text(
        '<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="0; url=index.html">'
        '<title>Redirecting</title><p><a href="index.html">TravelSathi</a></p>',
        encoding="utf-8",
    )
    (out / "staff.html").write_text(
        '<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="0; url=desk.html?screen=queue">'
        '<title>Redirecting</title><p><a href="desk.html?screen=queue">Railway job queue</a></p>',
        encoding="utf-8",
    )
    manifest = (STATIC / "manifest.webmanifest").read_text(encoding="utf-8")
    manifest = manifest.replace('"/static/', '"static/').replace('"start_url":"/"', '"start_url":"passenger.html"')
    (out / "manifest.webmanifest").write_text(manifest, encoding="utf-8")
    for name in (*SCRIPTS, "rank.js", "index.json", "index.f32"):
        shutil.copy(HERE / name, out / name)
    shutil.copy(data, out / "data.json")
    build_report(out)
    (out / "pages-content.json").write_text(json.dumps(public_content(), ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (out / ".nojekyll").write_text("", encoding="utf-8")
    for line in leftovers(out):
        print("warning: absolute path left:", line, file=sys.stderr)
    return out


if __name__ == "__main__":
    print(build(Path(sys.argv[1] if len(sys.argv) > 1 else "_site")))
