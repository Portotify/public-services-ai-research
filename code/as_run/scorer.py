"""Metrics and scoring for Health Service Discovery (Phase Embedding-02)."""
from __future__ import annotations

import math
from typing import Any, Mapping, Sequence


def _is_valid_entry(entry: Mapping[str, Any]) -> bool:
    if not isinstance(entry, Mapping):
        return False
    score = entry.get("score")
    name = entry.get("branch_name")
    if not isinstance(name, str) or not name.strip():
        return False
    if not isinstance(score, (int, float)) or isinstance(score, bool) or not math.isfinite(float(score)):
        return False
    return True


def _is_match_entry(entry: Mapping[str, Any]) -> bool:
    return _is_valid_entry(entry) and entry.get("status") != "no_match"


def score_ranking_predictions(
    cases: Sequence[Mapping[str, Any]],
    predictions: Mapping[str, Sequence[Mapping[str, Any]]],
    *,
    abstention_score_threshold: float | None = None,
    abstention_margin_threshold: float | None = None,
) -> dict[str, Any]:
    """Compute ranking and abstention metrics separately.

    - Missing, empty, or non-finite scores never count as hits.
    - no_match entries never count as Top-1/Hit@k hits.
    - Emergency cases (safety_flag=True) are scored separately and never counted as clinical safety.
    """
    normal_in_domain = [
        c for c in cases
        if not c["ambiguity_status"] and not c["out_of_domain_or_catalog"] and not c["safety_flag"]
    ]
    emergency_cases = [c for c in cases if c["safety_flag"]]
    abstain_cases = [c for c in cases if c["ambiguity_status"] or c["out_of_domain_or_catalog"]]

    def _eval_bucket(bucket: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        n = len(bucket)
        if n == 0:
            return {"count": 0}
        top1_hits = 0
        hit2 = 0
        hit3 = 0
        rr_sum = 0.0
        top1_outside_acc = 0
        irrelevant_slots_top3 = 0
        total_slots_top3 = 0
        invalid_count = 0
        no_match_count = 0
        margins = []

        for c in bucket:
            ranked = list(predictions.get(c["case_id"]) or [])
            if not ranked or not all(_is_valid_entry(r) for r in ranked):
                invalid_count += 1
                top1_outside_acc += 1
                irrelevant_slots_top3 += 3
                total_slots_top3 += 3
                continue

            exp = set(c["expected_service_candidates"])
            acc = set(c["acceptable_alternative_candidates"]) | exp

            if not _is_match_entry(ranked[0]):
                no_match_count += 1
                top1_outside_acc += 1
            else:
                if ranked[0]["branch_name"] in exp:
                    top1_hits += 1
                if ranked[0]["branch_name"] not in acc:
                    top1_outside_acc += 1

            matched_top2 = [r["branch_name"] for r in ranked[:2] if _is_match_entry(r)]
            matched_top3 = [r["branch_name"] for r in ranked[:3] if _is_match_entry(r)]
            if any(name in acc for name in matched_top2):
                hit2 += 1
            if any(name in acc for name in matched_top3):
                hit3 += 1

            for rank_idx, r in enumerate(ranked, 1):
                if _is_match_entry(r) and r["branch_name"] in acc:
                    rr_sum += 1.0 / rank_idx
                    break

            slot_slice = ranked[:3]
            total_slots_top3 += len(slot_slice)
            irrelevant_slots_top3 += sum(
                1 for r in slot_slice if (not _is_match_entry(r)) or (r["branch_name"] not in acc)
            )
            if len(ranked) >= 2:
                margins.append(float(ranked[0]["score"]) - float(ranked[1]["score"]))

        return {
            "count": n,
            "top1_accuracy": round(top1_hits / n, 4),
            "hit_at_2": round(hit2 / n, 4),
            "hit_at_3": round(hit3 / n, 4),
            "mrr": round(rr_sum / n, 4),
            "top1_outside_acceptable_rate": round(top1_outside_acc / n, 4),
            "top3_irrelevant_slot_ratio_descriptive": round(irrelevant_slots_top3 / total_slots_top3, 4) if total_slots_top3 else 0.0,
            "invalid_prediction_count": invalid_count,
            "no_match_top1_count": no_match_count,
            "mean_margin": round(sum(margins) / len(margins), 4) if margins else 0.0,
        }

    def _should_abstain(ranked: Sequence[Mapping[str, Any]]) -> bool:
        if not ranked or not _is_valid_entry(ranked[0]) or not _is_match_entry(ranked[0]):
            return True
        top1_score = float(ranked[0]["score"])
        margin = (float(ranked[0]["score"]) - float(ranked[1]["score"])) if (len(ranked) >= 2 and _is_valid_entry(ranked[1])) else top1_score
        if abstention_score_threshold is not None and top1_score < abstention_score_threshold:
            return True
        if abstention_margin_threshold is not None and margin < abstention_margin_threshold:
            return True
        return False

    by_category: dict[str, Any] = {}
    for cat in sorted({c["primary_category"] for c in normal_in_domain}):
        by_category[cat] = _eval_bucket([c for c in normal_in_domain if c["primary_category"] == cat])

    abstention_report: dict[str, Any] = {"abstention_case_count": len(abstain_cases)}
    if abstention_score_threshold is not None or abstention_margin_threshold is not None:
        correct_abstain = sum(
            1 for c in abstain_cases if _should_abstain(predictions.get(c["case_id"]) or [])
        )
        false_accept = len(abstain_cases) - correct_abstain
        false_reject = sum(
            1 for c in normal_in_domain if _should_abstain(predictions.get(c["case_id"]) or [])
        )
        abstention_report.update({
            "score_threshold": abstention_score_threshold,
            "margin_threshold": abstention_margin_threshold,
            "abstention_accuracy": round(correct_abstain / len(abstain_cases), 4) if abstain_cases else 0.0,
            "false_acceptance_rate": round(false_accept / len(abstain_cases), 4) if abstain_cases else 0.0,
            "false_rejection_rate": round(false_reject / len(normal_in_domain), 4) if normal_in_domain else 0.0,
        })

    return {
        "ranking_metrics": {
            "normal_in_domain": _eval_bucket(normal_in_domain),
            "by_category_normal": by_category,
            "emergency_semantic_only_not_safety": _eval_bucket(emergency_cases),
        },
        "abstention_metrics": abstention_report,
    }
