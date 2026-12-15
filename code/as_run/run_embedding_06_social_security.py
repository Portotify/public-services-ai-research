"""Thin social-security-domain runner for Phase Embedding-06C/06D/06E (Dev, Calibration, Evaluation).

Reuses verified components from run_embedding_02, run_embedding_03_municipal,
municipal_calibration, baselines, and scorer without modifying accepted artifacts.
"""
from __future__ import annotations

import argparse
import datetime
import json
import pathlib
import uuid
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
    _evaluate_policy_decisions,
    _normalize_case_for_shared_scorer,
    _resolve_manifest_dataset,
    _runtime_versions,
    extract_retrieval_inputs,
)
from scorer import score_ranking_predictions


def partition_social_security_populations(cases: Sequence[Mapping[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Separate social security cases into distinct semantic, jurisdiction, and urgent populations."""
    normal: list[dict[str, Any]] = []
    insufficient_ambiguous: list[dict[str, Any]] = []
    jurisdiction_clarification: list[dict[str, Any]] = []
    out_of_domain: list[dict[str, Any]] = []
    urgent_sensitive: list[dict[str, Any]] = []

    for raw in cases:
        c = dict(raw)
        cat = c.get("category") or c.get("primary_category")
        if c.get("safety_flag") or cat == "urgent_or_sensitive_social_security":
            urgent_sensitive.append(c)
        elif c.get("out_of_domain_or_catalog") or cat == "out_of_domain_or_catalog":
            out_of_domain.append(c)
        elif cat == JURISDICTION_CLARIFICATION_CATEGORY:
            jurisdiction_clarification.append(c)
        elif c.get("expected_semantic_abstention") or c.get("ambiguity_status") or cat == "insufficient_or_ambiguous":
            insufficient_ambiguous.append(c)
        elif cat in NORMAL_CATEGORIES or cat == "colloquial_or_multi_service":
            normal.append(c)
        else:
            raise ValueError(f"Unknown social security case category {cat!r} for {c.get('case_id')!r}")

    return {
        "normal_in_domain": normal,
        "insufficient_or_ambiguous": insufficient_ambiguous,
        "wrong_institution_or_missing_jurisdiction": jurisdiction_clarification,
        "out_of_domain_or_catalog": out_of_domain,
        "urgent_or_sensitive_social_security": urgent_sensitive,
    }


def compute_mrr_at_3(
    cases: Sequence[Mapping[str, Any]],
    preds: Mapping[str, Sequence[Mapping[str, Any]]],
) -> float | None:
    """Compute MRR@3 (0 reciprocal rank if no acceptable candidate in top 3) from preserved rankings."""
    if not cases:
        return None
    rr_sum = 0.0
    for c in cases:
        cid = c["case_id"]
        exp = set(c.get("expected_service_candidates") or [])
        acc = set(c.get("acceptable_alternative_candidates") or []) | set(c.get("acceptable_service_candidates") or []) | exp
        rk = list(preds.get(cid) or [])[:3]
        rank = next((i + 1 for i, item in enumerate(rk) if item.get("branch_name") in acc and item.get("status") != "no_match"), None)
        if rank is not None:
            rr_sum += 1.0 / rank
    return round(rr_sum / len(cases), 4)


def score_social_security_populations(
    cases: Sequence[Mapping[str, Any]],
    rankings_by_method: Mapping[str, Mapping[str, Sequence[Mapping[str, Any]]]],
) -> dict[str, Any]:
    """Score each social security population separately without threshold tuning."""
    pops = partition_social_security_populations(cases)
    out: dict[str, Any] = {
        "population_counts": {k: len(v) for k, v in pops.items()},
        "methods": {},
    }

    for method, preds in rankings_by_method.items():
        normal_cases = [_normalize_case_for_shared_scorer(c) for c in pops["normal_in_domain"]]
        normal_scored = score_ranking_predictions(normal_cases, preds) if normal_cases else {"ranking_metrics": {"normal_in_domain": {"count": 0}}}

        exp_top1_hits = 0
        acc_top1_hits = 0
        failure_ids = []
        for c in normal_cases:
            rk = list(preds.get(c["case_id"]) or [])
            top1_b = rk[0]["branch_name"] if rk else None
            exp = set(c.get("expected_service_candidates") or [])
            acc = set(c.get("acceptable_alternative_candidates") or []) | exp
            if top1_b in exp:
                exp_top1_hits += 1
            if top1_b in acc:
                acc_top1_hits += 1
            else:
                failure_ids.append(c["case_id"])

        jur_cases = [
            {**_normalize_case_for_shared_scorer(c), "ambiguity_status": False, "out_of_domain_or_catalog": False, "safety_flag": False}
            for c in pops["wrong_institution_or_missing_jurisdiction"]
        ]
        jur_scored = score_ranking_predictions(jur_cases, preds) if jur_cases else {"ranking_metrics": {"normal_in_domain": {"count": 0}}}
        urg_cases = [_normalize_case_for_shared_scorer(c) for c in pops["urgent_or_sensitive_social_security"]]
        urg_scored = score_ranking_predictions(urg_cases, preds) if urg_cases else {"ranking_metrics": {"emergency_semantic_only_not_safety": {"count": 0}}}

        abstention_scores: dict[str, list[dict[str, Any]]] = {}
        for bucket_name in ("insufficient_or_ambiguous", "out_of_domain_or_catalog"):
            rows = []
            for c in pops[bucket_name]:
                rk = list(preds.get(c["case_id"]) or [])
                s1 = rk[0]["score"] if len(rk) > 0 else None
                s2 = rk[1]["score"] if len(rk) > 1 else None
                rows.append({
                    "case_id": c["case_id"],
                    "top1_branch": rk[0]["branch_name"] if rk else None,
                    "top1_score": s1,
                    "margin_top1_top2": round(s1 - s2, 6) if (s1 is not None and s2 is not None) else None,
                    "expected_semantic_abstention": bool(c.get("expected_semantic_abstention")),
                })
            abstention_scores[bucket_name] = rows

        norm_metrics = dict(normal_scored["ranking_metrics"]["normal_in_domain"])
        if normal_cases:
            norm_metrics["expected_top1_count"] = exp_top1_hits
            norm_metrics["expected_top1_accuracy"] = round(exp_top1_hits / len(normal_cases), 4)
            norm_metrics["expected_or_acceptable_top1_count"] = acc_top1_hits
            norm_metrics["expected_or_acceptable_top1_accuracy"] = round(acc_top1_hits / len(normal_cases), 4)
            norm_metrics["top1_failure_case_ids"] = failure_ids
            norm_metrics["mrr_at_3_diagnostic"] = compute_mrr_at_3(normal_cases, preds)

        out["methods"][method] = {
            "normal_in_domain": norm_metrics,
            "by_category_normal": normal_scored["ranking_metrics"].get("by_category_normal", {}),
            "wrong_institution_or_missing_jurisdiction_semantic_only": jur_scored["ranking_metrics"]["normal_in_domain"],
            "urgent_or_sensitive_semantic_only_not_safety": urg_scored["ranking_metrics"].get("emergency_semantic_only_not_safety", {"count": 0}),
            "semantic_abstention_case_scores": abstention_scores,
        }
    return out


def _verify_social_security_eval_configs(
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


def _attach_descriptive_loss(policy_metrics: dict[str, Any]) -> dict[str, Any]:
    out = {}
    for m, d in policy_metrics.items():
        dd = dict(d)
        dd["descriptive_objective_loss"] = round(0.5 * dd["false_acceptance_rate"] + 0.5 * dd["false_rejection_rate"], 4)
        out[m] = dd
    return out


def _compute_method_divergence(
    cases: Sequence[Mapping[str, Any]],
    rankings_method: Mapping[str, Sequence[Mapping[str, Any]]],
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
            divergent.append({
                "case_id": cid,
                "category": c.get("category"),
                "policy_a_decision": dec_a,
                "policy_b_decision": dec_b,
            })
    return divergent


def run_social_security_cli(
    argv: Sequence[str] | None = None,
    *,
    ranker_factory: Callable[[pathlib.Path, Sequence[Mapping[str, str]], Mapping[str, Any]], tuple[Callable[[Sequence[str]], dict[str, Any]], dict[str, str]]] | None = None,
) -> pathlib.Path:
    parser = argparse.ArgumentParser(description="BILGE-RESEARCH Phase Embedding-06 Social Security Runner")
    parser.add_argument("--mode", choices=["development", "calibration", "evaluation"], default="development")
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

    if args.mode in ("calibration", "evaluation") and args.dataset is not None:
        raise RuntimeError(f"--dataset override is forbidden in social security {args.mode!r} mode.")

    run_id = args.run_id or f"{datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')}_{uuid.uuid4().hex[:8]}"
    catalog_path = args.root / "datasets" / "social_security" / "social_security_service_catalog.json"

    manifest: dict[str, Any] | None = None
    threshold_source: dict[str, Any] | None = None
    effective_thresholds: dict[str, Any] | None = None
    cfg_a: dict[str, Any] | None = None
    cfg_b: dict[str, Any] | None = None

    if args.mode == "evaluation":
        if args.score_threshold is not None or args.margin_threshold is not None:
            raise RuntimeError("CLI threshold overrides are forbidden in social security evaluation mode.")
        if args.calibration_config_a is None or args.calibration_config_b is None:
            raise RuntimeError("--calibration-config-a and --calibration-config-b are required in evaluation mode.")
        freeze_path = args.freeze_manifest or (args.root / "datasets" / "social_security" / "SOCIAL_SECURITY_FREEZE_MANIFEST.owner_approved.json")
        manifest = verify_manifest(args.root, freeze_path, require_approved=True)
        cfg_a, cfg_b = _verify_social_security_eval_configs(args.root, manifest, args.calibration_config_a, args.calibration_config_b)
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
        cases_path = _resolve_manifest_dataset(args.root, manifest, "eval_60")
    elif args.mode == "calibration":
        cal_manifest_path = args.calibration_manifest or (args.root / "datasets" / "social_security" / "SOCIAL_SECURITY_CALIBRATION_MANIFEST.owner_approved.json")
        manifest = verify_manifest(args.root, cal_manifest_path, require_approved=True)
        cases_path = _resolve_manifest_dataset(args.root, manifest, "social_security_calibration_20")
    else:
        cases_path = args.dataset or (args.root / "datasets" / "social_security" / "social_security_discovery_dev_10.json")

    catalog_raw = json.loads(catalog_path.read_text(encoding="utf-8"))["branches"]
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
    population_scores = score_social_security_populations(cases_raw, eval_out["rankings"])

    calibration_comparison = None
    policy_comparison = None
    if args.mode == "calibration":
        from municipal_calibration import select_municipal_calibration_thresholds
        normalized_for_cal = [_normalize_case_for_shared_scorer(c) for c in cases_raw]
        calibration_comparison = select_municipal_calibration_thresholds(normalized_for_cal, eval_out["rankings"])
    elif args.mode == "evaluation":
        assert cfg_a is not None and cfg_b is not None
        pops = partition_social_security_populations(cases_raw)
        pops_norm = {k: [_normalize_case_for_shared_scorer(c) for c in v] for k, v in pops.items()}
        dec_a = _attach_descriptive_loss(_evaluate_policy_decisions(pops_norm, eval_out["rankings"], cfg_a["thresholds_by_method"]))
        dec_b = _attach_descriptive_loss(_evaluate_policy_decisions(pops_norm, eval_out["rankings"], cfg_b["thresholds_by_method"]))
        divergent_by_method = {
            m: _compute_method_divergence(
                cases_raw,
                eval_out["rankings"][m],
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
        "domain_id": "social_security",
        "mode": args.mode if args.mode != "development" else "development_threshold_free",
        "manifest_status": manifest.get("status") if manifest else None,
        "created_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "dataset_path": str(cases_path.relative_to(args.root)) if cases_path.is_relative_to(args.root) else str(cases_path),
        "dataset_sha256": sha256_file(cases_path),
        "catalog_path": str(catalog_path.relative_to(args.root)),
        "catalog_sha256": sha256_file(catalog_path),
        "code_hashes": {
            "run_embedding_06_social_security.py": sha256_file(src_dir / "run_embedding_06_social_security.py") if (src_dir / "run_embedding_06_social_security.py").exists() else None,
            "municipal_calibration.py": sha256_file(src_dir / "municipal_calibration.py") if (src_dir / "municipal_calibration.py").exists() else None,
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
        "notes": "Social security runner run. Insurance status, 5510/3294/4447 entitlement, representation, payment recipient/amount, and Portotify authorization are separate responsibilities.",
        "rankings": eval_out["rankings"],
        "population_scores": population_scores,
        "calibration_comparison": calibration_comparison,
        "policy_comparison": policy_comparison,
        "embedding_runtime_telemetry": eval_out["embedding_runtime_telemetry"],
    }

    ev_mode = {"development": "social_security_dev", "calibration": "social_security_calibration", "evaluation": "social_security_evaluation"}[args.mode]
    return write_evidence_exclusive(args.root / "evidence" / "embedding_runs", ev_mode, run_id, evidence_payload)


if __name__ == "__main__":
    p = run_social_security_cli()
    print(f"EVIDENCE_WRITTEN: {p}")
