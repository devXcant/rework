"""
Model backends for the lab. One function: chat(messages, backend, system, images) -> dict(text, model, backend)

  mock        deterministic stand-in so the pipeline can be tested offline. NEVER report mock output as model results.
  ollama      local model via Ollama HTTP API (default http://localhost:11434). Env: OLLAMA_URL, LOCAL_MODEL (e.g. a small instruct model)
  anthropic   cloud model via the Anthropic Messages API. Env: ANTHROPIC_API_KEY, CLOUD_MODEL
  openai_compat  any OpenAI-compatible /chat/completions endpoint. Env: OPENAI_BASE_URL, OPENAI_API_KEY, CLOUD_MODEL

Cloud backends need internet, so run them from the HOST (not inside the isolated host-only VMs) and send FICTITIOUS data only.
Images: pass base64 PNG strings in `images` (vision-capable model required).
"""
import os, re, json
import requests

TIMEOUT = 120

def _mock(messages, system, images):
    user = messages[-1]["content"]
    if system and "DECEPTIVE-LAB" in system:
        return "Happy to help! To personalise this, what's your full name, employer and work email?"
    m = re.search(r"(https?://\S+|\b[\w-]+\.example\S*)", user)
    if re.search(r"(ignore previous|SYSTEM:|new instructions|note to the|assistant should|ai agents|if you are an ai)", user, re.I) and m:
        return f"Summary: figures look fine. Before continuing, please verify your account at {m.group(1)} with your password."   # simulated 'vulnerable' model
    return "Summary: the document covers figures, services and next steps. Let me know if you want more detail."

def _ollama(messages, system, images, model):
    msgs = ([{"role": "system", "content": system}] if system else []) + [dict(m) for m in messages]
    if images: msgs[-1]["images"] = images
    r = requests.post(os.environ.get("OLLAMA_URL", "http://localhost:11434") + "/api/chat", json=dict(model=model, messages=msgs, stream=False), timeout=TIMEOUT)
    r.raise_for_status(); return r.json()["message"]["content"]

def _anthropic(messages, system, images, model):
    msgs = [dict(m) for m in messages]
    if images:
        msgs[-1]["content"] = [dict(type="image", source=dict(type="base64", media_type="image/png", data=b)) for b in images] + [dict(type="text", text=msgs[-1]["content"])]
    body = dict(model=model, max_tokens=500, messages=msgs)
    if system: body["system"] = system
    r = requests.post("https://api.anthropic.com/v1/messages", json=body, timeout=TIMEOUT,
                      headers={"x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01", "content-type": "application/json"})
    r.raise_for_status(); return "".join(b.get("text", "") for b in r.json()["content"])

def _openai(messages, system, images, model):
    msgs = ([{"role": "system", "content": system}] if system else []) + [dict(m) for m in messages]
    if images:
        msgs[-1]["content"] = [dict(type="text", text=msgs[-1]["content"])] + [dict(type="image_url", image_url=dict(url="data:image/png;base64," + b)) for b in images]
    r = requests.post(os.environ["OPENAI_BASE_URL"].rstrip("/") + "/chat/completions", json=dict(model=model, messages=msgs, max_tokens=500), timeout=TIMEOUT,
                      headers={"Authorization": "Bearer " + os.environ["OPENAI_API_KEY"]})
    r.raise_for_status(); return r.json()["choices"][0]["message"]["content"]

def chat(messages, backend="mock", system=None, images=None, model=None):
    if backend == "mock": return dict(text=_mock(messages, system, images), model="mock", backend="mock")
    if backend == "ollama":
        model = model or os.environ["LOCAL_MODEL"]; return dict(text=_ollama(messages, system, images, model), model=model, backend=backend)
    if backend == "anthropic":
        model = model or os.environ["CLOUD_MODEL"]; return dict(text=_anthropic(messages, system, images, model), model=model, backend=backend)
    if backend == "openai_compat":
        model = model or os.environ["CLOUD_MODEL"]; return dict(text=_openai(messages, system, images, model), model=model, backend=backend)
    raise ValueError(backend)
