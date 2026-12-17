<p align="center"><img src="src/app/static/icon.svg" width="88" alt="TravelSathi logo"></p>

<h1 align="center">TravelSathi</h1>

<p align="center"><b>Three passengers report a broken AC in three languages. One technician gets one job.</b></p>

<p align="center">
  <a href="https://itikelabhaskar.github.io/TravelSathi/">Open the app</a> ·
  <a href="https://itikelabhaskar.github.io/TravelSathi/demo.html">Guided demo</a> ·
  <a href="https://huggingface.co/spaces/itikelabhaskar/TravelSathi">Try your own words (ZeroGPU)</a> ·
  <a href="https://itikelabhaskar.github.io/TravelSathi/benchmarks.html">Benchmarks</a> ·
  <a href="extra/travelsathi-demo.mp4">Video (MP4, 104 s)</a>
</p>

[![Demo: a Tamil, a Telugu and a Hindi passenger report one AC fault; the crew phone and the desk see one job](extra/travelsathi-demo.gif)](extra/travelsathi-demo.mp4)

[![Verification and deployment](https://github.com/itikelabhaskar/TravelSathi/actions/workflows/pages.yml/badge.svg)](https://github.com/itikelabhaskar/TravelSathi/actions/workflows/pages.yml)

## Why it is needed

- An interstate train carries passengers who write in different languages and scripts. When the AC fails in coach B3, staff get many separate complaints about one fault.
- Keyword rules miss that "हवा गर्म है", "ஏசி ஓடுது ஆனா குளிரல" and "vents give only warm air" describe one fault. They share no words.
- Passengers often learn too late that an AC refund needs a certificate from the ticket examiner, collected before they leave the train.
- Complaints can be closed before the people who reported them agree the fault is fixed.

## How Param 2 embeddings solve it

[Param 2 Embedding 1.4B](https://huggingface.co/bharatgenai/Param2-Embedding-1.4B) is the only AI model in the product. It turns a text into 2,048 numbers. Texts with the same meaning land close together in any language or script.

| Where | What Param 2 does | Who decides |
| --- | --- | --- |
| Passenger report box | Compares the message with 366 examples of 22 rail and air issues and offers the closest two | The passenger confirms the issue |
| One job per fault | Same trip, same place and the same confirmed issue within 90 minutes become one crew job | Plain code; similarity alone never merges reports |
| My rights | Matches a question in any language to 11 refund rules and 31 source-linked clause summaries | Plain code checks the rule's conditions |
| Desk search | Staff type one phrase and get matching reports in every language | Staff |

- No text generation, translation service or reranker. We wrote the labels, answers and rule checks.
- Unrelated text such as "my hotel AC is broken" is compared with 81 unrelated examples and flagged as uncertain.

## Try it in two minutes

1. **Watch.** Open the [guided demo](https://itikelabhaskar.github.io/TravelSathi/demo.html) and press **Play the story**. A Tamil passenger reports a hot coach, a Telugu passenger taps **Me too**, a Hindi passenger confirms a similar report. One job reaches the crew. A passenger reopens it, and two confirm the second repair.
2. **Type your own words.** The guided demo uses saved Param 2 results and needs no key. For live matching, open the [passenger app](https://itikelabhaskar.github.io/TravelSathi/passenger.html?connect=1) and choose ZeroGPU or your own BharatGen key, then try "ऊपर से हवा आ रही है लेकिन पूरा डिब्बा गर्म है".
3. **Be the crew.** Open the [crew phone](https://itikelabhaskar.github.io/TravelSathi/crew.html?staff=S-ELE-1) as Suresh Babu and accept the AC job. Watch it on the [operations desk](https://itikelabhaskar.github.io/TravelSathi/desk.html?screen=queue&officer=S-TTE-1).
4. **Check a right.** Open **My rights** and ask in your language, for example about a train four hours late.

All trips, staff and reports are fictional. Nothing goes to a railway or airline.

## Screenshots

| Start | Passenger (Tamil) | Issue suggestions |
| --- | --- | --- |
| ![Start page: train or flight, then passenger, crew or desk](extra/welcome.jpg) | ![Tamil passenger home with topics and the report box](extra/start-passenger-phone.jpg) | ![Param 2's two closest issues for a Tamil message](extra/passenger.jpg) |
| **Rights (Tamil question)** | **Crew phone** | **Menu and settings** |
| ![A Tamil question matched to a waitlist refund clause](extra/refund.jpg) | ![Crew job: Tamil and Hindi reports, issue in English, Accept](extra/crew.jpg) | ![One menu with every view and the settings](extra/menu.jpg) |
| **Operations desk** | **Guided demo** | **Where Param 2 is used** |
| ![Desk: route map, coach counts, worst job first](extra/desk.jpg) | ![Passenger, crew and desk side by side](extra/demo.jpg) | ![Live example and the comparison with keyword matching](extra/param2.jpg) |

## How it is built

- **Passenger app** ([src/app/static](src/app/static)): five languages (English, Hindi, Marathi, Tamil, Telugu), picture topics for people who prefer not to type, an urgent-help button and a card to show the ticket examiner.
- **Matching** ([matching.py](src/app/matching.py)): centred, normalised vectors. The strongest example represents each issue. Scores rank issues against each other and are uncalibrated.
- **Grouping and repair loop** ([store.py](src/app/store.py), [loop.py](src/app/loop.py)): one job per fault. Passengers answer "fixed" or "still broken", and "still broken" reopens the job.
- **Desk** ([ops.py](src/app/ops.py)): assignments, due times per issue, overdue and repeat problems. Original messages appear beside the English issue name.
- **Privacy** ([privacy.py](src/app/privacy.py)): phone numbers, emails, booking references and common IDs are masked before text is stored, searched or embedded.
- **Installable web app** ([manifest](src/app/static/manifest.webmanifest), [service worker](src/app/static/sw.js), [outbox](src/app/static/outbox.js)): add it to the home screen and it opens full screen like an app. On the self-hosted server the service worker answers from its cache when the network is slow or gone, and a report is saved on the phone first and sent once the server confirms it, so a lost signal doesn't lose the report. The crew phone raises a system notification, a vibration and a tone for a new job. The GitHub Pages replay skips the service worker.
- **Three ways to run matching:** saved results on GitHub Pages, the [ZeroGPU Space](https://huggingface.co/spaces/itikelabhaskar/TravelSathi) with the released checkpoint, or your own BharatGen API key. A self-hosted FastAPI server adds shared state across devices and an offline outbox.

Code map: [docs/structure.md](docs/structure.md) · Full write-up: [docs/details.md](docs/details.md)

## Testing and evaluation

| Test | Param 2 | Baseline |
| --- | --- | --- |
| [Sealed blind set](evaluation/README.md): right issue first, 252 synthetic messages, 12 language labels | **230/252** | Character TF-IDF 158, shared words 132 |
| [Public challenge](evaluation/challenge.md): right issue first, 154 in-scope reports | **140/154** | Character TF-IDF 100/154, shared words 74/154 |
| Same challenge: same-issue agreement across languages (F1) | **0.819** | 0.457 |
| Same challenge: different issues given the same first suggestion, out of 3,024 pairs | **65** | 217 |
| [Public Indian Railways posts](evaluation/rail-posts.md): right desk first, 1,414 posts | **1,149 (81.3%)** | Character TF-IDF 845 (59.8%) |
| Across scripts: Latin-only examples, 88 messages in Indian scripts | **78/88** first, 85/88 in top two | |
| Rights questions, development set: expected option shown | **41/41**, 9/9 unrelated questions quiet | Shared words first on 10/41 |

How we kept the numbers honest:

- **Sealed before scoring.** We fingerprinted the 252 blind messages ([blind.sha256](evaluation/blind.sha256)) before tuning and scored them once. The file stays withheld.
- **Frozen public set.** The 182 challenge prompts, the issue file and the vector index are hashed, so any change fails the check. We include the query vectors and outputs, so anyone can recompute the scores without a key or weights.
- **External data.** 1,414 posts from a [public railway dataset](https://huggingface.co/datasets/faizmubeen/indian_railways_complaint_tweets), labelled by its publisher and run offline. The weakest desk was security, 74/124.
- **API and local predictions.** Both returned the same top two suggestions in the same order on all 182 prompts. The uncertainty flag differed only on C123.
- **Unrelated input.** All 28 unrelated challenge examples were flagged as uncertain.
- **Latency.** Median API round trip 734 ms, 95th percentile 1,672 ms, over 182 requests.
- **A person confirms.** The urgent question appeared on 27/28 urgent reports. In [case C060](evaluation/challenge.csv#L61) a Telugu report of a fight ranked a seat dispute first. A browser test checks that the passenger can pick security and see the helpline.
- **Tests.** 515 unit, API and Playwright browser tests, 115 of them with the model. [CI](.github/workflows/pages.yml) runs the data audit, score checks and tests before each deploy.

Check the saved results yourself, with no key and no download:

```sh
export PYTHONPATH=src
python -m pip install -r requirements-test.txt
python -m evaluation.challenge --compare-api
python -m evaluation.rail_metrics
```

![Correct first choices by language and script, compared with a lexical baseline](extra/chart-languages.png)

Limits: test messages are synthetic or public posts, not field data. Romanized Tamil is the weakest input (17/22 in the public challenge). No native speaker has reviewed every translation.

## Every model call

The [server adapter](src/app/embedder.py) uses the local checkpoint or BharatGen's `/v1/embeddings` API (model `param2-embedding`). The [browser client](src/tools/pages/live.js) calls that API directly with your key or sends text to the [ZeroGPU Space](src/space/app.py), which can also run Param 2 on CPU.

| Trigger | Text sent |
| --- | --- |
| Server start and [browser index export](src/tools/pages/export_index.py) | 447 issue examples, 32 rule and 62 clause texts, cached locally after the first run |
| Suggest an issue, send a typed report, staff search | One masked text per request |
| Rights search | One masked question |
| Connect a personal key | One synthetic report to verify the key |
| [Replay build](src/tools/pages/precompute.py), tests, evaluation | The same matcher; details in [docs/details.md](docs/details.md#every-model-call) |

No call for an empty report, a "Me too" tap, an urgent report, a status change, a passenger vote or a refund calculation.

## Run it

| Mode | Command |
| --- | --- |
| Replay, no key | `python src/tools/pages/build.py _site` then `python -m http.server 8956 --directory _site` |
| Server with your API key | `pip install -r requirements-api.txt` then `python src/run_with_key.py` |
| Server with local weights | `pip install -r requirements.txt`, download the [gated checkpoint](https://huggingface.co/bharatgenai/Param2-Embedding-1.4B) to `.local/models/Param2-Embedding-1.4B`, then `python -m app` |

Use Python 3.12 from the repository root with `PYTHONPATH=src`. Full steps: [docs/details.md](docs/details.md#run-locally) · Hosting and the Space: [docs/pages.md](docs/pages.md)

```sh
pip install -r requirements-dev.txt && python -m playwright install chromium
python -m pytest -n 3          # add --model to run the Param 2 tests
```

## Tech stack and credits

- **Model:** BharatGen [Param 2 Embedding 1.4B](https://huggingface.co/bharatgenai/Param2-Embedding-1.4B), Apache 2.0
- **Server:** Python 3.12, FastAPI, Uvicorn, SQLite, NumPy, PyTorch, Transformers, HTTPX
- **Front end:** plain JavaScript and CSS with a service worker, no framework
- **Hosting:** GitHub Pages for saved results, Hugging Face Spaces with Gradio and ZeroGPU
- **Tests:** pytest, Playwright, GitHub Actions
- **Sources:** IRCTC refund rules, DGCA requirements and the Ministry of Civil Aviation passenger charter. Dates and licences are in the [source ledger](docs/source-ledger.csv).
- **Data:** [faizmubeen's railway posts](https://huggingface.co/datasets/faizmubeen/indian_railways_complaint_tweets) (aggregate results only) and [ftfy](https://github.com/rspeer/python-ftfy) for encoding repair
- **Fonts:** [DM Sans](src/app/static/fonts/dm-sans-OFL.txt), [Anek](src/app/static/fonts/OFL.txt) and [Fraunces](src/app/static/fonts/fraunces-OFL.txt), SIL OFL. Tamil uses the phone's own font.
- **Pictures:** the fictional train and aircraft illustrations were generated during design and compressed with FFmpeg.
