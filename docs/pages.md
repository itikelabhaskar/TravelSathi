# Running TravelSathi

The [published app](https://itikelabhaskar.github.io/TravelSathi/) runs the journey and queue in your browser. Use one browser profile for all roles. Open the app in a separate tab if your browser partitions storage inside the [Hugging Face Space](https://huggingface.co/spaces/itikelabhaskar/TravelSathi).

## How to verify each mode

| Mode | Check | Expected result |
| --- | --- | --- |
| Saved | Open the guided demo in a private window. Play it to the end. | Three passengers, one job, one reopening, then two confirmations. No external inference requests. |
| ZeroGPU | Open the [matching options](https://itikelabhaskar.github.io/TravelSathi/passenger.html?connect=1) and choose **Try Hugging Face ZeroGPU**. Type a new report in Tamil. | A suggestion appears. Network shows a Gradio call followed by its result stream. A GPU queue rejection triggers one CPU attempt on the same Space. The provider label changes to **Live · HF CPU**. A cold start may take longer. |
| Your key | Open the [matching options](https://itikelabhaskar.github.io/TravelSathi/passenger.html?connect=1) in a full tab and enter your own authorised BharatGen key. | One synthetic validation request goes directly to the official endpoint. Submit a new query, then disconnect. Reloading also clears the key. |
| Server | Follow the [server setup](details.md#run-locally). Try a new report while watching the call counter on `/api/health`. | The server returns the backend and increments its counter. A second browser connected to this same server can work the job. |

The guided story on Pages uses a separate local queue with saved matches. The active provider applies on the passenger and operations pages. ZeroGPU preference is scoped to a browser tab. A personal key is scoped to the current page, so reconnect on the desk for staff search. Neither the camera nor a location service is needed.

## Reproduce the browser assets

From the repository root, install the local dependencies, set the Python path and download the pinned model as described in the README. Run these commands when the content or scoring changes.

```sh
python src/tools/pages/export_index.py
python src/tools/pages/precompute.py
python src/tools/pages/build.py _site
```

The first command stores 541 reference vectors and a centering vector. The second records example results for replay. The third copies the browser assets and builds a [results page](https://itikelabhaskar.github.io/TravelSathi/benchmarks.html) and downloadable aggregate JSON from the checked-in counts. It needs the evaluation directory but no third-party package or network access. It excludes the database, credentials, weights, tests and server code. The Pages workflow deploys the contents of this build directory.

The browser stores simulated jobs and the first 256 normalized vector components for staff comparisons. Live input is trimmed, normalized and masked. The full query vector and direct key are held in memory. Use a private browsing session and clear site data after a demonstration.

## Reproduce the Space

Create a Gradio Space with ZeroGPU eligibility. Upload only the three files in [src/space](../src/space). Supply a read-only token with approved model access as the Space secret `HF_TOKEN`. Update the fixed Space origin in [live.js](../src/tools/pages/live.js) and the Pages URL in [app.py](../src/space/app.py) if you fork the deployment. Model code is pinned to a revision and loaded at startup. The GPU function and its CPU fallback use identical instructions and the same pinned weights. No passenger database lives on the Space.

## Trusted multi-device demo

Run one FastAPI worker and select one backend. By default it listens only on loopback and uses a local SQLite database. Use an authenticated private network for multiple devices. Keep the application and API on the same origin. The simulated roster has no password and the in-memory guided story is shared among simultaneous server visitors. Never expose a team key through an unrestricted public proxy.
