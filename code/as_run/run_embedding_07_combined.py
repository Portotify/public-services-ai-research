"""Thin combined-domain runner for Phase Embedding-07C/07D (Development & Calibration).

Reuses verified components from run_embedding_02, run_embedding_03_municipal,
baselines, and scorer without modifying accepted artifacts.
"""
from __future__ import annotations

import argparse
import datetime
import json
import pathlib
import uuid
from fractions import Fraction
from typing import Any, Callable, Mapping, Sequence

from run_embedding_02 import (
    PINNED_MODEL_ID,
    PINNED_REVISION,
    REQUIRED_METHODS,
    build_offline_bilge_ranker,
    evaluate_all_methods,
    load_and_verify_calibration_config,
    sha256_file,
    verify_manifest,
    write_evidence_exclusive,
)
from run_embedding_03_municipal import (
    JURISDICTION_CLARIFICATION_CATEGORY,
    NORMAL_CATEGORIES,
    _resolve_manifest_dataset,
    _runtime_versions,
    extract_retrieval_inputs,
)

COMBINED_GRIDS_BY_METHOD: dict[str, dict[str, list[float]]] = {
    "bilge_embedding_1b": {
        "score_thresholds": [0.15, 0.20, 0.25, 0.30, 0.35, 0.40, 0.45],
        "margin_thresholds": [0.00, 0.02, 0.04, 0.06, 0.08, 0.10],
    },
    "tfidf": {
        "score_thresholds": [0.02, 0.05, 0.08, 0.12, 0.16, 0.20, 0.25],
        "margin_thresholds": [0.00, 0.01, 0.02, 0.04, 0.06],
    },
    "lexical": {
        "score_thresholds": [0.01, 0.03, 0.05, 0.08, 0.12, 0.16, 0.20],
        "margin_thresholds": [0.00, 0.01, 0.02, 0.04, 0.06],
    },
}


def partition_combined_populations(cases: Sequence[Mapping[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Separate combined cases into single-domain, multi-domain, abstention, jurisdiction, and urgent populations."""
    single_domain: list[dict[str, Any]] = []
    multi_domain: list[dict[str, Any]] = []
    insufficient_ambiguous: list[dict[str, Any]] = []
    jurisdiction_clarification: list[dict[str, Any]] = []
    out_of_catalog: list[dict[str, Any]] = []
    urgent_sensitive: list[dict[str, Any]] = []

    for raw in cases:
        c = dict(raw)
        cat = c.get("category") or c.get("primary_category")
        if c.get("safety_flag") or cat == "urgent_or_sensitive_combined":
            urgent_sensitive.append(c)
        elif c.get("out_of_domain_or_catalog") or cat == "out_of_domain_or_catalog":
            out_of_catalog.append(c)
        elif cat == JURISDICTION_CLARIFICATION_CATEGORY:
            jurisdiction_clarification.append(c)
        elif c.get("expected_semantic_abstention") or c.get("ambiguity_status") or cat == "insufficient_or_ambiguous":
            insufficient_ambiguous.append(c)
        elif cat == "multi_domain_overlap":
            multi_domain.append(c)
        elif cat in ("clear_single_service", "colloquial_or_typo"):
            single_domain.append(c)
        else:
            raise ValueError(f"Unknown combined case category {cat!r} for {c.get('case_id')!r}")

    return {
        "single_domain_normal": single_domain,
        "multi_domain_normal": multi_domain,
        "insufficient_or_ambiguous": insufficient_ambiguous,
        "wrong_institution_or_missing_jurisdiction": jurisdiction_clarification,
        "out_of_domain_or_catalog": out_of_catalog,
        "urgent_or_sensitive_combined": urgent_sensitive,
    }


def score_single_domain_combined(
    cases: Sequence[Mapping[str, Any]],
    preds: Mapping[str, Sequence[Mapping[str, Any]]],
    branch_to_domain: Mapping[str, str],
) -> dict[str, Any]:
    """Score single-domain cases across all 50 candidates with full-ranking MRR and MRR@3."""
    if not cases:
        return {"count": 0}
    n = len(cases)
    exp_top1 = 0
    acc_top1 = 0
    dom_top1 = 0
    hit2 = 0
    hit3 = 0
    hit5 = 0
    rr_full = Fraction(0, 1)
    rr_top3 = Fraction(0, 1)
    wrong_domain_ids: list[str] = []
    correct_dom_wrong_svc_ids: list[str] = []
    failure_ids: list[str] = []
    per_domain: dict[str, dict[str, Any]] = {}

    for c in cases:
        cid = c["case_id"]
        exp = set(c.get("expected_service_candidates") or [])
        acc = set(c.get("acceptable_service_candidates") or []) | set(c.get("acceptable_alternative_candidates") or []) | exp
        req_doms = set(c.get("required_domains") or [branch_to_domain[b] for b in exp if b in branch_to_domain])
        rk = list(preds.get(cid) or [])
        top1 = rk[0] if rk else None
        top1_b = top1["branch_name"] if (top1 and top1.get("status") != "no_match") else None
        top1_dom = branch_to_domain.get(top1_b) if top1_b else None

        dom_ok = top1_dom in req_doms
        if dom_ok:
            dom_top1 += 1
        if top1_b in exp:
            exp_top1 += 1
        if top1_b in acc:
            acc_top1 += 1
        else:
            failure_ids.append(cid)
            if not dom_ok:
                wrong_domain_ids.append(cid)
            else:
                correct_dom_wrong_svc_ids.append(cid)

        rank = next(
            (i + 1 for i, item in enumerate(rk) if item.get("branch_name") in acc and item.get("status") != "no_match"),
            None,
        )
        if rank is not None:
            rr_full += Fraction(1, rank)
            if rank <= 2:
                hit2 += 1
            if rank <= 3:
                hit3 += 1
                rr_top3 += Fraction(1, rank)
            if rank <= 5:
                hit5 += 1

        for d in req_doms:
            bucket = per_domain.setdefault(d, {"count": 0, "expected_top1": 0, "domain_top1": 0, "hit_at_3": 0, "hit_at_5": 0})
            bucket["count"] += 1
            if top1_b in exp:
                bucket["expected_top1"] += 1
            if dom_ok:
                bucket["domain_top1"] += 1
            if rank is not None and rank <= 3:
                bucket["hit_at_3"] += 1
            if rank is not None and rank <= 5:
                bucket["hit_at_5"] += 1

    return {
        "count": n,
        "expected_top1_count": exp_top1,
        "expected_top1_accuracy": round(exp_top1 / n, 4),
        "expected_or_acceptable_top1_count": acc_top1,
        "expected_or_acceptable_top1_accuracy": round(acc_top1 / n, 4),
        "domain_level_top1_count": dom_top1,
        "domain_level_top1_accuracy": round(dom_top1 / n, 4),
        "service_family_top1_count": acc_top1,
        "service_family_top1_accuracy": round(acc_top1 / n, 4),
        "hit_at_2_count": hit2,
        "hit_at_2": round(hit2 / n, 4),
        "hit_at_3_count": hit3,
        "hit_at_3": round(hit3 / n, 4),
        "hit_at_5_count": hit5,
        "hit_at_5": round(hit5 / n, 4),
        "full_ranking_mrr": round(float(rr_full / n), 4),
        "full_ranking_rr_sum": str(rr_full),
        "mrr_at_3": round(float(rr_top3 / n), 4),
        "mrr_at_3_rr_sum": str(rr_top3),
        "wrong_domain_case_ids": wrong_domain_ids,
        "correct_domain_wrong_service_case_ids": correct_dom_wrong_svc_ids,
        "top1_failure_case_ids": failure_ids,
        "per_domain_breakdown": per_domain,
    }


def _evaluate_multi_at_k(
    case: Mapping[str, Any],
    rk: Sequence[Mapping[str, Any]],
    branch_to_domain: Mapping[str, str],
    k: int,
) -> dict[str, Any]:
    """Compute strict 1-to-1 group matching and required-domain coverage within Top-k."""
    topk = [item for item in rk[:k] if item.get("status") != "no_match"]
    topk_branches = [item["branch_name"] for item in topk]
    exp_acc = set(case.get("expected_service_candidates") or []) | set(case.get("acceptable_service_candidates") or []) | set(case.get("acceptable_alternative_candidates") or [])
    any_hit = any(b in exp_acc for b in topk_branches)

    groups = list(case.get("required_service_groups") or [])
    mandatory_groups = [g for g in groups if g.get("mandatory", True)]
    used_indices: set[int] = set()
    satisfied_groups: list[str] = []
    missing_groups: list[str] = []
    retrieved_relevant: list[dict[str, Any]] = []
    represented_domains: set[str] = set()

    for g in mandatory_groups:
        allowed = set(g.get("acceptable_branch_names") or [])
        matched_idx = next(
            (idx for idx, b in enumerate(topk_branches) if idx not in used_indices and b in allowed),
            None,
        )
        if matched_idx is not None:
            used_indices.add(matched_idx)
            satisfied_groups.append(g["group_id"])
            b_name = topk_branches[matched_idx]
            dom = branch_to_domain.get(b_name)
            if dom:
                represented_domains.add(dom)
            retrieved_relevant.append({
                "group_id": g["group_id"],
                "branch_name": b_name,
                "domain_id": dom,
                "rank": matched_idx + 1,
            })
        else:
            missing_groups.append(g["group_id"])

    req_domains = set(case.get("required_domains") or [])
    missing_domains = sorted(req_domains - represented_domains)
    svc_cov = (len(satisfied_groups) / len(mandatory_groups)) if mandatory_groups else 0.0
    dom_cov = (len(represented_domains & req_domains) / len(req_domains)) if req_domains else 0.0

    return {
        "any_hit": any_hit,
        "required_service_coverage": svc_cov,
        "all_required_hit": (len(missing_groups) == 0 and len(mandatory_groups) > 0),
        "required_domain_coverage": dom_cov,
        "satisfied_groups": satisfied_groups,
        "missing_groups": missing_groups,
        "retrieved_relevant": retrieved_relevant,
        "represented_domains": sorted(represented_domains & req_domains),
        "missing_domains": missing_domains,
    }


def score_multi_domain_combined(
    cases: Sequence[Mapping[str, Any]],
    preds: Mapping[str, Sequence[Mapping[str, Any]]],
    branch_to_domain: Mapping[str, str],
) -> dict[str, Any]:
    """Score multi-domain completeness at k=3 and k=5 without conflating Any-hit@k with full coverage."""
    if not cases:
        return {"count": 0}
    n = len(cases)
    exp_acc_top1 = 0
    any_h3 = 0
    any_h5 = 0
    all_req3 = 0
    all_req5 = 0
    svc_cov3_sum = 0.0
    svc_cov5_sum = 0.0
    dom_cov3_sum = 0.0
    dom_cov5_sum = 0.0
    per_case: list[dict[str, Any]] = []

    for c in cases:
        cid = c["case_id"]
        rk = list(preds.get(cid) or [])
        exp_acc = set(c.get("expected_service_candidates") or []) | set(c.get("acceptable_service_candidates") or []) | set(c.get("acceptable_alternative_candidates") or [])
        top1_b = rk[0]["branch_name"] if (rk and rk[0].get("status") != "no_match") else None
        if top1_b in exp_acc:
            exp_acc_top1 += 1

        at3 = _evaluate_multi_at_k(c, rk, branch_to_domain, 3)
        at5 = _evaluate_multi_at_k(c, rk, branch_to_domain, 5)
        if at3["any_hit"]:
            any_h3 += 1
        if at5["any_hit"]:
            any_h5 += 1
        if at3["all_required_hit"]:
            all_req3 += 1
        if at5["all_required_hit"]:
            all_req5 += 1
        svc_cov3_sum += at3["required_service_coverage"]
        svc_cov5_sum += at5["required_service_coverage"]
        dom_cov3_sum += at3["required_domain_coverage"]
        dom_cov5_sum += at5["required_domain_coverage"]

        relevant_ranks = [
            {"branch_name": item["branch_name"], "domain_id": branch_to_domain.get(item["branch_name"]), "rank": i + 1, "score": item["score"]}
            for i, item in enumerate(rk)
            if item.get("branch_name") in exp_acc and item.get("status") != "no_match"
        ]
        per_case.append({
            "case_id": cid,
            "top1_branch": top1_b,
            "top1_in_expected_or_acceptable": top1_b in exp_acc,
            "at_3": at3,
            "at_5": at5,
            "relevant_candidate_ranks": relevant_ranks,
        })

    return {
        "count": n,
        "expected_or_acceptable_top1_count": exp_acc_top1,
        "expected_or_acceptable_top1_accuracy": round(exp_acc_top1 / n, 4),
        "any_hit_at_3_count": any_h3,
        "any_hit_at_3": round(any_h3 / n, 4),
        "any_hit_at_5_count": any_h5,
        "any_hit_at_5": round(any_h5 / n, 4),
        "required_service_coverage_at_3": round(svc_cov3_sum / n, 4),
        "required_service_coverage_at_5": round(svc_cov5_sum / n, 4),
        "all_required_hit_at_3_count": all_req3,
        "all_required_hit_at_3": round(all_req3 / n, 4),
        "all_required_hit_at_5_count": all_req5,
        "all_required_hit_at_5": round(all_req5 / n, 4),
        "required_domain_coverage_at_3": round(dom_cov3_sum / n, 4),
        "required_domain_coverage_at_5": round(dom_cov5_sum / n, 4),
        "per_case": per_case,
    }


def score_combined_populations(
    cases: Sequence[Mapping[str, Any]],
    rankings_by_method: Mapping[str, Mapping[str, Sequence[Mapping[str, Any]]]],
    branch_to_domain: Mapping[str, str],
) -> dict[str, Any]:
    """Score all combined populations separately without threshold selection."""
    pops = partition_combined_populations(cases)
    out: dict[str, Any] = {
        "population_counts": {k: len(v) for k, v in pops.items()},
        "methods": {},
    }

    for method, preds in rankings_by_method.items():
        single_metrics = score_single_domain_combined(pops["single_domain_normal"], preds, branch_to_domain)
        multi_metrics = score_multi_domain_combined(pops["multi_domain_normal"], preds, branch_to_domain)
        jur_metrics = score_single_domain_combined(pops["wrong_institution_or_missing_jurisdiction"], preds, branch_to_domain)
        urg_metrics = score_single_domain_combined(pops["urgent_or_sensitive_combined"], preds, branch_to_domain)

        abstention_cases: dict[str, list[dict[str, Any]]] = {}
        for bucket in ("insufficient_or_ambiguous", "out_of_domain_or_catalog"):
            rows = []
            for c in pops[bucket]:
                rk = list(preds.get(c["case_id"]) or [])
                s1 = rk[0]["score"] if len(rk) > 0 else None
                s2 = rk[1]["score"] if len(rk) > 1 else None
                rows.append({
                    "case_id": c["case_id"],
                    "top1_branch": rk[0]["branch_name"] if rk else None,
                    "top1_domain": branch_to_domain.get(rk[0]["branch_name"]) if rk else None,
                    "top1_score": s1,
                    "margin_top1_top2": round(s1 - s2, 6) if (s1 is not None and s2 is not None) else None,
                    "top5_candidates": [
                        {"branch_name": x["branch_name"], "domain_id": branch_to_domain.get(x["branch_name"]), "score": x["score"]}
                        for x in rk[:5]
                    ],
                })
            abstention_cases[bucket] = rows

        out["methods"][method] = {
            "single_domain_normal": single_metrics,
            "multi_domain_normal": multi_metrics,
            "wrong_institution_or_missing_jurisdiction_semantic_only": jur_metrics,
            "urgent_or_sensitive_semantic_only_not_safety": urg_metrics,
            "semantic_abstention_case_scores": abstention_cases,
        }
    return out


def _evaluate_combined_grid_trial(
    normal_cases: Sequence[Mapping[str, Any]],
    abstention_cases: Sequence[Mapping[str, Any]],
    preds: Mapping[str, Sequence[Mapping[str, Any]]],
    branch_to_domain: Mapping[str, str],
    score_threshold: float,
    margin_threshold: float,
) -> dict[str, Any]:
    fa_count = 0
    for c in abstention_cases:
        rk = list(preds.get(c["case_id"]) or [])
        s1 = rk[0]["score"] if len(rk) > 0 else None
        s2 = rk[1]["score"] if len(rk) > 1 else None
        matched = (rk[0].get("status") == "matched") if rk else False
        margin = (s1 - s2) if (s1 is not None and s2 is not None) else None
        abstain = (not matched) or (s1 is None) or (s1 < score_threshold) or (margin is None) or (margin < margin_threshold)
        if not abstain:
            fa_count += 1

    fr_count = 0
    accepted_correct = 0
    wrong_service_acceptance = 0
    wrong_domain_acceptance = 0
    correct_domain_wrong_service_acceptance = 0
    for c in normal_cases:
        rk = list(preds.get(c["case_id"]) or [])
        s1 = rk[0]["score"] if len(rk) > 0 else None
        s2 = rk[1]["score"] if len(rk) > 1 else None
        matched = (rk[0].get("status") == "matched") if rk else False
        margin = (s1 - s2) if (s1 is not None and s2 is not None) else None
        abstain = (not matched) or (s1 is None) or (s1 < score_threshold) or (margin is None) or (margin < margin_threshold)
        if abstain:
            fr_count += 1
        else:
            top1_b = rk[0]["branch_name"]
            exp = set(c.get("expected_service_candidates") or [])
            acc = set(c.get("acceptable_service_candidates") or []) | set(c.get("acceptable_alternative_candidates") or []) | exp
            req_doms = set(c.get("required_domains") or [branch_to_domain[b] for b in exp if b in branch_to_domain])
            if top1_b in acc:
                accepted_correct += 1
            else:
                wrong_service_acceptance += 1
                if branch_to_domain.get(top1_b) not in req_doms:
                    wrong_domain_acceptance += 1
                else:
                    correct_domain_wrong_service_acceptance += 1

    n_norm = len(normal_cases)
    n_abst = len(abstention_cases)
    far = (fa_count / n_abst) if n_abst else 0.0
    frr = (fr_count / n_norm) if n_norm else 0.0
    accepted_norm = n_norm - fr_count
    loss = 0.5 * far + 0.5 * frr
    return {
        "score_threshold": score_threshold,
        "margin_threshold": margin_threshold,
        "false_acceptance_count": fa_count,
        "false_acceptance_rate": round(far, 4),
        "false_rejection_count": fr_count,
        "false_rejection_rate": round(frr, 4),
        "normal_coverage": round(accepted_norm / n_norm, 4) if n_norm else 0.0,
        "accepted_normal_count": accepted_norm,
        "accepted_correct_count": accepted_correct,
        "accepted_case_accuracy": round(accepted_correct / accepted_norm, 4) if accepted_norm else None,
        "wrong_service_acceptance_count": wrong_service_acceptance,
        "wrong_domain_acceptance_count": wrong_domain_acceptance,
        "correct_domain_wrong_service_acceptance_count": correct_domain_wrong_service_acceptance,
        "policy_b_loss": round(loss, 4),
        "is_trivial_all_reject": (accepted_norm == 0 and fa_count == 0),
        "is_trivial_all_accept": (fr_count == 0 and fa_count == n_abst),
    }


def select_combined_calibration_thresholds(
    cases: Sequence[Mapping[str, Any]],
    rankings_by_method: Mapping[str, Mapping[str, Sequence[Mapping[str, Any]]]],
    branch_to_domain: Mapping[str, str],
    *,
    grids_by_method: Mapping[str, Mapping[str, Sequence[float]]] | None = None,
    max_false_rejection_rate: float = 0.50,
) -> dict[str, Any]:
    """Select Policy A and Policy B thresholds on combined calibration set (30 normal / 15 abstention)."""
    pops = partition_combined_populations(cases)
    normal_cases = list(pops["single_domain_normal"]) + list(pops["multi_domain_normal"])
    multi_cases = list(pops["multi_domain_normal"])
    abstention_cases = list(pops["insufficient_or_ambiguous"]) + list(pops["out_of_domain_or_catalog"])
    grids = grids_by_method or COMBINED_GRIDS_BY_METHOD

    all_trials_by_method: dict[str, Any] = {}
    policies: dict[str, dict[str, Any]] = {"policy_a_conservative": {}, "policy_b_balanced": {}}

    for method, preds in rankings_by_method.items():
        grid = grids[method]
        trials: list[dict[str, Any]] = []
        for st in grid["score_thresholds"]:
            for mt in grid["margin_thresholds"]:
                t = _evaluate_combined_grid_trial(normal_cases, abstention_cases, preds, branch_to_domain, float(st), float(mt))
                t["eligible_under_guard"] = (t["false_rejection_rate"] <= max_false_rejection_rate) and (not t["is_trivial_all_reject"])
                trials.append(t)

        eligible = [t for t in trials if t["eligible_under_guard"]]
        all_trials_by_method[method] = {"grid_used": dict(grid), "total_trials": len(trials), "eligible_count": len(eligible), "trials": trials}

        def _accepted_multi_comp(th: Mapping[str, float] | None) -> dict[str, Any] | None:
            if th is None or not multi_cases:
                return None
            acc_multi = []
            for c in multi_cases:
                rk = list(preds.get(c["case_id"]) or [])
                s1 = rk[0]["score"] if len(rk) > 0 else None
                s2 = rk[1]["score"] if len(rk) > 1 else None
                matched = (rk[0].get("status") == "matched") if rk else False
                margin = (s1 - s2) if (s1 is not None and s2 is not None) else None
                if matched and s1 is not None and margin is not None and s1 >= th["score_threshold"] and margin >= th["margin_threshold"]:
                    acc_multi.append(c)
            return score_multi_domain_combined(acc_multi, preds, branch_to_domain) if acc_multi else {"count": 0}

        if not eligible:
            policies["policy_a_conservative"][method] = {
                "proposed_thresholds": None, "status": "INFEASIBLE", "selected_metrics": None,
                "accepted_multi_domain_completeness": None,
                "selection_rationale": f"No combination satisfied FRR <= {max_false_rejection_rate:.2f} without trivial all-reject.",
            }
            policies["policy_b_balanced"][method] = {
                "proposed_thresholds": None, "status": "INFEASIBLE", "selected_metrics": None,
                "accepted_multi_domain_completeness": None,
                "selection_rationale": f"No combination satisfied FRR <= {max_false_rejection_rate:.2f} without trivial all-reject.",
            }
            continue

        best_a = min(eligible, key=lambda t: (t["false_acceptance_rate"], t["false_rejection_rate"], -t["score_threshold"], -t["margin_threshold"]))
        best_b = min(eligible, key=lambda t: (t["policy_b_loss"], t["false_acceptance_rate"], t["false_rejection_rate"], -t["score_threshold"], -t["margin_threshold"]))

        th_a = {"score_threshold": best_a["score_threshold"], "margin_threshold": best_a["margin_threshold"]}
        th_b = {"score_threshold": best_b["score_threshold"], "margin_threshold": best_b["margin_threshold"]}
        policies["policy_a_conservative"][method] = {
            "proposed_thresholds": th_a, "status": "SELECTED", "selected_metrics": best_a,
            "accepted_multi_domain_completeness": _accepted_multi_comp(th_a),
            "selection_rationale": "Policy A: lowest semantic FAR, tie-broken by lowest FRR, then highest score_threshold and margin_threshold under FRR<=0.50.",
        }
        policies["policy_b_balanced"][method] = {
            "proposed_thresholds": th_b, "status": "SELECTED", "selected_metrics": best_b,
            "accepted_multi_domain_completeness": _accepted_multi_comp(th_b),
            "selection_rationale": "Policy B: lowest L=0.5*FAR+0.5*FRR, tie-broken by lower FAR, lower FRR, then highest score_threshold and margin_threshold under FRR<=0.50.",
        }

    return {
        "denominators": {
            "normal_in_domain_count": len(normal_cases),
            "single_domain_normal_count": len(pops["single_domain_normal"]),
            "multi_domain_normal_count": len(multi_cases),
            "semantic_abstention_count": len(abstention_cases),
            "jurisdiction_clarification_excluded_count": len(pops["wrong_institution_or_missing_jurisdiction"]),
            "urgent_excluded_count": len(pops["urgent_or_sensitive_combined"]),
        },
        "max_false_rejection_rate_guard": max_false_rejection_rate,
        "all_trials_by_method": all_trials_by_method,
        "policies": policies,
    }


def _verify_combined_eval_configs(
    root: pathlib.Path,
    manifest: Mapping[str, Any],
    cfg_a_path: pathlib.Path,
    cfg_b_path: pathlib.Path,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Verify Policy A & B configs against freeze manifest and preserved calibration evidence."""
    artifacts_by_name = {a.get("name"): a for a in manifest.get("artifacts", []) if a.get("name")}
    for req_name, cfg_path in (("calibration_config_policy_a", cfg_a_path), ("calibration_config_policy_b", cfg_b_path)):
        art = artifacts_by_name.get(req_name)
        if not isinstance(art, Mapping):
            raise RuntimeError(f"Freeze manifest missing required {req_name!r} artifact binding.")
        exp_path = (root / str(art["path"])).resolve()
        if cfg_path.resolve() != exp_path:
            raise RuntimeError(f"Config path mismatch for {req_name}: {cfg_path.resolve()} != {exp_path}")
        if sha256_file(cfg_path) != art.get("sha256"):
            raise RuntimeError(f"Config SHA-256 mismatch against freeze manifest for {req_name}.")

    cfg_a = load_and_verify_calibration_config(root, cfg_a_path)
    cfg_b = load_and_verify_calibration_config(root, cfg_b_path)
    if cfg_a["calibration_evidence_sha256"] != cfg_b["calibration_evidence_sha256"]:
        raise RuntimeError("Policy A and Policy B calibration_evidence_sha256 mismatch.")

    cal_ev_art = artifacts_by_name.get("calibration_evidence")
    if isinstance(cal_ev_art, Mapping) and cfg_a["calibration_evidence_sha256"] != cal_ev_art.get("sha256"):
        raise RuntimeError("Config calibration_evidence_sha256 does not match freeze manifest calibration_evidence.")

    ev_path = root / cfg_a["calibration_evidence_path"]
    ev = json.loads(ev_path.read_text(encoding="utf-8"))
    comp = ev.get("calibration_comparison", {}).get("policies", {})
    for m in REQUIRED_METHODS:
        ta = cfg_a["thresholds_by_method"][m]
        tb = cfg_b["thresholds_by_method"][m]
        ev_ta = comp.get("policy_a_conservative", {}).get(m, {}).get("proposed_thresholds")
        ev_tb = comp.get("policy_b_balanced", {}).get(m, {}).get("proposed_thresholds")
        if ev_ta != ta:
            raise RuntimeError(f"Policy A config thresholds for {m!r} do not match calibration evidence.")
        if ev_tb != tb:
            raise RuntimeError(f"Policy B config thresholds for {m!r} do not match calibration evidence.")
    return cfg_a, cfg_b


def _evaluate_combined_policy_for_all_methods(
    pops: Mapping[str, Sequence[Mapping[str, Any]]],
    rankings_by_method: Mapping[str, Mapping[str, Sequence[Mapping[str, Any]]]],
    branch_to_domain: Mapping[str, str],
    thresholds_by_method: Mapping[str, Mapping[str, float]],
) -> dict[str, Any]:
    """Evaluate frozen thresholds across 70 normal (50 single + 20 multi), 20 abstention, and 5 jurisdiction cases."""
    single_cases = list(pops["single_domain_normal"])
    multi_cases = list(pops["multi_domain_normal"])
    normal_cases = single_cases + multi_cases
    abstention_cases = list(pops["insufficient_or_ambiguous"]) + list(pops["out_of_domain_or_catalog"])
    jur_cases = list(pops["wrong_institution_or_missing_jurisdiction"])

    out: dict[str, Any] = {}
    for m in REQUIRED_METHODS:
        preds = rankings_by_method[m]
        th = thresholds_by_method[m]
        st = float(th["score_threshold"])
        mt = float(th["margin_threshold"])

        fa_ids: list[str] = []
        correct_abst_ids: list[str] = []
        for c in abstention_cases:
            cid = c["case_id"]
            rk = list(preds.get(cid) or [])
            s1 = rk[0]["score"] if rk else None
            s2 = rk[1]["score"] if len(rk) > 1 else None
            matched = (rk[0].get("status") == "matched") if rk else False
            margin = (s1 - s2) if (s1 is not None and s2 is not None) else None
            abstain = (not matched) or (s1 is None) or (s1 < st) or (margin is None) or (margin < mt)
            if abstain:
                correct_abst_ids.append(cid)
            else:
                fa_ids.append(cid)

        def _score_norm_subset(sub: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
            fr_ids: list[str] = []
            acc_corr = 0
            ws_ids: list[str] = []
            wd_ids: list[str] = []
            cd_ws_ids: list[str] = []
            accepted_list: list[Mapping[str, Any]] = []
            for c in sub:
                cid = c["case_id"]
                rk = list(preds.get(cid) or [])
                s1 = rk[0]["score"] if rk else None
                s2 = rk[1]["score"] if len(rk) > 1 else None
                matched = (rk[0].get("status") == "matched") if rk else False
                margin = (s1 - s2) if (s1 is not None and s2 is not None) else None
                abstain = (not matched) or (s1 is None) or (s1 < st) or (margin is None) or (margin < mt)
                if abstain:
                    fr_ids.append(cid)
                else:
                    accepted_list.append(c)
                    top1_b = rk[0]["branch_name"]
                    exp = set(c.get("expected_service_candidates") or [])
                    acc = set(c.get("acceptable_service_candidates") or []) | set(c.get("acceptable_alternative_candidates") or []) | exp
                    req_doms = set(c.get("required_domains") or [branch_to_domain[b] for b in exp if b in branch_to_domain])
                    if top1_b in acc:
                        acc_corr += 1
                    else:
                        ws_ids.append(cid)
                        if branch_to_domain.get(top1_b) not in req_doms:
                            wd_ids.append(cid)
                        else:
                            cd_ws_ids.append(cid)
            n_sub = len(sub)
            n_acc = len(accepted_list)
            return {
                "count": n_sub,
                "false_rejection_count": len(fr_ids),
                "false_rejection_rate": round(len(fr_ids) / n_sub, 4) if n_sub else 0.0,
                "false_rejection_case_ids": fr_ids,
                "normal_coverage": round(n_acc / n_sub, 4) if n_sub else 0.0,
                "accepted_case_count": n_acc,
                "accepted_correct_count": acc_corr,
                "accepted_case_accuracy": round(acc_corr / n_acc, 4) if n_acc else None,
                "wrong_service_acceptance_count": len(ws_ids),
                "wrong_service_acceptance_case_ids": ws_ids,
                "wrong_domain_acceptance_count": len(wd_ids),
                "wrong_domain_acceptance_case_ids": wd_ids,
                "correct_domain_wrong_service_acceptance_count": len(cd_ws_ids),
                "correct_domain_wrong_service_acceptance_case_ids": cd_ws_ids,
                "accepted_cases": accepted_list,
            }

        overall_norm = _score_norm_subset(normal_cases)
        single_norm = _score_norm_subset(single_cases)
        multi_norm = _score_norm_subset(multi_cases)
        acc_multi_comp = score_multi_domain_combined(multi_norm.pop("accepted_cases"), preds, branch_to_domain)
        single_norm.pop("accepted_cases", None)
        overall_norm.pop("accepted_cases", None)

        jur_decs = []
        for c in jur_cases:
            cid = c["case_id"]
            rk = list(preds.get(cid) or [])
            s1 = rk[0]["score"] if rk else None
            s2 = rk[1]["score"] if len(rk) > 1 else None
            matched = (rk[0].get("status") == "matched") if rk else False
            margin = (s1 - s2) if (s1 is not None and s2 is not None) else None
            abstain = (not matched) or (s1 is None) or (s1 < st) or (margin is None) or (margin < mt)
            top1_b = rk[0]["branch_name"] if rk else None
            jur_decs.append({
                "case_id": cid,
                "top1_branch": top1_b,
                "top1_domain": branch_to_domain.get(top1_b) if top1_b else None,
                "top1_score": s1,
                "margin": round(margin, 6) if margin is not None else None,
                "threshold_decision": "ABSTAIN" if abstain else "ACCEPT",
            })

        far = len(fa_ids) / len(abstention_cases) if abstention_cases else 0.0
        frr = overall_norm["false_rejection_rate"]
        out[m] = {
            "score_threshold": st,
            "margin_threshold": mt,
            "false_acceptance_count": len(fa_ids),
            "false_acceptance_rate": round(far, 4),
            "false_acceptance_case_ids": fa_ids,
            "correctly_abstained_count": len(correct_abst_ids),
            "correctly_abstained_case_ids": correct_abst_ids,
            **overall_norm,
            "single_domain_normal": single_norm,
            "multi_domain_normal": {**multi_norm, "accepted_multi_domain_completeness": acc_multi_comp},
            "jurisdiction_clarification_decisions": jur_decs,
            "descriptive_objective_loss": round(0.5 * far + 0.5 * frr, 4),
        }
    return out


def _compute_combined_divergence(
    cases: Sequence[Mapping[str, Any]],
    rankings_method: Mapping[str, Sequence[Mapping[str, Any]]],
    branch_to_domain: Mapping[str, str],
    t_a: Mapping[str, float],
    t_b: Mapping[str, float],
) -> list[dict[str, Any]]:
    divergent: list[dict[str, Any]] = []
    for c in cases:
        cid = c["case_id"]
        rk = list(rankings_method.get(cid) or [])
        s1 = rk[0]["score"] if rk else None
        s2 = rk[1]["score"] if len(rk) > 1 else None
        margin = (s1 - s2) if (s1 is not None and s2 is not None) else None
        matched = (rk[0].get("status") == "matched") if rk else False
        dec_a = "ABSTAIN" if ((not matched) or (s1 is None) or (s1 < float(t_a["score_threshold"])) or (margin is None) or (margin < float(t_a["margin_threshold"]))) else "ACCEPT"
        dec_b = "ABSTAIN" if ((not matched) or (s1 is None) or (s1 < float(t_b["score_threshold"])) or (margin is None) or (margin < float(t_b["margin_threshold"]))) else "ACCEPT"
        if dec_a != dec_b:
            top1_b = rk[0]["branch_name"] if rk else None
            exp = set(c.get("expected_service_candidates") or [])
            acc = set(c.get("acceptable_service_candidates") or []) | set(c.get("acceptable_alternative_candidates") or []) | exp
            if c.get("expected_semantic_abstention"):
                outcome_cls = "false_acceptance_when_accepted"
            elif c.get("category") in ("clear_single_service", "colloquial_or_typo", "multi_domain_overlap"):
                if top1_b in acc:
                    outcome_cls = "correct_acceptance_when_accepted"
                elif branch_to_domain.get(top1_b) not in set(c.get("required_domains") or []):
                    outcome_cls = "wrong_domain_acceptance_when_accepted"
                else:
                    outcome_cls = "correct_domain_wrong_service_when_accepted"
            else:
                outcome_cls = "special_population_threshold_acceptance"
            multi_comp = None
            if c.get("category") == "multi_domain_overlap":
                multi_comp = {
                    "at_3": _evaluate_multi_at_k(c, rk, branch_to_domain, 3),
                    "at_5": _evaluate_multi_at_k(c, rk, branch_to_domain, 5),
                }
            divergent.append({
                "case_id": cid,
                "category": c.get("category"),
                "user_request_tr": c.get("user_request_tr"),
                "expected_service_candidates": c.get("expected_service_candidates"),
                "acceptable_service_candidates": c.get("acceptable_service_candidates"),
                "top1_branch": top1_b,
                "top1_domain": branch_to_domain.get(top1_b) if top1_b else None,
                "top1_score": s1,
                "margin": round(margin, 6) if margin is not None else None,
                "policy_a_decision": dec_a,
                "policy_b_decision": dec_b,
                "outcome_classification": outcome_cls,
                "multi_service_completeness": multi_comp,
            })
    return divergent


def run_combined_cli(
    argv: Sequence[str] | None = None,
    *,
    ranker_factory: Callable[[pathlib.Path, Sequence[Mapping[str, str]], Mapping[str, Any]], tuple[Callable[[Sequence[str]], dict[str, Any]], dict[str, str]]] | None = None,
) -> pathlib.Path:
    parser = argparse.ArgumentParser(description="BILGE-RESEARCH Phase Embedding-07 Combined Runner")
    parser.add_argument("--mode", choices=["development", "calibration", "evaluation", "historical_diagnostic"], default="development")
    parser.add_argument("--root", type=pathlib.Path, default=pathlib.Path("."))
    parser.add_argument("--dataset", type=pathlib.Path, default=None)
    parser.add_argument("--calibration-manifest", type=pathlib.Path, default=None)
    parser.add_argument("--freeze-manifest", type=pathlib.Path, default=None)
    parser.add_argument("--calibration-config-a", type=pathlib.Path, default=None)
    parser.add_argument("--calibration-config-b", type=pathlib.Path, default=None)
    parser.add_argument("--score-threshold", type=float, default=None)
    parser.add_argument("--margin-threshold", type=float, default=None)
    parser.add_argument("--run-id", type=str, default=None)
    args = parser.parse_args(argv)

    if args.mode == "historical_diagnostic":
        raise RuntimeError("Combined 'historical_diagnostic' mode is blocked in Phase Embedding-07E.")
    if args.mode in ("calibration", "evaluation") and args.dataset is not None:
        raise RuntimeError(f"--dataset override is forbidden in combined {args.mode!r} mode.")
    if args.mode in ("calibration", "evaluation") and (args.score_threshold is not None or args.margin_threshold is not None):
        raise RuntimeError(f"CLI threshold overrides are forbidden in combined {args.mode!r} mode.")

    run_id = args.run_id or f"{datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')}_{uuid.uuid4().hex[:8]}"
    catalog_path = args.root / "datasets" / "combined" / "combined_service_catalog.draft.json"

    manifest: dict[str, Any] | None = None
    threshold_source: dict[str, Any] | None = None
    effective_thresholds: dict[str, Any] | None = None
    cfg_a: dict[str, Any] | None = None
    cfg_b: dict[str, Any] | None = None

    if args.mode == "evaluation":
        if args.calibration_config_a is None or args.calibration_config_b is None:
            raise RuntimeError("--calibration-config-a and --calibration-config-b are required in evaluation mode.")
        freeze_path = args.freeze_manifest or (args.root / "datasets" / "combined" / "COMBINED_FREEZE_MANIFEST.owner_approved.json")
        manifest = verify_manifest(args.root, freeze_path, require_approved=True)
        cfg_a, cfg_b = _verify_combined_eval_configs(args.root, manifest, args.calibration_config_a, args.calibration_config_b)
        effective_thresholds = {
            "policy_a_conservative": cfg_a["thresholds_by_method"],
            "policy_b_balanced": cfg_b["thresholds_by_method"],
        }
        threshold_source = {
            "freeze_manifest_path": str(freeze_path),
            "freeze_manifest_sha256": sha256_file(freeze_path),
            "calibration_config_a_path": str(args.calibration_config_a),
            "calibration_config_a_sha256": sha256_file(args.calibration_config_a),
            "calibration_config_b_path": str(args.calibration_config_b),
            "calibration_config_b_sha256": sha256_file(args.calibration_config_b),
            "calibration_evidence_sha256": cfg_a["calibration_evidence_sha256"],
        }
        cases_path = _resolve_manifest_dataset(args.root, manifest, "eval_100")
    elif args.mode == "calibration":
        cal_manifest_path = args.calibration_manifest or (args.root / "datasets" / "combined" / "COMBINED_CALIBRATION_MANIFEST.owner_approved.json")
        manifest = verify_manifest(args.root, cal_manifest_path, require_approved=True)
        cases_path = _resolve_manifest_dataset(args.root, manifest, "combined_calibration_50")
    else:
        cases_path = args.dataset or (args.root / "datasets" / "combined" / "combined_discovery_dev_20.json")

    catalog_obj = json.loads(catalog_path.read_text(encoding="utf-8"))
    catalog_raw = catalog_obj["branches"]
    if len(catalog_raw) != 50:
        raise RuntimeError(f"Expected 50 service families in combined catalog, got {len(catalog_raw)}.")
    branch_to_domain = {b["branch_name"]: b["domain_id"] for b in catalog_raw}
    branch_to_combined_id = {b["branch_name"]: b["combined_service_id"] for b in catalog_raw}

    cases_raw = json.loads(cases_path.read_text(encoding="utf-8"))["cases"]
    clean_catalog, clean_cases = extract_retrieval_inputs(catalog_raw, cases_raw)

    factory = ranker_factory or (lambda mdir, cat, mmodel: build_offline_bilge_ranker(mdir, cat, manifest_model=mmodel))
    ranker, observed_model_hashes = factory(
        args.root / "models" / "hf" / "Bilge-embedding-1B",
        clean_catalog,
        (manifest.get("model") if manifest else None) or {"model_id": PINNED_MODEL_ID, "revision": PINNED_REVISION},
    )

    clean_cases_for_eval = [
        {
            **c,
            "primary_category": "clear_single_service",
            "expected_service_candidates": [],
            "acceptable_alternative_candidates": [],
            "ambiguity_status": False,
            "out_of_domain_or_catalog": False,
            "safety_flag": False,
        }
        for c in clean_cases
    ]
    eval_out = evaluate_all_methods(
        clean_catalog,
        clean_cases_for_eval,
        embed_ranker_fn=ranker,
        thresholds_by_method=None,
    )
    population_scores = score_combined_populations(cases_raw, eval_out["rankings"], branch_to_domain)

    calibration_comparison = None
    policy_comparison = None
    if args.mode == "calibration":
        calibration_comparison = select_combined_calibration_thresholds(cases_raw, eval_out["rankings"], branch_to_domain)
    elif args.mode == "evaluation":
        assert cfg_a is not None and cfg_b is not None
        pops = partition_combined_populations(cases_raw)
        dec_a = _evaluate_combined_policy_for_all_methods(pops, eval_out["rankings"], branch_to_domain, cfg_a["thresholds_by_method"])
        dec_b = _evaluate_combined_policy_for_all_methods(pops, eval_out["rankings"], branch_to_domain, cfg_b["thresholds_by_method"])
        divergent_by_method = {
            m: _compute_combined_divergence(
                cases_raw,
                eval_out["rankings"][m],
                branch_to_domain,
                cfg_a["thresholds_by_method"][m],
                cfg_b["thresholds_by_method"][m],
            )
            for m in REQUIRED_METHODS
        }
        policy_comparison = {
            "policy_a_conservative": dec_a,
            "policy_b_balanced": dec_b,
            "lexical_policy_equality": (dec_a["lexical"] == dec_b["lexical"]),
            "tfidf_policy_equality": (dec_a["tfidf"] == dec_b["tfidf"]),
            "bilge_policy_equality": (dec_a["bilge_embedding_1b"] == dec_b["bilge_embedding_1b"]),
            "divergent_cases_by_method": divergent_by_method,
            "divergent_case_counts": {m: len(v) for m, v in divergent_by_method.items()},
        }

    src_dir = args.root / "src" / "embedding_eval"
    evidence_payload = {
        "run_id": run_id,
        "domain_id": "combined",
        "mode": args.mode if args.mode != "development" else "development_threshold_free",
        "manifest_status": manifest.get("status") if manifest else None,
        "created_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "dataset_path": str(cases_path.relative_to(args.root)) if cases_path.is_relative_to(args.root) else str(cases_path),
        "dataset_sha256": sha256_file(cases_path),
        "catalog_path": str(catalog_path.relative_to(args.root)),
        "catalog_sha256": sha256_file(catalog_path),
        "catalog_metadata_by_branch": {
            b_name: {"combined_service_id": branch_to_combined_id[b_name], "domain_id": branch_to_domain[b_name]}
            for b_name in branch_to_domain
        },
        "code_hashes": {
            "run_embedding_07_combined.py": sha256_file(src_dir / "run_embedding_07_combined.py") if (src_dir / "run_embedding_07_combined.py").exists() else None,
            "run_embedding_03_municipal.py": sha256_file(src_dir / "run_embedding_03_municipal.py") if (src_dir / "run_embedding_03_municipal.py").exists() else None,
            "run_embedding_02.py": sha256_file(src_dir / "run_embedding_02.py") if (src_dir / "run_embedding_02.py").exists() else None,
            "baselines.py": sha256_file(src_dir / "baselines.py") if (src_dir / "baselines.py").exists() else None,
            "scorer.py": sha256_file(src_dir / "scorer.py") if (src_dir / "scorer.py").exists() else None,
        },
        "model": {
            "model_id": PINNED_MODEL_ID,
            "revision": PINNED_REVISION,
            "observed_artifact_hashes": observed_model_hashes,
        },
        "runtime_versions": _runtime_versions(),
        "effective_thresholds": effective_thresholds,
        "threshold_source": threshold_source,
        "notes": "Combined 50-service flat retrieval run. Thresholds, jurisdiction resolution, entitlement, authority, and Portotify execution are separate.",
        "rankings": eval_out["rankings"],
        "population_scores": population_scores,
        "calibration_comparison": calibration_comparison,
        "policy_comparison": policy_comparison,
        "embedding_runtime_telemetry": eval_out["embedding_runtime_telemetry"],
    }

    ev_mode = {"development": "combined_dev", "calibration": "combined_calibration", "evaluation": "combined_evaluation"}[args.mode]
    return write_evidence_exclusive(args.root / "evidence" / "embedding_runs", ev_mode, run_id, evidence_payload)


if __name__ == "__main__":
    p = run_combined_cli()
    print(f"EVIDENCE_WRITTEN: {p}")
