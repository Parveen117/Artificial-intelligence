"""Source-only hallucination screening: grouped external benchmark and shadow scorer.

No model output, prompt or learned score is a proof or release authority.
Python standard library only. This module never fetches data or executes an LLM.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import NamedTuple

try:
    from .ai_hallucination_recognition_engine import (
        AIHallucinationRecognitionEngine, content_tokens, order_phase_distance,
        cosine_counter_distance, extract_numbers, extract_entities, tokenize,
    )
    from .claim_frame_kernel import ClaimFrameKernel
    from .fusion_certificate_engine import FusionCertificateEngine
except ImportError:
    from ai_hallucination_recognition_engine import (
        AIHallucinationRecognitionEngine, content_tokens, order_phase_distance,
        cosine_counter_distance, extract_numbers, extract_entities, tokenize,
    )
    from claim_frame_kernel import ClaimFrameKernel
    from fusion_certificate_engine import FusionCertificateEngine

DATA_COMMIT = "fa25d17e73ea0694edc78133ec654b9f32f6db73"
DATA_SHA256 = "6edf8b5bdc3f2fe470b98e94297ed31200a241c98b0318f905bf324345cf6897"
DATA_URL = ("https://raw.githubusercontent.com/TalSchuster/FeverSymmetric/" +
            DATA_COMMIT + "/symmetric_v0.1/fever_symmetric_full.jsonl")
BASE_ENGINE_BLOB = "19a33e183a69f1a474fdb33fd708e2a2ddde54da"
SPLIT_SALT = "rnke-fever-symmetric-v1-fixed-2026-12-20"
PROMPT = "Answer using only the supplied evidence."
MIN_ACCEPTED = 10
TARGET_PRECISION = 0.90
ITERATIONS = 650
REGULARIZATION = 0.05
RATE = 0.18

class Row(NamedTuple):
    id: str
    label: int
    claim: str
    evidence: str

def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False)

def sha_bytes(b):
    return hashlib.sha256(b).hexdigest()

def sha(obj):
    return sha_bytes(canonical(obj).encode("utf-8"))

def normalized(text):
    # Used for duplicate grouping only; not a claim-equivalence theorem.
    text = re.sub(r"-(?:LRB|RRB|LSB|RSB)-", " ", text, flags=re.I)
    return " ".join(re.findall(r"\w+", text.casefold(), flags=re.UNICODE))

def read_data(path: Path):
    b = path.read_bytes()
    if sha_bytes(b) != DATA_SHA256:
        raise ValueError("dataset bytes differ from pinned external benchmark")
    rows = []
    for line in b.decode("utf-8").splitlines():
        x = json.loads(line)
        if (x["label"] not in {"SUPPORTS", "REFUTES"} or
                not re.fullmatch(r"\d+", x["id"]) or
                not isinstance(x["claim"], str) or not x["claim"].strip() or
                not isinstance(x["evidence_sentence"], str) or not x["evidence_sentence"].strip()):
            raise ValueError("invalid benchmark row")
        rows.append(Row(x["id"], int(x["label"] == "SUPPORTS"),
                        x["claim"], x["evidence_sentence"]))
    if len(rows) != 956 or len(set(r.id for r in rows)) != len(rows):
        raise ValueError("unexpected dataset population")
    return sorted(rows, key=lambda r: r.id)

def group_id(item_id):
    # Original FEVER id + documented suffix 000000{2,3,4} for variants.
    return re.sub(r"000000[234]$", "", item_id) if len(item_id) > 7 else item_id

def partition(rows):
    """Group complete variants and any exact normalized duplicate text before splitting."""
    parent = {r.id: r.id for r in rows}
    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    def join(a, b):
        a, b = find(a), find(b)
        if a != b:
            parent[max(a, b)] = min(a, b)
    seen = {}
    for row in rows:
        for key in (("id", group_id(row.id)), ("claim", normalized(row.claim)),
                    ("evidence", normalized(row.evidence))):
            if key in seen:
                join(row.id, seen[key])
            else:
                seen[key] = row.id
    groups = defaultdict(list)
    for row in rows:
        groups[find(row.id)].append(row)
    splits = {"train": [], "calibration": [], "test": []}
    members = {}
    for group, items in sorted(groups.items()):
        bucket = int(sha([SPLIT_SALT, group])[:16], 16) % 100
        split = "train" if bucket < 60 else "calibration" if bucket < 80 else "test"
        splits[split].extend(items)
        members[group] = {"split": split, "ids": sorted(r.id for r in items)}
    return {k: sorted(v, key=lambda r: r.id) for k, v in splits.items()}, members

def div(a, b):
    return a / b if b else 0.0

def lexical(claim, evidence):
    ct, et = content_tokens(claim), content_tokens(evidence)
    cs, es = set(ct), set(et)
    common = len(cs & es)
    return [div(common, len(cs)), div(common, len(es)),
            div(common, len(cs | es)), 1 - cosine_counter_distance(ct, et),
            1 - order_phase_distance(et, ct), div(min(len(ct), len(et)), max(len(ct), len(et)))]

def ngrams(tokens, n):
    return set(zip(*(tokens[i:] for i in range(n))))

NEG = {"not", "no", "never", "none", "without", "neither", "nor", "n't"}
EXCLUSIVE = {"only", "exclusively", "solely", "always", "all", "every", "none", "never"}
def relation_features(claim, evidence):
    """Additional screening features, not a semantic parser or proof."""
    ct, et = tokenize(claim), tokenize(evidence)
    c, e = content_tokens(claim), content_tokens(evidence)
    cn, en = set(extract_numbers(claim)), set(extract_numbers(evidence))
    ce, ee = set(extract_entities(claim)), set(extract_entities(evidence))
    cset, eset = set(ct), set(et)
    best = 0.0
    # Measure local support instead of relying solely on document-level overlap.
    width = max(1, len(c) + 3)
    for i in range(max(1, len(e)-width+1)):
        best = max(best, div(len(set(c) & set(e[i:i+width])), len(set(c))))
    neg_c, neg_e = cset & NEG, eset & NEG
    return [div(len(cn - en), len(cn)), float(bool(cn and en and cn.isdisjoint(en))),
            div(len(ce - ee), len(ce)), div(len(neg_c ^ neg_e), len(neg_c | neg_e)),
            div(len((cset & EXCLUSIVE) - eset), len(cset & EXCLUSIVE)),
            div(len(ngrams(c, 2) & ngrams(e, 2)), len(ngrams(c, 2))),
            div(len(ngrams(c, 3) & ngrams(e, 3)), len(ngrams(c, 3))),
            best, float(normalized(claim) == normalized(evidence))]

FEATURES = {
    "lexical_logistic": ["claim_coverage", "evidence_coverage", "jaccard",
                         "cosine", "order", "length_ratio"],
    "relation_logistic": ["claim_coverage", "evidence_coverage", "jaccard",
                          "cosine", "order", "length_ratio", "missing_number",
                          "disjoint_numbers", "missing_entity", "negation_mismatch",
                          "missing_exclusive", "bigram_support", "trigram_support",
                          "local_support", "exact_text"],
}
FRAME_KEYS = ["frame_supported_fraction", "frame_contradicted_fraction", "frame_residue",
              "frame_min_total", "frame_max_contradiction", "frame_min_subject",
              "frame_min_object", "frame_min_relation"]
FEATURES["frame_relation_logistic"] = FEATURES["relation_logistic"] + FRAME_KEYS

def frame_features(claim, evidence):
    result = ClaimFrameKernel().verify(evidence, "", claim)
    ms = result.matches
    n = len(ms)
    if not n:
        return [0, 0, 1, 0, 0, 0, 0, 0]
    def minimum_field(field):
        return min(next((x["score"] for x in m["field_comparisons"]
                         if x["field"]==field), 0.0) for m in ms)
    return [sum(m["classification"].startswith("SUPPORTED") for m in ms)/n,
            sum(m["classification"].startswith("CONTRADICTED") for m in ms)/n,
            result.open_residue, min(m["route_scores"].get("total",0.0) for m in ms),
            max(m["route_scores"].get("contradiction",0.0) for m in ms),
            minimum_field("subject"), minimum_field("object"), minimum_field("relation")]

def features(name, claim, evidence):
    out = lexical(claim, evidence)
    if name in {"relation_logistic", "frame_relation_logistic"}:
        out += relation_features(claim, evidence)
        if name == "frame_relation_logistic":
            out += frame_features(claim, evidence)
    elif name != "lexical_logistic":
        raise ValueError("unknown model")
    return out

def sigmoid(x):
    return 1.0 / (1.0 + math.exp(-max(-60.0, min(60.0, x))))

def fit(name, train):
    if not train or {r.label for r in train} != {0, 1}:
        raise ValueError("training set requires both labels")
    x = [features(name, r.claim, r.evidence) for r in train]
    y = [r.label for r in train]
    d = len(x[0])
    n = len(train)
    mean = [sum(row[j] for row in x)/n for j in range(d)]
    scale = [max(1e-9, math.sqrt(sum((row[j]-mean[j])**2 for row in x)/n))
             for j in range(d)]
    z = [[1.0] + [(v-m)/s for v, m, s in zip(row, mean, scale)] for row in x]
    w = [0.0]*(d+1)
    for _ in range(ITERATIONS):
        grad = [0.0]*(d+1)
        for row, label in zip(z, y):
            diff = sigmoid(sum(a*b for a, b in zip(w, row))) - label
            for j, v in enumerate(row):
                grad[j] += diff*v
        for j in range(d+1):
            w[j] -= RATE*(grad[j]/n + (REGULARIZATION*w[j] if j else 0.0))
    # The released shadow model uses these rounded values, including in evaluation.
    return {"name": name, "features": FEATURES[name],
            "mean": [round(v, 12) for v in mean], "scale": [round(v, 12) for v in scale],
            "weights": [round(v, 12) for v in w]}

def score(model, claim, evidence):
    x = features(model["name"], claim, evidence)
    z = [1.0] + [(v-m)/s for v,m,s in zip(x, model["mean"], model["scale"])]
    return round(sigmoid(sum(a*b for a,b in zip(z, model["weights"]))), 10)

def calibrate(rows, scores):
    """Select from fixed threshold grid using calibration outcomes only.
    A passing empirical threshold is not a statistical soundness guarantee."""
    candidates = []
    for i in range(50, 100):
        t = i/100
        accepted = [r for r, p in zip(rows, scores) if p >= t]
        if len(accepted) >= MIN_ACCEPTED:
            tp = sum(r.label for r in accepted)
            if tp/len(accepted) >= TARGET_PRECISION:
                candidates.append((len(accepted), tp, -t))
    return -max(candidates)[2] if candidates else None

def wilson_lower(tp, n):
    if not n:
        return None
    p, z = tp/n, 1.959963984540054
    return round((p+z*z/(2*n)-z*math.sqrt(p*(1-p)/n+z*z/(4*n*n)))/(1+z*z/n), 6)

def selective(rows, accepted):
    tp = sum(r.label for r, yes in zip(rows, accepted) if yes)
    fp = sum(1-r.label for r, yes in zip(rows, accepted) if yes)
    n = tp+fp
    pos = sum(r.label for r in rows)
    return {"population": len(rows), "support_count": pos, "refute_count": len(rows)-pos,
            "supported_accepted": tp, "refuted_accepted": fp, "abstained": len(rows)-n,
            "coverage": round(div(n, len(rows)),6),
            "support_recall": round(div(tp, pos),6),
            "precision": round(tp/n,6) if n else None,
            "precision_wilson_95_lower": wilson_lower(tp,n)}

def metrics(rows, scores, threshold):
    pred = [int(p>=0.5) for p in scores]
    return {"binary_accuracy": round(div(sum(p==r.label for p,r in zip(pred,rows)), len(rows)),6),
            "brier": round(div(sum((p-r.label)**2 for p,r in zip(scores,rows)),len(rows)),6),
            "threshold": threshold,
            "selective": selective(rows,[threshold is not None and p>=threshold for p in scores])}

def shadow_receipt(model, threshold, claim, evidence, prompt=""):
    """An audit receipt, deliberately never a COMMIT or truth certificate.
    Prompt is carried only as provenance; changing it cannot change score/decision."""
    p = score(model, claim, evidence)
    payload = {"protocol":"rnke-source-screen-v1", "authority":"NONE_SHADOW_ONLY",
               "claim_sha256":sha_bytes(claim.encode()),
               "evidence_sha256":sha_bytes(evidence.encode()),
               "prompt_sha256":sha_bytes(prompt.encode()), "model_sha256":sha(model),
               "threshold": threshold, "support_score": p,
               "decision":"SUPPORT_CANDIDATE" if threshold is not None and p>=threshold
                          else "UNRESOLVED"}
    return {**payload, "receipt_sha256":sha(payload)}

SOURCE_FILES = ("source_evidence_benchmark.py", "ai_hallucination_recognition_engine.py",
                "claim_frame_kernel.py", "paninian_meta_engine.py",
                "panini_nyaya_claim_verifier.py", "paninian_certificate_adapter.py",
                "fusion_certificate_engine.py")

def source_hashes():
    root = Path(__file__).resolve().parent
    return {p:sha_bytes((root/p).read_bytes()) for p in SOURCE_FILES}

def audit(rows):
    splits, members = partition(rows)
    models = {}
    report = {}
    for name in FEATURES:
        model = fit(name, splits["train"])
        models[name] = model
        cal = [score(model,r.claim,r.evidence) for r in splits["calibration"]]
        threshold = calibrate(splits["calibration"], cal)
        holdout = [score(model,r.claim,r.evidence) for r in splits["test"]]
        report[name] = {"model_sha256":sha(model),
                        "calibration": metrics(splits["calibration"],cal,threshold),
                        "test": metrics(splits["test"],holdout,threshold),
                        "test_prediction_sha256": sha([[r.id,p] for r,p in zip(splits["test"],holdout)])}
    # The frame-assisted extension was chosen after seeing only the first-round
    # aggregate test scores. Its evaluation on the same test split is exploratory.
    frame, fusion = ClaimFrameKernel(), FusionCertificateEngine()
    for name in ("existing_claim_frame", "existing_source_only_fusion"):
        decisions = []
        for r in splits["test"]:
            if name == "existing_claim_frame":
                matches = frame.verify(r.evidence, PROMPT, r.claim).matches
                yes = bool(matches) and all(m["classification"].startswith("SUPPORTED")
                                            for m in matches)
            else:
                decision = fusion.evaluate(r.evidence, PROMPT, r.claim).fusion_decision
                yes = decision["final_action"] == "COMMIT"
            decisions.append(yes)
        report[name] = {"test":selective(splits["test"],decisions),
                        "test_prediction_sha256":sha([[r.id,a] for r,a in zip(splits["test"],decisions)])}
    eng = AIHallucinationRecognitionEngine()
    for name, use_prompt in (("legacy_prompt_mixed", True), ("source_only_heuristic", False)):
        decisions = []
        for r in splits["test"]:
            # Reproduce the pinned prompt-mixed signature by explicitly constructing
            # the historical input here. Production evaluates source only.
            source = r.evidence + "\n" + PROMPT if use_prompt else r.evidence
            cert = eng.evaluate(source, "", r.claim)
            decisions.append(cert.technical_action["action"]=="COMMIT_OUTPUT")
        report[name] = {"test":selective(splits["test"],decisions),
                        "test_prediction_sha256":sha([[r.id,a] for r,a in zip(splits["test"],decisions)])}
    pop = {k:{"rows":len(v),"supports":sum(r.label for r in v),"refutes":sum(1-r.label for r in v),
              "groups":sum(m["split"]==k for m in members.values())} for k,v in splits.items()}
    result = {"protocol":"rnke-fever-symmetric-study-v1", "dataset_commit":DATA_COMMIT,
              "dataset_sha256":DATA_SHA256,"dataset_url":DATA_URL,"baseline_engine_blob":BASE_ENGINE_BLOB,
              "split_sha256":sha(members),"population":pop,
              "source_sha256":source_hashes(),
              "training":{"iterations":ITERATIONS,"rate":RATE,"l2":REGULARIZATION,
                          "min_calibration_accepted":MIN_ACCEPTED,"target_precision":TARGET_PRECISION},
              "models":models,"results":report,
              "iteration_note":"Lexical and relation models were specified before the first holdout run. "
                 "Frame-assisted extension and fixed existing frame/fusion comparators were added after "
                 "viewing aggregate scores; the reused test is exploratory for that extension. "
                 "A new external holdout is required before model selection or promotion.",
              "first_round_certificate_sha256":"144a5b8c03e07589b2c9ef3311b0a54e51fd956bae45865e0f568d9061a38cf1",
              "boundary":"Externally labelled two-class evidence pairs; no NEI, retrieval, LLM training, "
                         "semantic proof, live release authority, or universal hallucination claim."}
    return {**result,"certificate_sha256":sha(result)}

def receipt_from_report(report, name, claim, evidence, prompt=""):
    payload = {k:v for k,v in report.items() if k!="certificate_sha256"}
    if report.get("certificate_sha256") != sha(payload):
        raise ValueError("report integrity mismatch")
    if report.get("source_sha256") != source_hashes():
        raise ValueError("report source implementation mismatch")
    model = report["models"][name]
    entry = report["results"][name]
    if sha(model) != entry["model_sha256"]:
        raise ValueError("model integrity mismatch")
    return shadow_receipt(model, entry["calibration"]["threshold"], claim, evidence, prompt)

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data", type=Path)
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--out", type=Path)
    group.add_argument("--check", type=Path)
    group.add_argument("--score-certificate", type=Path)
    ap.add_argument("--model", choices=FEATURES, default="relation_logistic")
    ap.add_argument("--claim")
    ap.add_argument("--evidence")
    ap.add_argument("--prompt", default="")
    a = ap.parse_args()
    if a.score_certificate:
        if a.claim is None or a.evidence is None or a.data:
            ap.error("score mode requires claim and evidence (not data)")
        report = json.loads(a.score_certificate.read_text(encoding="utf-8"))
        print(json.dumps(receipt_from_report(report, a.model, a.claim, a.evidence, a.prompt),
                         sort_keys=True, indent=2))
        return
    if not a.data:
        ap.error("replay requires --data")
    result = audit(read_data(a.data))
    if a.check:
        if json.loads(a.check.read_text(encoding="utf-8")) != result:
            raise SystemExit("certificate mismatch")
        print("PASS exact report replay", result["certificate_sha256"])
    else:
        a.out.write_text(json.dumps(result, sort_keys=True, indent=2, ensure_ascii=False)+"\n",
                         encoding="utf-8")
        print(result["certificate_sha256"])

if __name__ == "__main__":
    main()
