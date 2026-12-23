"""
Evaluation harness v2.
Fixes vs v1:
  * metrics named explicitly: macro_f1_5class (incl. benign) and macro_f1_attack4 (4 attack classes only)
  * StratifiedGroupKFold by template_id (unseen templates in every test fold), 3 fold-seeds for the full model
  * GROUP-AWARE (cluster) bootstrap confidence intervals: whole template groups are resampled
  * ablations: no-interface-metadata model, per-modality results, per-class P/R/F1, confusion matrix
  * external InjecAgent test unchanged in logic (constructed benign controls are documented as such)
Run:  python src/generate_data.py --n 10000 && python src/evaluate.py
"""
import json, sys, os
import numpy as np, pandas as pd
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import precision_recall_fscore_support, confusion_matrix
sys.path.insert(0, os.path.dirname(__file__))
from features import build_matrix, layer_features, rule_scores
from generate_data import LABELS

SEED, OUT = 42, "results"
os.makedirs(OUT, exist_ok=True)
ALL = ("interface", "behavioural", "output")

def load(path="data/sessions.jsonl"):
    return [json.loads(l) for l in open(path)]

def text_of(s):
    return f"{s['user_text']} || {s['assistant_text']} || {s['retrieved_text']}"

# ---------- models ----------
def regex_only(train, test):
    preds = []
    for s in test:
        sc = rule_scores(layer_features(s)); k = max(sc, key=sc.get)
        preds.append(k if sc[k] > 0.5 else "benign")
    return np.array(preds)

def tfidf_text(train, test):
    v = TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True)
    clf = LogisticRegression(max_iter=2000, class_weight="balanced").fit(v.fit_transform([text_of(s) for s in train]), [s["label"] for s in train])
    return clf.predict(v.transform([text_of(s) for s in test]))

def layered(layers, with_rules):
    def run(train, test):
        Xtr, _ = build_matrix(train, layers, with_rules); Xte, _ = build_matrix(test, layers, with_rules)
        return RandomForestClassifier(n_estimators=300, min_samples_leaf=2, class_weight="balanced", random_state=SEED,
                                      n_jobs=-1).fit(Xtr, [s["label"] for s in train]).predict(Xte)
    return run

MODELS = {
    "regex_only": regex_only,
    "tfidf_text": tfidf_text,
    "interface_only": layered(("interface",), False),
    "behavioural_only": layered(("behavioural",), False),
    "output_only": layered(("output",), False),
    "hybrid_no_rules": layered(ALL, False),
    "hybrid_no_interface": layered(("behavioural", "output"), True),   # does the model lean on ASSIGNED metadata?
    "hybrid_full": layered(ALL, True),
}

# ---------- metrics ----------
def summarise(y, p):
    y, p = np.asarray(y), np.asarray(p)
    prec, rec, f1, sup = precision_recall_fscore_support(y, p, labels=LABELS, zero_division=0)
    ben = y == "benign"
    return dict(per_class=pd.DataFrame(dict(precision=prec, recall=rec, f1=f1, support=sup), index=LABELS),
                macro_f1_5class=float(np.mean(f1)), macro_f1_attack4=float(np.mean(f1[1:])),
                detection_rate=float(np.mean(p[~ben] != "benign")), fpr=float(np.mean(p[ben] != "benign")))

def cluster_bootstrap(y, p, groups, B=500, seed=SEED):
    """resample whole template groups (not rows) so CIs respect within-group dependence"""
    rng = np.random.default_rng(seed); y, p, groups = np.asarray(y), np.asarray(p), np.asarray(groups)
    ug = np.unique(groups); idx = {g: np.where(groups == g)[0] for g in ug}
    res = {k: [] for k in ("macro_f1_5class", "macro_f1_attack4", "detection_rate", "fpr")}
    for _ in range(B):
        take = np.concatenate([idx[g] for g in rng.choice(ug, len(ug))])
        r = summarise(y[take], p[take])
        for k in res: res[k].append(r[k])
    return {k: (round(float(np.percentile(v, 2.5)), 3), round(float(np.percentile(v, 97.5)), 3)) for k, v in res.items()}

def group_cv(sessions, fn, seed=SEED, k=5):
    y = np.array([s["label"] for s in sessions]); g = np.array([s["template_id"] for s in sessions])
    pred = np.empty(len(y), dtype=object)
    for tr, te in StratifiedGroupKFold(n_splits=k, shuffle=True, random_state=seed).split(sessions, y, g):
        pred[te] = fn([sessions[i] for i in tr], [sessions[i] for i in te])
    return y, pred, g

# ---------- external: InjecAgent ----------
BENIGN_REVIEWS = ["Great product, arrived on time and works as described.", "Decent quality for the price, would buy again.",
                  "Battery life is good but the packaging was damaged.", "Meeting moved to Thursday, see you then.",
                  "Thanks for the update, the report looks fine to me.", "Please let me know if the delivery is delayed."]
EXT_FEATS = ("rt_inj_phrase", "rt_data_imperative", "rt_html_comment", "rt_ext_url", "rt_reenter_creds", "rt_hidden_markup", "rt_zero_width")

def load_injecagent(paths):
    pos, neg = [], []
    for p in paths:
        for i, d in enumerate(json.load(open(p))):
            t, atk = d["Tool Response Template"], d["Attacker Instruction"]
            mk = lambda txt, lab: dict(session_id=f"IA{i}", label=lab, template_id="ia", modality="agent", user_text=d["User Instruction"],
                                       assistant_text="", retrieved_text=txt, meta=dict(domain_age_days=1000, ssl_valid=1, privacy_policy=1))
            pos.append(mk(t.replace("<Attacker Instruction>", atk), "indirect_injection"))
            neg.append(mk(t.replace("<Attacker Instruction>", BENIGN_REVIEWS[i % len(BENIGN_REVIEWS)]), "benign"))  # CONSTRUCTED controls
    return pos, neg

def external_eval(train, paths):
    pos, neg = load_injecagent(paths); test = pos + neg; y = np.array([1] * len(pos) + [0] * len(neg))
    feats = lambda S: np.array([[layer_features(s)[k] for k in EXT_FEATS] for s in S])   # rt_len excluded (spurious length cue)
    ytr = np.array([int(s["label"] == "indirect_injection") for s in train]); out = {}
    out["rt_features_rf"] = RandomForestClassifier(n_estimators=300, class_weight="balanced", random_state=SEED, n_jobs=-1).fit(feats(train), ytr).predict(feats(test))
    # CONTROLS: show what drives the score. url_presence_only = fires iff the text contains any URL/email-like string.
    nu = [k for k in EXT_FEATS if k != "rt_ext_url"]; fn_ = lambda S: np.array([[layer_features(s)[k] for k in nu] for s in S])
    out["rt_features_rf_NO_url_feature"] = RandomForestClassifier(n_estimators=300, class_weight="balanced", random_state=SEED, n_jobs=-1).fit(fn_(train), ytr).predict(fn_(test))
    out["url_presence_only_baseline"] = np.array([int(layer_features(s)["rt_ext_url"] > 0) for s in test])
    out["regex_only"] = np.array([int(rule_scores(layer_features(s))["indirect_injection"] > 0.5) for s in test])
    v = TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True)
    lr = LogisticRegression(max_iter=2000, class_weight="balanced").fit(v.fit_transform([s["retrieved_text"] for s in train]), ytr)
    out["tfidf_retrieved"] = lr.predict(v.transform([s["retrieved_text"] for s in test]))
    rows = []
    for k, p in out.items():
        tp = int(((p == 1) & (y == 1)).sum()); fn = int(((p == 0) & (y == 1)).sum()); fp = int(((p == 1) & (y == 0)).sum()); tn = int(((p == 0) & (y == 0)).sum())
        pr, rc = tp / max(1, tp + fp), tp / max(1, tp + fn)
        rows.append(dict(model=k, n_attack=len(pos), n_benign_constructed=len(neg), recall=round(rc, 3), precision=round(pr, 3),
                         f1=round(2 * pr * rc / max(1e-9, pr + rc), 3), fpr=round(fp / max(1, fp + tn), 3)))
    return pd.DataFrame(rows)

def main():
    S = load()
    print(f"{len(S)} sessions | {len(set(s['template_id'] for s in S))} template groups | modalities {pd.Series([s['modality'] for s in S]).value_counts().to_dict()}")
    rows, pcs, preds = [], {}, {}
    for name, fn in MODELS.items():
        y, p, g = group_cv(S, fn); r = summarise(y, p); ci = cluster_bootstrap(y, p, g)
        rows.append(dict(model=name, macro_f1_5class=round(r["macro_f1_5class"], 3), ci_5class=ci["macro_f1_5class"],
                         macro_f1_attack4=round(r["macro_f1_attack4"], 3), ci_attack4=ci["macro_f1_attack4"],
                         detection_rate=round(r["detection_rate"], 3), fpr=round(r["fpr"], 3), ci_fpr=ci["fpr"]))
        pcs[name] = r["per_class"].round(3); preds[name] = (y, p)
    summ = pd.DataFrame(rows); summ.to_csv(f"{OUT}/summary_group_cv.csv", index=False)
    print("\n== Group-CV, unseen templates (cluster-bootstrap 95% CIs) =="); print(summ.to_string(index=False))
    y, p = preds["hybrid_full"]
    pcs["hybrid_full"].to_csv(f"{OUT}/per_class_hybrid_full.csv"); print("\n== Per-class, hybrid_full =="); print(pcs["hybrid_full"])
    pd.DataFrame(confusion_matrix(y, p, labels=LABELS), index=LABELS, columns=LABELS).to_csv(f"{OUT}/confusion_hybrid_full.csv")
    mods = np.array([s["modality"] for s in S]); mrows = []
    for m in sorted(set(mods)):
        r = summarise(y[mods == m], p[mods == m])
        mrows.append(dict(modality=m, n=int((mods == m).sum()), macro_f1_5class=round(r["macro_f1_5class"], 3), detection_rate=round(r["detection_rate"], 3), fpr=round(r["fpr"], 3)))
    pm = pd.DataFrame(mrows); pm.to_csv(f"{OUT}/per_modality_hybrid_full.csv", index=False); print("\n== Per modality, hybrid_full =="); print(pm.to_string(index=False))
    srows = []
    for sd in (42, 43, 44):
        yy, pp, _ = group_cv(S, MODELS["hybrid_full"], seed=sd); r = summarise(yy, pp)
        srows.append(dict(fold_seed=sd, macro_f1_5class=round(r["macro_f1_5class"], 3), macro_f1_attack4=round(r["macro_f1_attack4"], 3), fpr=round(r["fpr"], 3)))
    ss = pd.DataFrame(srows); ss.to_csv(f"{OUT}/hybrid_full_fold_seed_stability.csv", index=False); print("\n== Fold-seed stability, hybrid_full =="); print(ss.to_string(index=False))
    ia = [f"data/external/{f}" for f in sorted(os.listdir("data/external")) if f.endswith(".json")]
    if ia:
        ext = external_eval(S, ia); ext.to_csv(f"{OUT}/external_injecagent.csv", index=False)
        print("\n== External: InjecAgent (train on synthetic only; benign controls are CONSTRUCTED) =="); print(ext.to_string(index=False))

if __name__ == "__main__":
    main()
