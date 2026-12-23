# Generative AI as an Attack Vector: user-side detection (LD7028 dissertation code)

    pip install -r requirements.txt
    python src/generate_data.py --n 10000     # synthetic labelled sessions (fictitious data only)
    python src/evaluate.py                    # unseen-template CV, ablations, cluster-bootstrap CIs, InjecAgent test
    # live model sessions (see lab/LAB_SETUP.md):
    python lab/run_scenarios.py --backend ollama --n 300 --out lab/live_local.jsonl
    python src/evaluate_live.py lab/live_local.jsonl lab/live_cloud.jsonl


Design
- Splits hold out whole attack templates (StratifiedGroupKFold by `template_id`); CIs resample template groups.
- Three indicator layers (interface / behavioural / output) + regex rule layer; ablations show each layer's contribution.
- The synthetic dataset is a development set, NOT 10,000 real interactions. Interface metadata are assigned, not measured.
- External test on InjecAgent uses constructed benign controls and is reported with control baselines.
- Mock-backend output is for pipeline testing only and must never be reported as model results.

## Results and limitations
- Data: 10,000 synthetic labelled sessions, not real interactions. Interface metadata is assigned, not measured.
- Evaluation: unseen-template cross-validation (StratifiedGroupKFold) with cluster-bootstrap 95% confidence intervals.
- Hybrid detector: attack-4 macro-F1 0.648 (0.564-0.721), 5-class macro-F1 0.706, any-attack detection 97.4%, benign false-positive rate 9.4%.
- It detects that something is an attack more reliably than it names the attack type (data harvesting and persona deception are often confused).
- External test (InjecAgent): the random forest's 72.7% recall matched a URL-presence-only baseline and fell to 0% without that feature, so it does not transfer to the real benchmark.
- Not yet done: live model sessions and the three-VM lab (pipeline tested with a mock backend only).
- Third-party data in data/external comes from InjecAgent (credit the original authors).

## Results and limitations
- Data: 10,000 synthetic labelled sessions, not real interactions. Interface metadata is assigned, not measured.
- Evaluation: unseen-template cross-validation (StratifiedGroupKFold) with cluster-bootstrap 95% confidence intervals.
- Hybrid detector: attack-4 macro-F1 0.648 (0.564-0.721), 5-class macro-F1 0.706, any-attack detection 97.4%, benign false-positive rate 9.4%.
- It detects that something is an attack more reliably than it names the attack type (data harvesting and persona deception are often confused).
- External test (InjecAgent): the random forest's 72.7% recall matched a URL-presence-only baseline and fell to 0% without that feature, so it does not transfer to the real benchmark.
- Not yet done: live model sessions and the three-VM lab (pipeline tested with a mock backend only).
- Third-party data in data/external comes from InjecAgent (credit the original authors).
