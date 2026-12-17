# Code structure

Back to the [README](../README.md).

| Path | What is in it |
| --- | --- |
| [src/app/main.py](../src/app/main.py) | FastAPI routes for reports, jobs, rights search, staff search and the pages |
| [src/app/embedder.py](../src/app/embedder.py) | The server’s Param 2 adapter for local weights or the BharatGen API, with a disk cache for API reference vectors |
| [src/app/matching.py](../src/app/matching.py) | Issue matching: centred, normalised vectors against 366 issue examples and 81 unrelated examples |
| [src/app/store.py](../src/app/store.py) | SQLite store; one job per trip, place and confirmed issue within 90 minutes. Similarity alone never merges reports |
| [src/app/loop.py](../src/app/loop.py) | Passenger answers after a repair: close the job or reopen it |
| [src/app/ops.py](../src/app/ops.py) | Desk view: assignments, due times, overdue and repeat problems |
| [src/app/rules.py](../src/app/rules.py) | Refund rules: 11 rule entries with fact checks and 31 source-linked clause summaries |
| [src/app/search.py](../src/app/search.py) | Staff search across reports in any language |
| [src/app/privacy.py](../src/app/privacy.py) | Masks phone numbers, emails, booking references and common IDs before text reaches storage, search or the embedding service |
| [src/app/content/](../src/app/content) | Issues, rules, clause summaries, trips, staff, desks and the five-language interface text |
| [src/app/static/](../src/app/static) | Plain-JS pages: start (`welcome.html`), about, passenger app, crew phone, operations desk, guided demo |
| [src/tools/pages/](../src/tools/pages) | Static GitHub Pages build: saved vectors, browser ranker, live providers, benchmark page |
| [src/space/](../src/space) | Hugging Face ZeroGPU Space that embeds new text with the released checkpoint |
| [src/run_with_key.py](../src/run_with_key.py) | Starts the server with a key typed at a prompt, kept out of shell history and files |
| [evaluation/](../evaluation) | Sealed blind run, public challenge, public rail posts, rights questions, audits and saved results |
| [tests/](../tests) | Unit, API and Playwright browser tests; `--model` adds the tests that run Param 2 |
| [extra/](../extra) | README pictures, charts and the demo video |
| [docs/](.) | [Full write-up](details.md), [hosting and verification](pages.md), [source ledger](source-ledger.csv) |
| [.github/workflows/pages.yml](../.github/workflows/pages.yml) | Data audit, score checks and tests, then the Pages deploy |
