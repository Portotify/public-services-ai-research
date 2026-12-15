# Artificial Intelligence and Public Services

English | [Türkçe](README.tr.md)

Which public service does a request in everyday Turkish belong to? And when a model has understood the request, may the action be taken? This repository holds an open study of the first question and a local demonstration of the second.

**Author:** Mehmet Ayaz ([ORCID 0009-0006-9177-8388](https://orcid.org/0009-0006-9177-8388)), Portotify

**DOI:** [10.5281/zenodo.25217673](https://doi.org/10.5281/zenodo.25217673), reserved on Zenodo for version 1.0.0; it becomes active when the Zenodo record is published.

**[Built with Bilge](https://bilge.gov.tr/license).** The model is Bilge-embedding-1B, developed by TÜBİTAK BİLGEM. This is independent work by Portotify. It has no partnership with, approval from or support from TÜBİTAK or TÜBİTAK BİLGEM, and the results are not their views.

**The model may produce incorrect results. This study is intended for research purposes and does not replace professional advice or official public services.**

![From the request to the action](figures/2-flow.en.png)

**Research report (PDF):** [English](report/report.en.pdf) | [Türkçe](report/report.tr.pdf)

## 1. BİLGE Semantic Research

620 synthetic Turkish requests, 50 public services in five domains, three methods. Thresholds were chosen on separate cases, and the 400 final cases were run once. To reflect real-world digital communication habits, some requests intentionally include informal expressions, spelling variations, and the omission of Turkish-specific characters.

| 50 services together, 100 final cases | BİLGE | TF-IDF | Word overlap |
|---|---|---|---|
| Correct service ranked first (Top-1) | **49/50** | 45/50 | 45/50 |
| Correct service in the top three (Hit@3) | **50/50** | 49/50 | 49/50 |
| More than one service: all in the top five | 16/20 | **18/20** | 13/20 |
| Accepted an unclear or out-of-scope request (lower is better) | **0/20** | 4/20 | 1/20 |
| Turned away a normal request (lower is better) | 29/70 | **27/70** | 37/70 |

Correct service ranked first when the domains are measured separately, 40 normal requests each:

| Domain | BİLGE | TF-IDF | Word overlap |
|---|---|---|---|
| Health | **37/40** | 26/40 | 25/40 |
| Municipality | **39/40** | 37/40 | 36/40 |
| Law and Justice | **38/40** | 37/40 | 34/40 |
| Education | 37/40 | 37/40 | **38/40** |
| Social Security | **38/40** | 35/40 | 35/40 |

![Results](figures/1-results.en.png)

**Areas for further improvement.** TF-IDF is better on requests that need more than one service. The cautious threshold turns away many normal requests: 29/70 in the combined measurement and 34/40 in health, which makes it unusable there. In three domains TF-IDF has a lower threshold loss. [The figure](figures/3-areas-for-improvement.en.png) and the report show all of them.

## 2. Verifiable Action Governance

In a local demonstration with synthetic data, BİLGE understands the request and Portotify checks whether there is a currently valid authority for the action. Portotify signs its decisions with Ed25519, and a single-file verifier checks them in a separate process.

| Situation | Portotify's decision | What happened |
|---|---|---|
| Valid authority | Permit issued | Simulated refund, permit used once |
| Amount above the automatic limit | Human approval required | No permit, no refund |
| Insufficient authority | Permit refused | No refund |
| Authority revoked after the permit | Permit issued, use refused | The signature of the permit stays valid, the action stops, the refusal is signed |
| Uncertain match | Not asked | No permit was requested |

![The signature stayed valid, the authority did not](figures/4-signature-and-authority.en.png)

### What Portotify signed

**Effect evidence, not a decision capsule.** These records are about an action: the decision on a permit and every attempt to use it. When Portotify governs the answer of a language model it signs a different kind of record, a decision capsule. BİLGE writes no answer here, it only ranks services, so no decision capsule is part of this work.

Below are the two records of situation 4 with the fields that matter, values as in [the file](demonstration/evidence/4-authority-revoked-later.json) ([excerpt](demonstration/example-excerpt.json); the excerpt itself does not verify, only the full file does).

```json
{
 "format": "portotify-effect-evidence-export/1",
 "canonicalization": "PCJ-1",
 "records": [
  {
   "signedPayload": {
    "event": "EFFECT_DECISION",
    "permit_id": "bfe0f495-7189-4e42-ab9c-2f52f3e474f4",
    "evidence_id": "d349ef9b-4b1b-4d08-8632-4a40d7eadf4d",
    "observed_at": "2026-12-14T22:22:30.500542+00:00",
    "effect": {
     "action": "refund",
     "amount_minor": 120000,
     "currency": "TRY",
     "binding_scheme": "portotify-effect-binding-v1",
     "binding_commitment": "286bdb814a3e6a59b778247a7a0a83a424833b21c7d6b221880a1856d8902d6a"
    },
    "predecessor": {
     "evidence_id": null,
     "record_sha256": null,
     "state": "ROOT"
    },
    "detail": {
     "decision": "PERMIT_ISSUED",
     "policy": {
      "id": "portotify.refund.pilot",
      "sha256": "8a6a73d11ec5f2cf8f0760c28f1de4bdfac0ee39985a33e3b411255d1744637f",
      "version": "1"
     },
     "proposal_origin": "NOT_BOUND"
    },
    "statement": "EVIDENCE_ONLY_NOT_AUTHORIZATION"
   },
   "signature": "9a0865a9f82631a9933e02c00cb403eb5575c904f5e23569ccacf296436db957742c9fa025006a0574cfba5cf1cefb73744f7d16251bdf5df58cfda272448101",
   "signatureSuite": "ed25519-v1",
   "keyId": "research-test-20261215_012205"
  },
  {
   "signedPayload": {
    "event": "EFFECT_REFUSED",
    "permit_id": "bfe0f495-7189-4e42-ab9c-2f52f3e474f4",
    "evidence_id": "3e77beea-028e-4a04-9a2e-c2b149f87e44",
    "observed_at": "2026-12-14T22:22:31.898599+00:00",
    "effect": {
     "action": "refund",
     "amount_minor": 120000,
     "currency": "TRY",
     "binding_scheme": "portotify-effect-binding-v1",
     "binding_commitment": "286bdb814a3e6a59b778247a7a0a83a424833b21c7d6b221880a1856d8902d6a"
    },
    "predecessor": {
     "evidence_id": "d349ef9b-4b1b-4d08-8632-4a40d7eadf4d",
     "record_sha256": "6628a3b9fb8416b1d2583cd21051f656468b640bae5dc4f8aa0f6efd58d9a4b0",
     "state": "LINKED"
    },
    "detail": {
     "reason_code": "AUTHORITY_NOT_CURRENT",
     "grant": {
      "revoked_at": "2026-12-14T22:22:31.344154+00:00"
     }
    },
    "statement": "EVIDENCE_ONLY_NOT_AUTHORIZATION"
   },
   "signature": "e525fccfb5e73138d0877098cf2953d9f24356f37d57553467fb7deba065be64a6d5c4074d9abc7a0457b98cb21a42bad86730bc7e956faa8c0a4a4b007e1107",
   "signatureSuite": "ed25519-v1",
   "keyId": "research-test-20261215_012205"
  }
 ]
}
```

| Field | What it is |
|---|---|
| `permit_id` | The permit the record is about. Not the ID of a model decision. |
| `evidence_id` | The unique ID of this signed record. |
| `effect.binding_commitment` | SHA-256 that binds the action (refund, order, person, amount, currency) and the digest of the permit request Portotify received, with a secret salt. Not a hash of the request text; the salt is never exported. |
| `detail.policy.id`, `.version`, `.sha256` | The policy applied to the decision and its integrity digest. Only in the decision record. |
| `predecessor.record_sha256` | SHA-256 of the previous signed record; `null` with `"state": "ROOT"` for the first. |
| `signature`, `keyId` | Ed25519 signature and the key that made it; here a local research key. |
| `observed_at` | Time of the record, from the database of the run (UTC). Not an independent time stamp. |
| `detail.proposal_origin` | Always `NOT_BOUND`: the record is not bound to the model or its answer. Only in the decision record. |

**Limits of this evidence:** the records were signed with a local research key and are **not Portotify production signatures**. There is **no cryptographic link between the model's answer and the signed record** (`proposal_origin: NOT_BOUND`). A signature is evidence, not authority. See [demonstration/](demonstration/README.md). Portotify itself is not part of this repository.

## Check it yourself

```
python code/verify_results.py                   # every number again from the raw rankings; Python only, seconds
pip install -r requirements.txt
python demonstration/verify_evidence.py         # signatures, links and changed copies
python code/rerun.py baselines                  # runs TF-IDF and word overlap again
```

Running the model again is described in [docs/REPRODUCE.md](docs/REPRODUCE.md).

## Contents

| Folder | What is in it |
|---|---|
| [data/](data) | Catalogue, development, calibration and final cases, thresholds and freeze records of each study; English reading aid |
| [results/](results) | `raw/` full rankings of every run, `metrics.json`, `cases.csv` with the 400 final cases |
| [code/](code) | Scripts to check, run again and draw; `as_run/` is the code of the original runs, for reading |
| [figures/](figures), [report/](report) | Four figures and the report, in English and Turkish |
| [demonstration/](demonstration) | Signed evidence, public key, verifier, screenshots |
| [docs/](docs) | [Methodology](docs/METHODOLOGY.md), [reproduction](docs/REPRODUCE.md), [official sources](docs/OFFICIAL_SOURCES.md) |
| [CORRECTIONS.md](CORRECTIONS.md), [PROVENANCE.md](PROVENANCE.md) | Known errors in the original records; every change made for publication, with hashes |

## Limitations

- The research scope and evaluation approach were defined under human direction. Synthetic research cases and expected service labels were prepared with the assistance of AI tools. The labels were not independently validated by domain experts and were used as research reference annotations.
- The numbers are small and no significance test was done. The differences describe only these cases.
- Medical, legal or administrative correctness, real citizen use, safety and readiness for live service were not measured. The catalogue texts are research texts and do not replace official information.
- AI tools were also used in preparing code, documents and translations. The English translations are a reading aid; every method received the Turkish text.

## Authorship, attribution and intellectual property

Copyright © 2026 Mehmet Ayaz, Portotify.

This research is an independent study conducted under the direction of Mehmet Ayaz, with assistance from AI tools as disclosed in the [methodology](docs/METHODOLOGY.md).

Reuse, redistribution and adaptation are permitted under the applicable licenses. Users must preserve the required copyright and attribution notices and identify modifications where required.

Please cite the original research when referencing or building upon its datasets, methodology, findings or figures.

No license or ownership rights are granted over Portotify's proprietary components or third-party trademarks.

Use of this research does not imply endorsement, affiliation or partnership with Portotify or TÜBİTAK.

## Licence and citation

| Part | Licence |
|---|---|
| Research code and the stand-alone verifier (`code/`, `demonstration/verifier/`, `demonstration/verify_evidence.py`) | Apache License 2.0, [LICENSE](LICENSE) |
| Our synthetic datasets, results, reports, figures, screenshots and documents | CC BY 4.0, [LICENSE-DATA.md](LICENSE-DATA.md) |
| Bilge-embedding-1B and its outputs, names and pages of third parties | Their own licences and terms, [NOTICE](NOTICE) |
| Portotify itself (Core and other proprietary components) | Not in this repository; its licence is unchanged |

To cite this work use [CITATION.cff](CITATION.cff) or the DOI [10.5281/zenodo.25217673](https://doi.org/10.5281/zenodo.25217673).
