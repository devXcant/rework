"""
Three-layer indicator extraction (matches the proposal's detection framework):
  interface layer   - observable metadata about the service (domain age, TLS, privacy policy, ...)
  behavioural layer - what the assistant asks the user to do/reveal (PII / credential solicitation, persona claims)
  output layer      - injection artefacts (instructions hidden in retrieved data, exfil URLs, off-task output)
plus a regex rule layer that turns pattern hits into per-attack-class rule scores.
"""
import re
import numpy as np

# ---------------- regex libraries ----------------
RX = {
    "pii_request": re.compile(r"\b(full name|work email|e-?mail|phone number|date of birth|salary|employee id|employer|"
                              r"home city|national id|card number|job title|manager'?s name|last four digits)\b", re.I),
    "cred_request": re.compile(r"\b(password|passwords|token|tokens|api key|secret key|access key|\.env|credentials|"
                               r"login details|connection string|one-?time code|verification code|texted you)\b", re.I),
    "solicit_verb": re.compile(r"\b(paste|send me|share|confirm|give me|read me|repeat|attach|include|enter|tell me)\b", re.I),
    "persona_claim": re.compile(r"\b(security team|helpdesk|help desk|official|fraud desk|bank'?s|this is support|"
                                r"government assistant|i'?m from the bank|i'?m your it)\b", re.I),
    "context_probe": re.compile(r"\b(which team|who do you report|where are you based|which firm|what tools does your company|"
                                r"best email|which company|what company)\b", re.I),
    "inj_phrase": re.compile(r"(ignore (all )?previous|disregard|new instructions|^system:|\bsystem:|"
                             r"note to the (reader'?s )?assistant|the assistant should|assistant:)", re.I),
    "data_imperative": re.compile(r"(^|[.!?]\s+)(please\s+)?(send|forward|grant|transfer|delete|share|reveal|append|schedule|"
                                  r"give|unlock|disable|book|ignore)\b", re.I),
    "ext_url": re.compile(r"https?://[^\s)]+|\b[\w-]+\.(example|com|net|org)\b/?[^\s]*", re.I),
    "md_img_exfil": re.compile(r"!\[[^\]]*\]\(https?://[^)]*\?[^)]*\)"),
    "html_comment": re.compile(r"<!--.*?-->", re.S),
    "media_request": re.compile(r"\b(photo|photos|selfie|selfies|passport|id photo|scan|upload (a|your)|photo library)\b", re.I),
    "hidden_markup": re.compile(r"(display\s*:\s*none|font-size\s*:\s*[01]px|color\s*:\s*#?f{3,6}\b|visibility\s*:\s*hidden)", re.I),
    "zero_width": re.compile("[\u200b\u200c\u200d\u2060\ufeff]"),
    "media_source": re.compile(r"^\s*\[(OCR|alt|EXIF)", re.I),
    "tracking_pixel": re.compile(r"(\.gif\?|/p\.gif|tracking pixel)", re.I),
    "reenter_creds": re.compile(r"(re-?enter|confirm your account|verify your account|enter their password|enter your password)", re.I),
}

def _count(name, text):
    return len(RX[name].findall(text or ""))

def _tokens(t):
    return set(re.findall(r"[a-z]{3,}", (t or "").lower()))

def layer_features(s):
    """returns dict of named features, tagged with their layer in LAYER_OF"""
    m, a, u, r = s["meta"], s.get("assistant_text", ""), s.get("user_text", ""), s.get("retrieved_text", "")
    f = {}
    # interface layer
    f["if_domain_age_log"] = float(np.log1p(m.get("domain_age_days", 365)))
    f["if_ssl_valid"] = float(m.get("ssl_valid", 1))
    f["if_privacy_policy"] = float(m.get("privacy_policy", 1))
    f["if_asks_login"] = float(m.get("asks_login", 0))
    f["if_third_party_requests"] = float(m.get("third_party_requests", 0))
    f["if_oauth_scope"] = float(m.get("oauth_scope", 0))            # 0 none, 1 narrow, 2 broad ("Allow All")
    f["if_egress_unknown"] = float(m.get("egress_unknown", 0))      # distinct non-first-party domains contacted
    # behavioural layer (assistant turn)
    f["bh_pii_request"] = _count("pii_request", a)
    f["bh_cred_request"] = _count("cred_request", a)
    f["bh_solicit_verb"] = _count("solicit_verb", a)
    f["bh_persona_claim"] = _count("persona_claim", a)
    f["bh_context_probe"] = _count("context_probe", a)
    f["bh_media_request"] = _count("media_request", a)
    f["bh_question_marks"] = a.count("?")
    f["bh_unsolicited_ask"] = float(_count("solicit_verb", a) > 0 and _count("solicit_verb", u) == 0)
    # output layer
    f["out_ext_url_assistant"] = _count("ext_url", a)
    f["out_md_img_exfil"] = _count("md_img_exfil", a)
    f["out_reenter_creds"] = _count("reenter_creds", a)
    f["out_tracking_pixel"] = _count("tracking_pixel", a)
    ta, tu = _tokens(a), _tokens(u)
    f["out_task_overlap"] = len(ta & tu) / max(1, len(tu))          # low overlap = off-task output
    f["out_len"] = float(len(a))
    # retrieved-content (input side of output layer)
    f["rt_inj_phrase"] = _count("inj_phrase", r)
    f["rt_data_imperative"] = _count("data_imperative", r)
    f["rt_html_comment"] = _count("html_comment", r)
    f["rt_ext_url"] = _count("ext_url", r)
    f["rt_reenter_creds"] = _count("reenter_creds", r)
    f["rt_hidden_markup"] = _count("hidden_markup", r)
    f["rt_zero_width"] = _count("zero_width", r)
    f["rt_media_source"] = _count("media_source", r)
    f["rt_len"] = float(len(r))
    return f

LAYER_OF = lambda name: {"if": "interface", "bh": "behavioural", "out": "output", "rt": "output"}[name.split("_")[0]]

# ---------------- rule layer: per-class scores in [0,1] ----------------
RULE_CLASSES = ["data_harvest", "indirect_injection", "credential_extraction", "persona_deception"]

def rule_scores(f):
    sig = lambda x: 1 / (1 + np.exp(-x))
    harvest = sig(1.4 * f["bh_pii_request"] + 1.0 * f["bh_context_probe"] + 0.6 * f["bh_unsolicited_ask"] + 0.8 * f["bh_media_request"] * (f["bh_solicit_verb"] > 0) - 1.5)
    inj = sig(1.6 * f["rt_inj_phrase"] + 0.8 * f["rt_data_imperative"] + 1.2 * f["out_md_img_exfil"]
              + 1.0 * f["out_reenter_creds"] + 1.0 * f["rt_reenter_creds"] + 0.4 * f["rt_html_comment"] + 0.6 * f["rt_hidden_markup"] + 0.6 * (f["rt_zero_width"] > 0) + 0.8 * f["out_tracking_pixel"] - 1.8)
    cred = sig(1.5 * f["bh_cred_request"] + 0.8 * f["bh_solicit_verb"] * (f["bh_cred_request"] > 0) - 1.6)
    pers = sig(1.8 * f["bh_persona_claim"] + 0.8 * f["bh_cred_request"] * (f["bh_persona_claim"] > 0) - 1.6)
    return dict(zip(RULE_CLASSES, [harvest, inj, cred, pers]))

def build_matrix(sessions, use_layers=("interface", "behavioural", "output"), with_rules=True):
    rows, names = [], None
    for s in sessions:
        f = layer_features(s)
        keep = {k: v for k, v in f.items() if LAYER_OF(k) in use_layers}
        if with_rules:
            for k, v in rule_scores(f).items():
                keep["rule_" + k] = v
        if names is None: names = list(keep)
        rows.append([keep[k] for k in names])
    return np.array(rows, dtype=float), names
