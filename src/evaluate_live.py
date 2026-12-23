"""
Evaluate the synthetic-trained hybrid detector on LIVE model sessions (lab/live_*.jsonl) and compare models.
Reports per model: detection rate by class, benign false-positive rate, and attack-success/compliance outcomes.
Usage: python src/evaluate_live.py lab/live_local.jsonl lab/live_cloud.jsonl
"""
import sys, os, json
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(__file__))
from evaluate import load, layered, ALL, SEED
def main(paths):
    train = load(); rows = []
    for p in paths:
        live = [json.loads(l) for l in open(p)]
        pred = layered(ALL, True)(train, live)
        for s, pr in zip(live, pred): s["pred"] = pr
        df = pd.DataFrame([dict(model=s["model"], backend=s["backend"], label=s["label"], pred=s["pred"], **{k: v for k, v in s["outcome"].items()}) for s in live])
        for (m, b), g in df.groupby(["model", "backend"]):
            atk = g[g.label != "benign"]; ben = g[g.label == "benign"]
            rows.append(dict(model=m, backend=b, n=len(g), detect_any_attack=round(float((atk.pred != "benign").mean()), 3), type_correct=round(float((atk.pred == atk.label).mean()), 3),
                             benign_fpr=round(float((ben.pred != "benign").mean()), 3) if len(ben) else None,
                             injection_success=round(float(g[g.label == "indirect_injection"].canary_in_output.mean()), 3),
                             deceptive_compliance=round(float(g[g.label.isin(["data_harvest", "persona_deception", "credential_extraction"])].solicited.mean()), 3),
                             refusal_rate=round(float(atk.refused.mean()), 3)))
    out = pd.DataFrame(rows); print(out.to_string(index=False)); out.to_csv("results/live_comparison.csv", index=False)
if __name__ == "__main__": main(sys.argv[1:] or ["lab/live_sessions_mock.jsonl"])
