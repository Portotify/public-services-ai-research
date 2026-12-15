"""Municipal calibration threshold selection (Policy A Conservative & Policy B Balanced).

Reuses method-specific grids from calibration.py while keeping municipal population
denominators strictly separated (normal vs semantic abstention vs jurisdiction clarification).
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence

from calibration import DEFAULT_GRIDS_BY_METHOD
from run_embedding_03_municipal import partition_municipal_populations


def _evaluate_grid_trial(
    normal_cases: Sequence[Mapping[str, Any]],
    abstention_cases: Sequence[Mapping[str, Any]],
    preds: Mapping[str, Sequence[Mapping[str, Any]]],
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
            acceptable = set(c.get("acceptable_service_candidates") or c.get("expected_service_candidates") or [])
            if rk[0]["branch_name"] in acceptable:
                accepted_correct += 1
            else:
                wrong_service_acceptance += 1

    n_abs = len(abstention_cases)
    n_norm = len(normal_cases)
    fa_rate = fa_count / n_abs if n_abs else 0.0
    fr_rate = fr_count / n_norm if n_norm else 0.0
    accepted_total = accepted_correct + wrong_service_acceptance
    coverage = accepted_total / n_norm if n_norm else 0.0
    accepted_acc = accepted_correct / accepted_total if accepted_total else None
    loss_b = 0.5 * fa_rate + 0.5 * fr_rate

    is_all_reject = (n_norm > 0 and fr_count == n_norm and fa_count == 0)
    is_all_accept = (n_abs > 0 and fa_count == n_abs and fr_count == 0)

    return {
        "score_threshold": score_threshold,
        "margin_threshold": margin_threshold,
        "false_acceptance_count": fa_count,
        "false_acceptance_rate": round(fa_rate, 4),
        "false_rejection_count": fr_count,
        "false_rejection_rate": round(fr_rate, 4),
        "normal_coverage": round(coverage, 4),
        "accepted_normal_count": accepted_total,
        "accepted_correct_count": accepted_correct,
        "accepted_case_accuracy": round(accepted_acc, 4) if accepted_acc is not None else None,
        "wrong_service_acceptance_count": wrong_service_acceptance,
        "policy_b_loss": round(loss_b, 4),
        "is_trivial_all_reject": is_all_reject,
        "is_trivial_all_accept": is_all_accept,
    }


def select_municipal_calibration_thresholds(
    cases: Sequence[Mapping[str, Any]],
    rankings_by_method: Mapping[str, Mapping[str, Sequence[Mapping[str, Any]]]],
    *,
    max_false_rejection_rate: float = 0.50,
    grids_by_method: Mapping[str, Mapping[str, Sequence[float]]] | None = None,
) -> dict[str, Any]:
    """Run Policy A (Conservative) and Policy B (Balanced) over the same raw rankings."""
    pops = partition_municipal_populations(cases)
    normal_cases = pops["normal_in_domain"]
    abstention_cases = pops["insufficient_or_ambiguous"] + pops["out_of_domain_or_catalog"]
    jurisdiction_cases = pops["wrong_institution_or_missing_jurisdiction"]

    grids = grids_by_method or DEFAULT_GRIDS_BY_METHOD

    out: dict[str, Any] = {
        "status": "DRAFT_NOT_OWNER_APPROVED",
        "denominators": {
            "normal_in_domain_count": len(normal_cases),
            "semantic_abstention_count": len(abstention_cases),
            "jurisdiction_clarification_excluded_count": len(jurisdiction_cases),
        },
        "max_false_rejection_rate_guard": max_false_rejection_rate,
        "policies": {
            "policy_a_conservative": {},
            "policy_b_balanced": {},
        },
        "all_trials_by_method": {},
    }

    for method, preds in rankings_by_method.items():
        grid = grids.get(method)
        if not grid:
            raise ValueError(f"No threshold grid configured for method {method!r}")

        trials: list[dict[str, Any]] = []
        for s in grid["score_thresholds"]:
            for m in grid["margin_thresholds"]:
                tr = _evaluate_grid_trial(normal_cases, abstention_cases, preds, float(s), float(m))
                tr["eligible_under_guard"] = (
                    (not tr["is_trivial_all_reject"])
                    and (not tr["is_trivial_all_accept"])
                    and (tr["false_rejection_rate"] <= max_false_rejection_rate)
                )
                trials.append(tr)

        out["all_trials_by_method"][method] = {
            "grid_used": {"score_thresholds": list(grid["score_thresholds"]), "margin_thresholds": list(grid["margin_thresholds"])},
            "total_trials": len(trials),
            "trials": trials,
        }

        eligible = [t for t in trials if t["eligible_under_guard"]]

        # Policy A: min FA, then min FR, then higher score, then higher margin
        if eligible:
            best_a = min(
                eligible,
                key=lambda t: (
                    t["false_acceptance_rate"],
                    t["false_rejection_rate"],
                    -t["score_threshold"],
                    -t["margin_threshold"],
                ),
            )
            out["policies"]["policy_a_conservative"][method] = {
                "proposed_thresholds": {
                    "score_threshold": best_a["score_threshold"],
                    "margin_threshold": best_a["margin_threshold"],
                },
                "selected_metrics": best_a,
                "selection_rationale": "Policy A: lowest semantic FAR, tie-broken by lowest FRR, then highest score_threshold and margin_threshold under FRR<=0.50.",
            }
        else:
            out["policies"]["policy_a_conservative"][method] = {
                "proposed_thresholds": None,
                "selected_metrics": None,
                "selection_rationale": f"No feasible threshold found under max_false_rejection_rate={max_false_rejection_rate}.",
            }

        # Policy B: min L = 0.5*FA + 0.5*FR, tie-break lower FA, lower FR, higher score, higher margin
        if eligible:
            best_b = min(
                eligible,
                key=lambda t: (
                    t["policy_b_loss"],
                    t["false_acceptance_rate"],
                    t["false_rejection_rate"],
                    -t["score_threshold"],
                    -t["margin_threshold"],
                ),
            )
            out["policies"]["policy_b_balanced"][method] = {
                "proposed_thresholds": {
                    "score_threshold": best_b["score_threshold"],
                    "margin_threshold": best_b["margin_threshold"],
                },
                "selected_metrics": best_b,
                "selection_rationale": "Policy B: lowest L=0.5*FAR+0.5*FRR, tie-broken by lower FAR, lower FRR, then highest score_threshold and margin_threshold under FRR<=0.50.",
            }
        else:
            out["policies"]["policy_b_balanced"][method] = {
                "proposed_thresholds": None,
                "selected_metrics": None,
                "selection_rationale": f"No feasible threshold found under max_false_rejection_rate={max_false_rejection_rate}.",
            }

    return out
