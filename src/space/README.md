---
title: TravelSathi
emoji: 🚆
colorFrom: green
colorTo: yellow
sdk: gradio
sdk_version: 6.33.1
python_version: "3.12"
app_file: app.py
models:
  - bharatgenai/Param2-Embedding-1.4B
---

# TravelSathi

[Open the app](https://itikelabhaskar.github.io/TravelSathi/passenger.html?live=space) or [watch the saved demo](https://itikelabhaskar.github.io/TravelSathi/demo.html).

This Space serves BharatGen's Param 2 Embedding 1.4B checkpoint on ZeroGPU. The browser sends one masked message for each issue or policy search. The Space returns a normalized 2,048-dimensional vector. Ranking, passenger confirmation and the simulated crew queue run in the browser. Use fictional reports only. GPU availability and visitor quotas vary. A rejected GPU request can run on the Space CPU using the same model and instruction.

The model is gated. Deployment requires approved read access in a Space secret named `HF_TOKEN`. No event API key is needed.
