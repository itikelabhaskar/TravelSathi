<p align="center"><img src="src/app/static/icon.svg" width="80" alt="TravelSathi logo"></p>

<h1 align="center">TravelSathi</h1>

<p align="center"><strong>Three passengers report the same fault in three languages. One technician gets one job.</strong></p>

<p align="center">
  <a href="https://itikelabhaskar.github.io/TravelSathi/demo.html"><strong>Play the demo without a key</strong></a> ·
  <a href="https://itikelabhaskar.github.io/TravelSathi/">Open the app</a> ·
  <a href="https://itikelabhaskar.github.io/TravelSathi/benchmarks.html">Explore the results</a> ·
  <a href="extra/travelsathi-demo.mp4">Watch the video (1 min 44 s)</a>
</p>

It’s 2 am on the Tamil Nadu Express. The AC is running, but everyone in coach B3 is sweating. You ask the passenger across the aisle to explain it to the attendant. He says, “I already reported it twenty minutes ago.”

**How do you find his complaint if he wrote it in Hindi and you speak Tamil?**

TravelSathi uses BharatGen’s [Param 2 Embedding](https://huggingface.co/bharatgenai/Param2-Embedding-1.4B) to match train and flight complaints across languages. You can join an existing report, follow the repair and tell the crew if the coach is still hot. The technician sees one job and the number of passengers who reported it.

On [1,414 public posts about Indian Railways](evaluation/rail-posts.md), the first suggested desk matched the publisher’s category **81.3%** of the time, compared with **59.8%** for character matching (TF-IDF).

[![The guided journey from a passenger’s report to the crew and operations desk](extra/travelsathi-demo.gif)](https://itikelabhaskar.github.io/TravelSathi/demo.html)

## Try it in two minutes

**[Open the guided demo](https://itikelabhaskar.github.io/TravelSathi/demo.html)** and press **Play the story**. One passenger reports the fault in Tamil, another taps **Me too** in Telugu, and a third describes it in Hindi. Watch what happens when the technician marks it fixed and a passenger disagrees.

To try it yourself, use separate tabs in the **same browser profile**. The guided story has its own queue.

1. [Passenger in B3](https://itikelabhaskar.github.io/TravelSathi/passenger.html?trip=12622-2026-12-17&unit=B3&lang=en) — Under **Try a sample**, select **AC is not cooling**, press **Find my issue** and confirm the matching suggestion.
2. [Crew phone](https://itikelabhaskar.github.io/TravelSathi/crew.html?staff=S-ELE-1&lang=en) — As Suresh Babu, select **Accept**, then **Mark fixed**. Return to the passenger tab and tap **Still broken**.
3. [Operations desk](https://itikelabhaskar.github.io/TravelSathi/desk.html?screen=queue&officer=S-TTE-1) — Find the reopened job. Open **Why?** to see the original message and compare matches.

**Try your own words** in the [live passenger app](https://itikelabhaskar.github.io/TravelSathi/passenger.html?live=space) or [connect your own BharatGen key](https://itikelabhaskar.github.io/TravelSathi/passenger.html?connect=1). The default demo uses saved Param 2 results. Live matching depends on service availability.

The trips and staff are fictional. Use made-up details only. The demo does not contact operators or file claims.

## How it works

**Param 2 Embedding 1.4B is the only AI model.** It converts text into 2,048 numbers. We compare these vectors to find similar reports and relevant rules. Passengers see prewritten labels and source-linked summaries. The app generates no answers or translations.

| Task | What happens |
| --- | --- |
| [Identify an issue](src/app/matching.py) | Rank 22 train and flight issues using 366 examples. Another 81 unrelated examples help flag uncertain matches. The passenger chooses the issue. |
| [Group reports](src/app/store.py) | A routine report joins an open job when the trip, location and confirmed issue match and the last report was within 90 minutes. Urgent reports stay separate. |
| [Coordinate a repair](src/app/loop.py) | Staff [search reports across languages](src/app/search.py), [assign jobs and track overdue work](src/app/ops.py). Passengers can reopen a repair. Closing a shared job requires at least two “fixed” votes and more yes votes than no votes. |
| [Check passenger rights](src/app/rules.py) | Retrieve from 11 rule entries and 31 summaries linked to official sources. Check the conditions and what evidence to collect. The operator decides each claim. |

At the baggage belt, a few words can change the job. “Nobody’s bags have reached the belt” and “Everyone got their bag except me” lead to different issues.

Passengers and crew can use English, Hindi, Marathi, Tamil or Telugu. The operations desk is in English.

<details>
<summary><strong>Screenshots</strong> · Passenger, crew, operations and rights</summary>

| Start | Passenger (Tamil) | Issue suggestions |
| --- | --- | --- |
| ![Start page: train or flight, then passenger, crew or desk](extra/welcome.jpg) | ![Tamil passenger home with topics and the report box](extra/start-passenger-phone.jpg) | ![Param 2's two closest issues for a Tamil message](extra/passenger.jpg) |
| **Rights (Tamil question)** | **Crew phone** | **Menu and settings** |
| ![A Tamil question matched to a waitlist refund clause](extra/refund.jpg) | ![Crew job: Tamil and Hindi reports, issue in English, Accept](extra/crew.jpg) | ![One menu with every view and the settings](extra/menu.jpg) |
| **Operations desk** | **Guided demo** | **Where Param 2 is used** |
| ![Desk: route map, coach counts, worst job first](extra/desk.jpg) | ![Passenger, crew and desk side by side](extra/demo.jpg) | ![Param 2 example and keyword comparison](extra/param2.jpg) |

</details>

## Testing and evaluation

[![Verification and deployment](https://github.com/itikelabhaskar/TravelSathi/actions/workflows/pages.yml/badge.svg)](https://github.com/itikelabhaskar/TravelSathi/actions/workflows/pages.yml)

We froze [182 test queries](evaluation/challenge.csv) before scoring. Match a case ID to the [event API response](evaluation/open/event-api.json) and [local prediction](evaluation/open/observed.json). The [score breakdown](evaluation/open/scores.json) covers 154 in-scope reports and 28 unrelated messages.

| Measure | Param 2 | Comparison |
| --- | ---: | ---: |
| Correct first issue on the [synthetic challenge](evaluation/challenge.md) | **140/154 (90.9%)** | Shared words 74/154 · Character TF-IDF 100/154 |
| Cross-language agreement on the same issue, measured by F1 | **0.819** | Character TF-IDF 0.457 |
| Pairs of different issues with the same first suggestion | **65/3,024 pairs** | Character TF-IDF 217/3,024 |
| First desk matched the label on [public railway posts](evaluation/rail-posts.md) | **1,149/1,414 (81.3%)** | Character TF-IDF 845/1,414 (59.8%) |
| Relevant rights summary first on [development questions](evaluation/passage-results-local.json) | **40/41** | Shared words 10/41 |

**Where confirmation matters.** In C006, “AC ke neeche baitha hu phir bhi paseene se bheeg gaya” matched **AC is not cooling**. In C060, a Telugu report of a fight ranked a seat dispute first and security second. The app asked about immediate danger in 27/28 urgent cases and missed this one. A [browser test](tests/test_challenge.py) checks that the passenger can correct it and reach the helpline.

- **Across scripts.** With only Latin-script reference examples, Param 2 ranked the right issue first for [78 of 88 messages](evaluation/challenge.md#additional-checks-on-the-same-cases) written in Indian scripts.
- **API and local results.** The right issue appeared in the first two on 147/154 in-scope reports. The API and local checkpoint returned the same ordered pair on all 182 prompts. One uncertainty flag differed, on C123. Both flagged all 28 unrelated messages as uncertain.
- **Limits.** The pair test measures suggestion agreement. Actual grouping requires passenger confirmation and the trip, location and time checks above. The public posts use the publisher’s categories as a proxy for the correct desk. Security was weakest at 74/124. We have no verified field outcomes.

The challenge covers English, Hindi, Marathi, Tamil and Telugu, plus romanised Hindi and Tamil. Romanised Tamil scored 17/22, below character matching at 19/22. An [earlier sealed test](evaluation/README.md#historical-comparison) also covered Bengali, Gujarati, Kannada, Malayalam and Punjabi. It scored 230/252 with a smaller issue catalogue. Its prompts are withheld. The public challenge includes [all query vectors](evaluation/open/queries.npz).

**Data preparation.** We [audited 541 reference inputs](evaluation/audit.py) for encoding problems, duplicates and source coverage. For the external test, we [screened 4,535 posts](evaluation/rail-posts.md#what-survived-cleaning) for usable categories, masked common identifiers and filtered duplicate messages. Only three retained posts contained five or more Indic-script letters, so we evaluated multilingual matching separately.

[Interactive benchmarks](https://itikelabhaskar.github.io/TravelSathi/benchmarks.html) · [Vector sizes and latency](evaluation/challenge.md#additional-checks-on-the-same-cases)

## Every model call

The [server adapter](src/app/embedder.py) uses the released checkpoint or BharatGen’s `/v1/embeddings` API with model ID `param2-embedding`. The [browser client](src/tools/pages/live.js) calls that API directly with a personal key or sends text to our [Hugging Face Space](https://huggingface.co/spaces/itikelabhaskar/TravelSathi). If ZeroGPU rejects a queued request, the browser can retry the same input once on the [Space’s CPU](src/space/app.py).

| Trigger | Input to Param 2 |
| --- | --- |
| Server indexing and [browser index export](src/tools/pages/export_index.py) | 447 issue inputs, 32 rights inputs and 62 clause inputs. The API adapter caches reference vectors. |
| Suggest an issue, submit a typed routine report or search the staff queue | One masked text per request, with the [issue instruction](src/app/matching.py). The browser can reuse the last match on confirmation. |
| Search rights | One masked question with the retrieval instruction. Both rules and clause summaries use the same vector. |
| Connect a personal API key | One synthetic test message sent directly to BharatGen. |
| About page and guided story | Pages replays saved results. The full server uses the same routes as the passenger app, including the first About example. |
| [Build the replay](src/tools/pages/precompute.py), run tests and [evaluate](docs/details.md#every-model-call) | The replay build embeds the reference set, 348 report samples and 69 questions. Model tests and evaluations use the same routes or checkpoint. Rechecking stored scores needs no inference. |

Joining with **Me too**, sending an urgent or text-free report, updating a job, voting and calculating fares require no new embedding. If the passenger requested suggestions first, that earlier request counts separately.

Pages stores reports in the browser. Live matching sends [masked text](src/app/privacy.py) to the selected provider. Names and unusual ID formats can remain. [Privacy and provider limits](docs/details.md#choose-a-mode)

## Run locally

Use Python 3.12 from the repository root. The saved demo needs no model, key or third-party packages.

```sh
python src/tools/pages/build.py _site
python -m http.server 8956 --bind 127.0.0.1 --directory _site
```

Open [localhost:8956](http://127.0.0.1:8956/). For shared state across devices, follow the [FastAPI setup](docs/details.md#run-locally) with your own key or the gated checkpoint.

To check the saved evidence, activate a virtual environment. Set `PYTHONPATH` with `export PYTHONPATH=src` on macOS or Linux, or `$env:PYTHONPATH = "src"` in PowerShell.

```sh
python -m pip install -r requirements-test.txt
python -m evaluation.challenge --compare-api
python -m evaluation.rail_metrics
python -m evaluation.profile
```

For the browser and API tests, install Chromium with `python -m playwright install chromium` and run `python -m pytest -m "not model" -n 2`. The [full test setup](docs/details.md#data-tests-and-credits) adds the local model tests. The suite contains 400 tests that run without weights and 115 that require the checkpoint.

[Code map](docs/structure.md) · [Hosting and verification](docs/pages.md) · [Full technical notes](docs/details.md)

## Credits

- [BharatGen](https://huggingface.co/bharatgenai/Param2-Embedding-1.4B) released Param 2 Embedding 1.4B under Apache 2.0.
- We wrote the policy summaries using IRCTC, DGCA and Ministry of Civil Aviation documents. The [source ledger](docs/source-ledger.csv) records versions, terms and attribution.
- We used [faizmubeen’s railway posts](https://huggingface.co/datasets/faizmubeen/indian_railways_complaint_tweets) for offline evaluation and [ftfy](https://github.com/rspeer/python-ftfy) for text repair. We publish aggregate counts only. We used AI assistance to prepare synthetic tests offline.
- The app uses FastAPI, Uvicorn, SQLite, HTTPX, NumPy, PyTorch, Transformers, Gradio and plain JavaScript. We test with pytest and Playwright and host on GitHub Pages and Hugging Face Spaces.
- [DM Sans](src/app/static/fonts/dm-sans-OFL.txt), [Anek](src/app/static/fonts/OFL.txt) and [Fraunces](src/app/static/fonts/fraunces-OFL.txt) use the SIL Open Font License. Tamil uses the device font. The fictional train and aircraft images were generated during design and compressed with FFmpeg.
