"""Per-method abstention threshold calibration for Phase Embedding-02.

Rules:
- Uses ONLY the 20 calibration cases (never evaluation cases).
- Uses method-specific score/margin grids (different score scales across Lexical, TF-IDF, Bilge-embedding-1B).
- Prevents trivial all-reject solutions via max_false_rejection_rate (default 0.50, i.e. >= 50% coverage).
- Primary objective: lowest False Acceptance Rate (Owner policy).
- Tie-breakers: lowest False Rejection Rate, then highest score_threshold, then highest margin_threshold.
- Always emits status="DRAFT_NOT_OWNER_APPROVED" (never auto-approved).
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence

from scorer import score_ranking_predictions

DEFAULT_GRIDS_BY_METHOD: dict[str, dict[str, list[float]]] = {
    "bilge_embedding_1b": {
        "score_thresholds": [0.15, 0.20, 0.25, 0.30, 0.35, 0.40, 0.45],
        "margin_thresholds": [0.00, 0.02, 0.04, 0.06, 0.08, 0.10],
    },
    "lexical": {
        "score_thresholds": [0.01, 0.03, 0.05, 0.08, 0.12, 0.16, 0.20],
        "margin_thresholds": [0.00, 0.01, 0.02, 0.04, 0.06],
    },
    "tfidf": {
        "score_thresholds": [0.02, 0.05, 0.08, 0.12, 0.16, 0.20, 0.25],
        "margin_thresholds": [0.00, 0.01, 0.02, 0.04, 0.06],
    },
}


def select_calibration_thresholds(
    cases: Sequence[Mapping[str, Any]],
    rankings_by_method: Mapping[str, Mapping[str, Sequence[Mapping[str, Any]]]],
    *,
    grids_by_method: Mapping[str, Mapping[str, Sequence[float]]] | None = None,
    max_false_rejection_rate: float = 0.50,
) -> dict[str, Any]:
    """Evaluate grid combinations per method and propose thresholds under Owner policy."""
    grids = grids_by_method or DEFAULT_GRIDS_BY_METHOD
    methods_out: dict[str, Any] = {}

    for method, preds in rankings_by_method.items():
        grid = grids.get(method, DEFAULT_GRIDS_BY_METHOD["bilge_embedding_1b"])
        trials: list[dict[str, Any]] = []
        eligible: list[dict[str, Any]] = []

        for s_thr in grid["score_thresholds"]:
            for m_thr in grid["margin_thresholds"]:
                scored = score_ranking_predictions(
                    cases, preds,
                    abstention_score_threshold=float(s_thr),
                    abstention_margin_threshold=float(m_thr),
                )
                abs_m = scored["abstention_metrics"]
                fa = float(abs_m["false_acceptance_rate"])
                fr = float(abs_m["false_rejection_rate"])
                acc = float(abs_m["abstention_accuracy"])
                is_trivial = fr >= 1.0
                within_coverage = fr <= max_false_rejection_rate
                rec = {
                    "score_threshold": float(s_thr),
                    "margin_threshold": float(m_thr),
                    "false_acceptance_rate": fa,
                    "false_rejection_rate": fr,
                    "abstention_accuracy": acc,
                    "coverage_normal": round(1.0 - fr, 4),
                    "is_trivial_all_reject": is_trivial,
                    "eligible_under_coverage_guard": (not is_trivial) and within_coverage,
                }
                trials.append(rec)
                if rec["eligible_under_coverage_guard"]:
                    eligible.append(rec)

        if not eligible:
            selected = None
            rationale = (
                f"No grid combination satisfied max_false_rejection_rate={max_false_rejection_rate} "
                "without trivial all-reject; Owner review required."
            )
        else:
            # Lowest FA -> lowest FR -> highest score_threshold -> highest margin_threshold
            selected = min(
                eligible,
                key=lambda r: (
                    r["false_acceptance_rate"],
                    r["false_rejection_rate"],
                    -r["score_threshold"],
                    -r["margin_threshold"],
                ),
            )
            rationale = (
                "Selected by lowest false_acceptance_rate, tie-broken by lowest false_rejection_rate, "
                f"then highest score_threshold and margin_threshold under max_false_rejection_rate={max_false_rejection_rate}."
            )

        methods_out[method] = {
            "grid_used": grid,
            "max_false_rejection_rate_guard": max_false_rejection_rate,
            "total_trials": len(trials),
            "eligible_trials_count": len(eligible),
            "proposed_thresholds": (
                {
                    "score_threshold": selected["score_threshold"],
                    "margin_threshold": selected["margin_threshold"],
                    "false_acceptance_rate": selected["false_acceptance_rate"],
                    "false_rejection_rate": selected["false_rejection_rate"],
                    "coverage_normal": selected["coverage_normal"],
                }
                if selected is not None
                else None
            ),
            "selection_rationale": rationale,
            "all_trials": trials,
        }

    return {
        "status": "DRAFT_NOT_OWNER_APPROVED",
        "policy": "low_false_acceptance_priority_with_coverage_guard",
        "methods": methods_out,
    }
