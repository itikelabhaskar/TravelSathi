# TravelSathi

**Three passengers report a broken AC in three languages. One technician gets one job.**

[Open TravelSathi](https://itikelabhaskar.github.io/TravelSathi/) · [Play the guided demo](https://itikelabhaskar.github.io/TravelSathi/demo.html) · [Try your own words on ZeroGPU](https://huggingface.co/spaces/itikelabhaskar/TravelSathi) · [Watch the 79-second video](extra/travelsathi-demo.mp4) · [Explore the benchmarks](https://itikelabhaskar.github.io/TravelSathi/benchmarks.html)

People on an interstate train can describe the same problem in completely different words and scripts. TravelSathi lets passengers report it in their own language, see who is responding and challenge a repair that didn't work. Staff see the original messages alongside a shared issue label. Passengers can also check which evidence to collect before leaving.

![Tamil and Hindi reports and a Telugu passenger joining the same job, shown beside the technician and operations desk](extra/demo.jpg)

## Try it in two minutes

1. **Watch the handoff.** In the [guided journey](https://itikelabhaskar.github.io/TravelSathi/demo.html), press **Play the story**. A Tamil passenger reports a hot coach, a Telugu passenger taps **Me too**, and a Hindi passenger confirms a similar report. The desk shows why the reports belong together. One passenger reopens the job. Two confirm the second repair.
2. **Try an unfamiliar complaint.** Open the [passenger app](https://itikelabhaskar.github.io/TravelSathi/passenger.html?connect=1). Choose ZeroGPU or enter your own authorized BharatGen embedding key. Try “ऊपर से हवा आ रही है लेकिन पूरा डिब्बा गर्म है”. Confirm the suggested issue only if it fits.
3. **Take the job.** In the same browser profile, open the [crew phone](https://itikelabhaskar.github.io/TravelSathi/crew.html?staff=S-ELE-1) as Suresh Babu, then accept the AC job for coach B3. Check [operations](https://itikelabhaskar.github.io/TravelSathi/desk.html?screen=queue&officer=S-TTE-1) and the passenger's phone. The manual queue is separate from the guided story.
4. **Check a right.** Try **My rights** with a question in your language. Compare a train running four hours late with a passenger cancelling four hours before departure. Open the linked clause before relying on a result.

All journeys, staff and reports are simulated. Nothing goes to a transport operator. Use fictional information only. For emergencies use the appropriate official helpline.

## Choose a mode

| Mode | What works | Where the data goes |
| --- | --- | --- |
| [Saved replay](https://itikelabhaskar.github.io/TravelSathi/) | No login. Saved examples, manual reporting, crew handoff, rule checks and guided demo. Unseen wording needs live matching or manual selection. | Browser storage in this profile |
| [ZeroGPU](https://itikelabhaskar.github.io/TravelSathi/passenger.html?live=space) | New text through BharatGen's released checkpoint. If ZeroGPU rejects a queued request, the Space tries CPU once and labels the switch. Queue times and daily quotas apply. Use **Change** to return to replay. | Masked text goes to the [Space](https://huggingface.co/spaces/itikelabhaskar/TravelSathi). Ranking and the queue stay in the browser. |
| [Your API key](https://itikelabhaskar.github.io/TravelSathi/passenger.html?connect=1) | Live matching on the current passenger or desk page while your key works. The guided story always uses saved results on Pages. | This page sends the key and masked input directly to BharatGen. Reload, leave or disconnect to clear the key. |
| Self-hosted FastAPI | Shared state across devices, full-vector staff search and the offline outbox. Run one process on a trusted network. | Local SQLite. Choose local inference or your own authorized API access. |

A Space iframe may have separate storage. Open the app in a full tab for the multi-tab experience. Browser modes share reports across tabs on the same origin, not across devices. The server's example staff picker is not authentication.

## How matching works

**Param 2 Embedding 1.4B is the only AI model used by the product.** It returns 2,048 numbers for a text. Matching uses vector arithmetic. Labels, response options, explanations and rule conditions are authored. There is no generative answer, translation service or learned reranker.

- [Issue matching](src/app/matching.py) compares centred, normalized vectors against 366 examples for 22 rail and air issues and 81 unrelated examples. The strongest example represents each issue. A softmax gives relative scores, not calibrated probabilities. The passenger confirms the issue.
- [Grouping](src/app/store.py) requires the same trip, location and confirmed issue within 90 minutes. A second report from one phone does not create a second passenger. A manual join needs no inference.
- [Operations](src/app/ops.py) shows crew assignments, location, overdue work and reopenings. A technician accepting an unassigned job claims it. [Passenger feedback](src/app/loop.py) determines whether it closes.
- [Rights](src/app/rules.py) uses 11 rule entries and [31 source-linked summaries](src/app/content/passages.json). Each clause has one passenger-style example. Close, conflicting matches prompt a choice before checking facts. This is guidance. Only the operator decides a claim.
- **Languages.** The passenger and crew UI support English, Hindi, Marathi, Tamil and Telugu. Operations uses English. Script hints help group messages, but Devanagari can be Hindi or Marathi and Latin script can represent several languages. The original message stays visible.

## Check the results yourself

[![Verification and deployment](https://github.com/itikelabhaskar/TravelSathi/actions/workflows/pages.yml/badge.svg)](https://github.com/itikelabhaskar/TravelSathi/actions/workflows/pages.yml)

### Public railway posts

Param 2’s first suggestion matched the expected desk on **1,149 of 1,414 posts (81.3%)** from an [external Indian Railways dataset](evaluation/rail-posts.md). Character TF-IDF matched 845 (59.8%). Giving each desk equal weight yields **74.8%** versus **48.3%**. The first two suggestions included the expected desk on 1,293 posts (91.4%). All uncertain matches counted.

The labels come from the publisher. This measures agreement with those categories. Security was weakest at 74/124, which makes passenger correction important. Only three retained posts had at least five Indic-script letters. We evaluate multilingual behavior separately.

[Inspect the mistakes by desk](https://itikelabhaskar.github.io/TravelSathi/benchmarks.html#rail) · [Cleaning and sampling](evaluation/rail-posts.md#what-survived-cleaning) · [Aggregate counts](evaluation/rail-results.json)

### Multilingual synthetic tests

Start with the [182 public prompts](evaluation/challenge.csv). The [test protocol](evaluation/challenge.md), [query vectors](evaluation/open/queries.npz), [local predictions](evaluation/open/observed.json) and [event API decisions](evaluation/open/event-api.json) are included. These synthetic cases were frozen before scoring. Their author knew the categories. This is a reproducible regression test, separate from the earlier blind experiment.

From the repository root, in a Python 3.12 virtual environment, set `$env:PYTHONPATH = "src"` in PowerShell or `export PYTHONPATH=src` in a POSIX shell.

```sh
python -m pip install -r requirements-test.txt
python -m evaluation.challenge --compare-api
python -m evaluation.challenge --language te --errors
python -m evaluation.profile
python -m evaluation.rail_metrics
```

These commands recompute synthetic rankings from vectors and verify totals from the external confusion matrix. No model download or API key is needed to check the saved results. [Re-run inference](evaluation/challenge.md#reproduce-the-run) to test the checkpoint itself.

| Open evaluation | TravelSathi | Character TF-IDF |
| --- | ---: | ---: |
| Correct first suggestion, 154 in-scope reports | **140/154** | 100/154 |
| Same-issue agreement across languages, F1 | **0.819** | 0.457 |
| Different issues predicted as the same, out of 3,024 negative pairs | **65** | 217 |

The pairing check compares first choices on 3,402 same-mode, non-urgent pairs across language labels. These pairs reuse messages. They measure category agreement, not real incidents or staff hours saved. The passenger chooses the issue before the trip, location and time checks run.

The intended issue appeared in the first two on **147/154** reports. All 28 unrelated examples were flagged as uncertain. Raw cosine also scored 140/154 first, so this run gives no evidence that centering alone improves top-one accuracy. The API and local weights agreed on the top two in order on 182/182 prompts. One uncertainty flag differed.

**Across scripts.** We removed every Indian-script issue example, leaving 197 Latin-script examples including romanized Hindi and Tamil. On the 88 synthetic messages in Hindi, Marathi, Tamil and Telugu with no Latin letters, the right issue still ranked first on **78/88** and in the first two on **85/88**. Tamil in Latin script remained a weak spot in the full index, with 17/22 first choices correct against 19/22 for character matching.

[Vector sizes and timing](evaluation/challenge.md#additional-checks-on-the-same-cases) cover four widths and 182 sequential API requests. The median round trip was 734 ms and the 95th percentile was 1,672 ms, including network and server time.

**Where human confirmation mattered.** The urgent question appeared on 27/28 urgent reports and 4/126 ordinary ones. In [case C060](evaluation/challenge.csv#L61), a Telugu report about two people fighting ranked a seat dispute first and security second. The browser test verifies the passenger can choose security and get the helpline. The desk shows the passenger's choice. Opening **Why?** reveals the model's original suggestion. Always use official emergency channels for actual incidents.

[All language and mode results](evaluation/challenge.md#results) · [Machine-readable scores](evaluation/open/scores.json) · [Browser parity and correction tests](tests/test_challenge.py)

## Other evaluations

| Check | Param 2 | Comparison |
| --- | --- | --- |
| First issue correct on 252 sealed synthetic messages | **230/252** | Letter-pattern TF-IDF 158/252, shared words 132/252 |
| Expected option available on 41 development questions about rights | **41/41** | Correct summary first on 40/41, shared words first on 10/41 |
| Unrelated rights questions with no result | **9/9** | Same development set |
| First issue correct on an API sample from the tuning sets | **47/48** | 11/12 unrelated inputs flagged as uncertain |

The sealed set used 21 issues. We later added a dirty-cabin issue for flights. First-choice accuracy stayed at 230/252 and top-two coverage went from 242 to 241. The blind file is withheld. Its [fingerprint](evaluation/blind.sha256), [results](evaluation/blind_results.json) and [baseline](evaluation/keyword_results.json) document the run. Synthetic evaluation text was prepared offline with AI assistance. We have not measured field performance or obtained native-speaker review for every translation.

![Correct first choices by language and script, compared with a lexical baseline](extra/chart-languages.png)

Issue evaluation covered English, Hindi, Marathi, Bengali, Gujarati, Kannada, Malayalam, Punjabi, Tamil and Telugu, plus Hindi and Tamil in Latin script. Romanized Tamil was weakest at 15/21. A Kannada home power-cut question can resemble a train fault. User confirmation is essential. Rights questions were used for tuning and measure availability of a relevant option, not successful refunds.

See [the evaluation protocol](evaluation/README.md), [API examples](evaluation/live-results.json), [rail regressions](evaluation/live-rail-rights.json), [coverage](evaluation/live-coverage.json), [local policy results](evaluation/passage-results-local.json) and [API policy results](evaluation/passage-results-api.json).

## Run locally

Use Python 3.12. From the repository root, create and activate a virtual environment. On Windows use `py -3.12 -m venv .venv` and `.venv\Scripts\Activate.ps1`. On macOS or Linux use `python3.12 -m venv .venv` and `source .venv/bin/activate`. Set `$env:PYTHONPATH = "src"` in PowerShell or `export PYTHONPATH=src` in a POSIX shell.

**Replay without a key or model download**

```sh
python src/tools/pages/build.py _site
python -m http.server 8956 --bind 127.0.0.1 --directory _site
```

Open [the local replay](http://127.0.0.1:8956/). The browser needs an HTTP origin. Use a disposable output directory.

**Full server with your own API key**

```sh
python -m pip install -r requirements-api.txt
python src/run_with_key.py
```

The launcher prompts without echoing or writing the key. For automated use, set `PARAM_BACKEND=api` and inject `PARAM_API_KEY` as a server secret, then run `python -m app`. The [environment template](.env.example) lists names only. Unset optional fields use defaults. No environment file is loaded automatically.

**Full server using the released checkpoint**

```sh
python -m pip install -r requirements.txt
hf auth login
hf download bharatgenai/Param2-Embedding-1.4B --revision 87559b19396cd2de69b45854e4b148fb06fa047c --local-dir .local/models/Param2-Embedding-1.4B
python -m app
```

Get approval for the [gated model](https://huggingface.co/bharatgenai/Param2-Embedding-1.4B) first. The loader runs the checkpoint's custom Python code. Review that pinned revision. Initial indexing on CPU can take several minutes. Open [Welcome](http://127.0.0.1:8000/welcome) and check [health](http://127.0.0.1:8000/api/health).

## Every model call

The server uses [one adapter](src/app/embedder.py). The hosted app uses [browser transport](src/tools/pages/live.js), the [ZeroGPU function](src/space/app.py) or a direct request to BharatGen's `/v1/embeddings` endpoint with model ID `param2-embedding`.

| Trigger | Text sent and instruction |
| --- | --- |
| Server initialization and [browser index export](src/tools/pages/export_index.py) | 447 issue inputs with the report instruction, 32 rule and 62 clause inputs without an instruction. The API caches these reference vectors locally. |
| Suggest an issue, submit a typed non-urgent report, or search the staff queue | One masked text per request with `Cluster identical physical maintenance, delay, or safety issues in transit`. Browser confirmation can reuse the preceding suggestion. |
| Search rights | One masked question with `Retrieve text based on user query.` for both rules and summaries. |
| Connect a provider through the browser chooser | One synthetic report verifies a personal API key. ZeroGPU starts with the first real search. A rejected GPU job can send that same masked query to the same Space CPU once. |
| Welcome examples and guided story | Pages uses saved outputs. The full server uses the same suggestion, submission and rights routes, including the first welcome sample. |
| [Replay generation](src/tools/pages/precompute.py), tests and evaluation | The same model encodes the 541 references and 348 report and 69 question samples for a full replay build. Evaluation scripts call the same matcher or the running server for each case. |

The [public rail post evaluation](evaluation/rail-posts.md) ran offline with the same checkpoint and report instruction. After the three initialization batches, 100 local batches of 16 covered 1,414 cleaned posts and 186 paired comparisons. No external posts entered the app, Space or event API.

For the public challenge, [capture.py](evaluation/capture.py) initializes the same matcher with three local reference batches and embeds each of 182 synthetic messages once. [live.py](evaluation/live.py) with `--challenge` sends those same messages to `/api/suggest` on a running API backend. Neither creates tickets. The offline verification loads recorded vectors and sends nothing.

No embedding is requested for an empty report, a manual join, an urgent submission, a status update, a passenger vote or an eligibility calculation. A typed message may already have triggered a suggestion. The [browser ranker](src/tools/pages/rank.js) uses full vectors for decisions and a normalized 256-number prefix for staff comparisons.

## Data, tests and credits

Run `python -m evaluation.audit` to verify the 541 reference inputs, 533 distinct normalized texts, clause references, duplicate scopes, script counts and [source ledger](docs/source-ledger.csv). These are short, complete inputs of 8–102 tokens with the model tokenizer. The audit flags broken encoding, markup, links, handles and unexpected control characters while allowing Indic joiners. Tamil-script references cover only two issue categories. Counts by script cannot identify each language or replace fluent review. We normalize Unicode and digits, check near-duplicates and mask recognized email addresses, phone numbers, booking references and common identifiers before queuing. Unusual formats, personal names or addresses may remain. Use fictional data only.

```sh
python -m pip install -r requirements-dev.txt
python -m playwright install chromium
python -m pytest -n 3
python -m pytest -n 2 --model
```

The second run also needs the downloaded checkpoint. The [verification workflow](.github/workflows/pages.yml) runs the data audit, overlap check, offline score verification and tests without weights before each Pages deployment. See [hosting and verification](docs/pages.md) for rebuilding assets and checking credentials.

The [IRCTC rules](https://contents.irctc.co.in/en/RefundCancellationRules.pdf) and [March announcement](https://www.pib.gov.in/PressReleasePage.aspx?PRID=2244597&lang=1&reg=20) differ on voluntary cancellations. Affected cards link both and ask the passenger to check the booking. Flight sources include DGCA requirements and the Ministry of Civil Aviation passenger charter. The ledger records licences and dates. We distribute our own summaries and links.

The external evaluation uses [faizmubeen’s railway posts](https://huggingface.co/datasets/faizmubeen/indian_railways_complaint_tweets) and [ftfy](https://github.com/rspeer/python-ftfy) for offline encoding repair. The source ledger records redistribution limits. Only aggregate results are included.

BharatGen provides the [Param 2 weights](https://huggingface.co/bharatgenai/Param2-Embedding-1.4B) under Apache 2.0. FastAPI, Uvicorn, HTTPX, NumPy, PyTorch, Transformers, Gradio and Hugging Face Spaces support the app. [DM Sans](src/app/static/fonts/dm-sans-OFL.txt), [Anek](src/app/static/fonts/OFL.txt) and [Fraunces](src/app/static/fonts/fraunces-OFL.txt) are served locally under SIL OFL. The fictional train and aircraft illustrations were generated during design and compressed with FFmpeg.

## Next step

Pilot the handoff with one staffed service and consenting participants. Measure wrong merges, time to first response, reopenings and language-specific misses before connecting to any real operator.
