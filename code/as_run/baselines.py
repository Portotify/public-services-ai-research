"""Deterministic baseline matchers for Health Service Discovery (RQ-04).

Baseline A: Turkish-normalized lexical keyword + ASCII-folded stem-prefix Dice similarity.
Baseline B: TF-IDF (word 1-2 grams + char_wb 3-5 grams) cosine similarity fit on catalog only.

Fairness & tie-handling:
- Zero-signal scores (<= 0.0) are marked status="no_match" so catalog order never creates
  artificial Top-1 hits on zero-overlap queries.
- Positive ties use deterministic secondary sort by branch_name (not catalog index) and flag
  tied_with_next=True on tied entries.
"""
from __future__ import annotations

import re
from typing import Mapping, Sequence

from scipy.sparse import hstack
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

_TR_LOWER_MAP = str.maketrans({"İ": "i", "I": "ı", "Ş": "ş", "Ğ": "ğ", "Ü": "ü", "Ö": "ö", "Ç": "ç"})
_ASCII_FOLD_MAP = str.maketrans({"ş": "s", "ğ": "g", "ü": "u", "ö": "o", "ç": "c", "ı": "i"})


def normalize_turkish(text: str, *, ascii_fold: bool = False) -> str:
    lowered = text.translate(_TR_LOWER_MAP).lower()
    if ascii_fold:
        lowered = lowered.translate(_ASCII_FOLD_MAP)
    cleaned = re.sub(r"[^0-9a-zçğıöşü]+", " ", lowered)
    return re.sub(r"\s+", " ", cleaned).strip()


def _lexical_features(text: str) -> set[str]:
    feats: set[str] = set()
    for fold in (False, True):
        norm = normalize_turkish(text, ascii_fold=fold)
        for tok in norm.split():
            if len(tok) >= 2:
                feats.add(tok)
            if len(tok) >= 5:
                feats.add(tok[:5])
    return feats


def _finalize_ranking(raw_items: list[dict]) -> list[dict]:
    # Deterministic sort: descending score, ascending branch_name (independent of catalog order)
    ordered = sorted(raw_items, key=lambda x: (-x["score"], x["branch_name"]))
    for i, item in enumerate(ordered):
        item["status"] = "no_match" if item["score"] <= 0.0 else "matched"
        item["tied_with_next"] = (
            i + 1 < len(ordered) and ordered[i]["score"] == ordered[i + 1]["score"] and ordered[i]["score"] > 0.0
        )
    return ordered


def lexical_rank(query: str, catalog: Sequence[Mapping[str, str]]) -> list[dict]:
    q_feats = _lexical_features(query)
    scored = []
    for branch in catalog:
        doc_text = f"{branch['branch_name']} {branch['service_description_tr']}"
        d_feats = _lexical_features(doc_text)
        denom = len(q_feats) + len(d_feats)
        score = (2.0 * len(q_feats & d_feats) / denom) if denom > 0 else 0.0
        scored.append({"branch_name": branch["branch_name"], "score": round(score, 6)})
    return _finalize_ranking(scored)


class TfidfBaseline:
    """Fair Turkish TF-IDF baseline using word + char_wb n-grams fit strictly on catalog."""

    def __init__(self, catalog: Sequence[Mapping[str, str]]) -> None:
        self._branches = [b["branch_name"] for b in catalog]
        docs = [
            f"{normalize_turkish(b['branch_name'] + ' ' + b['service_description_tr'])} "
            f"{normalize_turkish(b['branch_name'] + ' ' + b['service_description_tr'], ascii_fold=True)}"
            for b in catalog
        ]
        self._word_vec = TfidfVectorizer(ngram_range=(1, 2), min_df=1)
        self._char_vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=1)
        w_mat = self._word_vec.fit_transform(docs)
        c_mat = self._char_vec.fit_transform(docs)
        self._doc_mat = hstack([w_mat, c_mat])

    def rank(self, query: str) -> list[dict]:
        q_norm = f"{normalize_turkish(query)} {normalize_turkish(query, ascii_fold=True)}"
        q_mat = hstack([self._word_vec.transform([q_norm]), self._char_vec.transform([q_norm])])
        sims = cosine_similarity(q_mat, self._doc_mat)[0]
        scored = [
            {"branch_name": self._branches[i], "score": round(float(sims[i]), 6)}
            for i in range(len(self._branches))
        ]
        return _finalize_ranking(scored)
