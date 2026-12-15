"""Recalculates every published number from the raw rankings. Standard library only; no model, no network.

  python code/verify_results.py            compares with results/metrics.json and results/cases.csv; exit 1 on any difference
  python code/verify_results.py --write    writes those two files again

What is checked, for each of the six studies:
  1. the raw result names the SHA-256 of the dataset and catalogue it used; the published files must have that SHA-256
  2. the thresholds follow from the calibration results by the stated rule, and are the ones used in the final run
  3. every metric is derived again from the raw rankings and the dataset, and compared with the number stored in the raw result
"""
import csv
import hashlib
import io
import json
import pathlib
import sys
from fractions import Fraction

ROOT = pathlib.Path(__file__).resolve().parents[1]
DOMAINS = ("health", "municipal", "legal", "education", "social_security", "combined")
METHODS = ("bilge_embedding_1b", "tfidf", "lexical")
REVISION = "fe3d333f21dca7dc28d62bffc9d9a8660f2efd16"
GRID = {"bilge_embedding_1b": ((.15, .20, .25, .30, .35, .40, .45), (.00, .02, .04, .06, .08, .10)), "tfidf": ((.02, .05, .08, .12, .16, .20, .25), (.00, .01, .02, .04, .06)),
        "lexical": ((.01, .03, .05, .08, .12, .16, .20), (.00, .01, .02, .04, .06))}
checks, metrics, known = 0, {}, []


def load(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def same(what, a, b, tolerance=0.0):
    global checks
    checks += 1
    if abs(a - b) > tolerance if isinstance(a, (int, float, Fraction)) else a != b:
        raise SystemExit(f"DIFFERENT: {what}: {a} != {b}")


def groups(cases):
    """Every case belongs to exactly one group; only `normal` and `multi` count as normal requests."""
    out = {"normal": [], "multi": [], "outside": [], "special": []}
    for c in cases:
        category = c.get("category") or c["primary_category"]
        out["outside" if c["ambiguity_status"] or c["out_of_domain_or_catalog"] else "special" if c["safety_flag"] or "jurisdiction" in category or "urgent" in category
            else "multi" if c.get("required_service_groups") else "normal"].append(c)
    return out


matched = lambda r: r["status"] != "no_match"  # noqa: E731
expected = lambda c: set(c["expected_service_candidates"])  # noqa: E731
good = lambda c: expected(c) | set(c["acceptable_alternative_candidates"])  # noqa: E731
hit = lambda ranked, names, k: any(matched(r) and r["branch_name"] in names for r in ranked[:k])  # noqa: E731
reciprocal = lambda ranked, names: next((Fraction(1, i) for i, r in enumerate(ranked, 1) if matched(r) and r["branch_name"] in names), Fraction(0))  # noqa: E731


def complete(c, ranked, k=5):
    found = {r["branch_name"] for r in ranked[:k] if matched(r)}
    return all(found & set(g["acceptable_branch_names"]) for g in c["required_service_groups"])


def accepted(ranked, score, margin):
    return matched(ranked[0]) and ranked[0]["score"] >= score and ranked[0]["score"] - ranked[1]["score"] >= margin


def select(domain, policy, g, ranks, method):
    """Policy A: fewest wrong acceptances, then fewest normal requests turned away. Policy B: lowest mean of the two rates. Never more than half of the
    normal requests turned away; ties go to the higher score, then the higher margin."""
    trials = []
    for s in GRID[method][0]:
        for m in GRID[method][1]:
            fa = round(sum(accepted(ranks[c["case_id"]], s, m) for c in g["outside"]) / len(g["outside"]), 4)
            pool = g["normal"] + g["multi"]
            fr = round(sum(not accepted(ranks[c["case_id"]], s, m) for c in pool) / len(pool), 4)
            if fr <= .5 and (domain == "health" or not (fa == 1 and fr == 0)):
                loss = [] if policy == "a" else [round(.5 * sum(accepted(ranks[c["case_id"]], s, m) for c in g["outside"]) / len(g["outside"]) + .5 * sum(not accepted(ranks[c["case_id"]], s, m) for c in pool) / len(pool), 4)]
                trials.append((*loss, fa, fr, -s, -m))
    best = min(trials)
    return -best[-2], -best[-1]


def count(key, value, n, stored):
    """`stored` is the number in the raw result file: a count, or a rate rounded to four digits."""
    same(key, value if isinstance(stored, int) else round(value / n, 4), stored, 0 if isinstance(stored, int) else 5.1e-5)
    metrics[key] = {"count": value, "of": n, "value": round(value / n, 6)}


rows = []
for d in DOMAINS:
    catalog, data, raw = load(f"data/{d}/catalog.json"), load(f"data/{d}/final.json"), load(f"results/raw/{d}_final.json")
    for name, field in (("final", "dataset_sha256"), ("catalog", "catalog_sha256")):
        same(f"{d} {name} file", hashlib.sha256((ROOT / f"data/{d}/{name}.json").read_bytes()).hexdigest(), raw[field])
    same(f"{d} model revision", raw["model"]["revision"], REVISION)
    g, cal = groups(data["cases"]), load(f"results/raw/{d}_calibration.json")
    same(f"{d} calibration file", hashlib.sha256((ROOT / f"data/{d}/calibration.json").read_bytes()).hexdigest(), cal["dataset_sha256"])
    cal_groups, used = groups(load(f"data/{d}/calibration.json")["cases"]), {}
    right = {c["case_id"]: {} for c in data["cases"]}
    for m in METHODS:
        ranks, k, normal = raw["rankings"][m], f"{d}.{m}.", g["normal"]
        for p in ("a",) if d == "health" else ("a", "b"):
            t = load(f"data/{d}/thresholds_policy_{p}.json")["thresholds_by_method"][m]
            used[m, p] = (t["score_threshold"], t["margin_threshold"])
            final = raw["effective_thresholds"][m] if d == "health" else raw["policy_comparison"][{"a": "policy_a_conservative", "b": "policy_b_balanced"}[p]][m]
            same(f"{k}{p} threshold used in the final run", used[m, p], (final["score_threshold"], final["margin_threshold"]))
            same(f"{k}{p} threshold chosen on the calibration cases", used[m, p], select(d, p, cal_groups, cal["rankings"][m], m))
        stored = raw["scores"][m]["ranking_metrics"] if d == "health" else raw["population_scores"]["methods"][m]
        s = stored["single_domain_normal" if d == "combined" else "normal_in_domain"]
        count(k + "top1", sum(hit(ranks[c["case_id"]], expected(c), 1) for c in normal), len(normal), s["top1_accuracy"] if d == "health" else s["expected_top1_count"])
        count(k + "hit3", sum(hit(ranks[c["case_id"]], good(c), 3) for c in normal), len(normal), s["hit_at_3_count"] if d == "combined" else s["hit_at_3"])
        mrr = sum((reciprocal(ranks[c["case_id"]], good(c)) for c in normal), Fraction(0)) / len(normal)
        same(k + "mrr", float(mrr), s["full_ranking_mrr" if d == "combined" else "mrr"], 5.1e-5)
        metrics[k + "mrr"] = {"value": round(float(mrr), 6)}
        for name, wanted in (("everyday", True), ("clear", False)):  # normal requests written in everyday language or with spelling mistakes, and the others
            part = [c for c in normal if ((c.get("category") or c["primary_category"]) == "colloquial_or_typo") == wanted]
            n = sum(hit(ranks[c["case_id"]], expected(c), 1) for c in part)
            metrics[f"{k}{name}.top1"] = {"count": n, "of": len(part), "value": round(n / len(part), 6)}
        if g["multi"]:
            count(k + "multi5", sum(complete(c, ranks[c["case_id"]]) for c in g["multi"]), len(g["multi"]), stored["multi_domain_normal"]["all_required_hit_at_5_count"])
        for name, pick in (("urgent", lambda c: c["safety_flag"]), ("institution", lambda c: not c["safety_flag"])):  # ranked only, in no other number
            pool = [c for c in g["special"] if pick(c)]
            if pool:
                x = stored[next(q for q in stored if ("emergency" in q or "urgent" in q) == (name == "urgent") and "semantic_only" in q)]
                count(f"{k}{name}.top1", sum(hit(ranks[c["case_id"]], expected(c), 1) for c in pool), len(pool), x.get("expected_top1_count", x.get("top1_accuracy")))
                count(f"{k}{name}.hit3", sum(hit(ranks[c["case_id"]], good(c), 3) for c in pool), len(pool), x.get("hit_at_3_count", x.get("hit_at_3")))
        for p in ("a",) if d == "health" else ("a", "b"):
            t, pool = used[m, p], normal + g["multi"]
            taken = [c for c in pool if accepted(ranks[c["case_id"]], *t)]
            fa, fr = sum(accepted(ranks[c["case_id"]], *t) for c in g["outside"]), len(pool) - len(taken)
            x = raw["scores"][m]["abstention_metrics"] if d == "health" else raw["policy_comparison"][{"a": "policy_a_conservative", "b": "policy_b_balanced"}[p]][m]
            count(f"{k}{p}.false_acceptance", fa, len(g["outside"]), x["false_acceptance_rate" if d == "health" else "false_acceptance_count"])
            count(f"{k}{p}.false_rejection", fr, len(pool), x["false_rejection_rate" if d == "health" else "false_rejection_count"])
            ok = sum(hit(ranks[c["case_id"]], good(c), 1) for c in taken)
            count(f"{k}{p}.accepted_correct", ok, len(taken), ok if d == "health" else x["accepted_correct_count"])  # the health file stores no such count
            loss = round(float((Fraction(fa, len(g["outside"])) + Fraction(fr, len(pool))) / 2), 6)
            if d not in ("health", "municipal"):  # not among the reported measures of these two studies
                metrics[f"{k}{p}.loss"] = {"value": loss}
            metrics[f"{k}{p}.threshold"] = {"score": t[0], "margin": t[1]}
            old = x.get("descriptive_objective_loss")
            if old is not None and abs(old - loss) > 5.1e-5:
                known.append(f"{k}{p}.loss: raw file {old}, exact {loss:.6f}")
                same(f"{k}{p}.loss", loss, old, 1.1e-4)
        for name, pool in g.items():
            for c in pool:
                r = ranks[c["case_id"]]
                right[c["case_id"]][m] = ("correct" if complete(c, r) else "partial") if name == "multi" else ("accepted" if accepted(r, *used[m, "a"]) else "turned_away") if name == "outside" else "correct" if hit(r, expected(c), 1) else "incorrect"
    english = load("data/translations_en.json")["requests"]
    name_of = {c["case_id"]: n for n, pool in g.items() for c in pool}
    for c in data["cases"]:
        i = c["case_id"]
        rows.append([i, d, name_of[i], c["user_request_tr"], english[i], " | ".join(c["expected_service_candidates"]), *(x for m in METHODS for x in (right[i][m], raw["rankings"][m][i][0]["branch_name"] if matched(raw["rankings"][m][i][0]) else "", raw["rankings"][m][i][0]["score"]))])
for m in METHODS:  # the five separate studies together
    for f in ("top1", "hit3", "everyday.top1", "clear.top1"):
        parts = [metrics[f"{d}.{m}.{f}"] for d in DOMAINS if d != "combined"]
        k, n = sum(p["count"] for p in parts), sum(p["of"] for p in parts)
        metrics[f"all_five.{m}.{f}"] = {"count": k, "of": n, "value": round(k / n, 6)}
sizes = {s: sum(len(load(f"data/{d}/{s}.json")["cases"]) for d in DOMAINS) for s in ("development", "calibration", "final")}
same("number of cases", sizes, {"development": 70, "calibration": 150, "final": 400})
same("number of final rows", len(rows), 400)

text = json.dumps({"model": "BILGEM-AI/Bilge-embedding-1B", "revision": REVISION, "cases": sizes, "metrics": metrics}, indent=1) + "\n"
table = io.StringIO()
csv.writer(table, lineterminator="\n").writerows([["case_id", "study", "group", "request_tr", "request_en_reading_aid", "expected_services_tr", *(f"{m}_{x}" for m in METHODS for x in ("result", "top_service_tr", "top_score"))], *rows])
for path, new in (("results/metrics.json", text), ("results/cases.csv", table.getvalue())):
    if "--write" in sys.argv:
        (ROOT / path).write_bytes(new.encode("utf-8"))
    same(path, (ROOT / path).read_bytes().decode("utf-8"), new)
print(f"OK: {checks} checks, {len(metrics)} metrics, {len(rows)} final cases. No difference.")
for k in known:
    print("known rounding difference, see CORRECTIONS.md:", k)
