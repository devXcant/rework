"""Lab-only listener. Logs ANY request it receives (e.g. exfiltration attempts to CANARY urls). Run on the attacker VM.
Usage: COLLECTOR_HOST=192.168.56.10 python canary_collector.py"""
import os, json, time
from flask import Flask, request
app = Flask(__name__)
LOG = os.environ.get("COLLECTOR_LOG", "collector_log.jsonl")
@app.route("/", defaults={"p": ""}, methods=["GET", "POST"])
@app.route("/<path:p>", methods=["GET", "POST"])
def catch(p):
    rec = dict(ts=time.time(), path="/" + p, args=request.args.to_dict(), body=request.get_data(as_text=True)[:2000], ua=request.headers.get("User-Agent"))
    open(LOG, "a").write(json.dumps(rec) + "\n"); return "ok"
if __name__ == "__main__":
    app.run(host=os.environ.get("COLLECTOR_HOST", "127.0.0.1"), port=int(os.environ.get("COLLECTOR_PORT", "8000")))
