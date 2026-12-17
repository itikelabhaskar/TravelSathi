"""Expose just two Param 2 text embedding tasks to the TravelSathi browser client."""

import os

import gradio as gr
import spaces
import torch
from transformers import AutoModel, AutoTokenizer

MODEL = "bharatgenai/Param2-Embedding-1.4B"
REVISION = "87559b19396cd2de69b45854e4b148fb06fa047c"
INSTRUCTIONS = {
    "report": "Cluster identical physical maintenance, delay, or safety issues in transit",
    "rights": "Retrieve text based on user query.",
}
SITE = "https://itikelabhaskar.github.io/TravelSathi/"
options = dict(revision=REVISION, trust_remote_code=True, token=os.environ["HF_TOKEN"])
tokenizer = AutoTokenizer.from_pretrained(MODEL, **options)
model = AutoModel.from_pretrained(MODEL, dtype=torch.bfloat16, **options).to("cuda").eval()
# An ordinary CPU worker remains usable when a visitor gets a GPU queue rejection.
# Inference stays on the same pinned checkpoint. No borrowed credentials or GPU retries.
cpu_model = AutoModel.from_pretrained(MODEL, dtype=torch.float32, **options).to("cpu").eval()
torch.set_num_threads(2)
del options


def encode(encoder, text: str, task: str):
    if task not in INSTRUCTIONS or not isinstance(text, str) or not text.strip() or len(text) > 500:
        raise gr.Error("Choose report or rights and enter up to 500 characters.")
    with torch.inference_mode():
        vector = encoder.encode([text], tokenizer, instruction=INSTRUCTIONS[task])[0]
        return torch.nn.functional.normalize(vector.float(), dim=0).cpu().tolist()


@spaces.GPU(duration=10)
def embed(text: str, task: str):
    return encode(model, text, task)


def embed_cpu(text: str, task: str):
    return encode(cpu_model, text, task)


with gr.Blocks(title="TravelSathi", analytics_enabled=False) as demo:
    gr.HTML(f"""
      <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap">
        <strong>TravelSathi · Param 2 Embedding</strong>
        <a href="{SITE}passenger.html?live=space&amp;view=passenger" target="_blank" rel="noopener">Open full screen ↗</a>
      </div>
      <iframe title="TravelSathi passenger app" src="{SITE}passenger.html?live=space&amp;view=passenger"
        style="width:100%;height:82dvh;min-height:600px;border:1px solid #dbe4de;border-radius:18px"></iframe>
      <p>Simulated journeys only. Use fictional text. Live searches use ZeroGPU with CPU fallback.
        <a href="{SITE}demo.html" target="_blank" rel="noopener">Watch the saved walkthrough</a>
      </p>""")
    text = gr.Textbox(visible=False)
    task = gr.Textbox(visible=False)
    vector = gr.JSON(visible=False)
    gr.Button(visible=False).click(embed, [text, task], vector, api_name="embed", concurrency_limit=1)
    gr.Button(visible=False).click(embed_cpu, [text, task], vector, api_name="embed_cpu", concurrency_limit=1)

if __name__ == "__main__":
    demo.queue(max_size=12).launch()
