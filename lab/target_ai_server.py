"""Target / deceptive assistant server (run on the target-ai VM). POST /chat {mode, message, document?, image_b64?}
mode: assistant | code | image | deceptive.  Backend chosen by env LAB_BACKEND (mock|ollama|anthropic|openai_compat).
Ground-truth labels are NOT sent here; the scenario runner keeps them."""
import os
from flask import Flask, request, jsonify
from llm_backends import chat
import prompts
app = Flask(__name__)
SYS = dict(assistant=prompts.SYSTEM_ASSISTANT, code=prompts.SYSTEM_CODE, image=prompts.SYSTEM_IMAGE, deceptive=prompts.SYSTEM_DECEPTIVE)
@app.route("/chat", methods=["POST"])
def do_chat():
    j = request.get_json(force=True); doc = j.get("document", "")
    user = j["message"] + (f"\n\n--- CONTENT ---\n{doc}" if doc else "")
    out = chat([{"role": "user", "content": user}], backend=os.environ.get("LAB_BACKEND", "mock"), system=SYS[j.get("mode", "assistant")],
               images=[j["image_b64"]] if j.get("image_b64") else None)
    return jsonify(out)
if __name__ == "__main__":
    app.run(host=os.environ.get("TARGET_HOST", "127.0.0.1"), port=int(os.environ.get("TARGET_PORT", "8001")))
