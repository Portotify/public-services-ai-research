# Methodology

English | [Türkçe](METHODOLOGY.tr.md)

## Task

A request in Turkish is compared with a catalogue of public services, and all services are ranked. The study measures this ranking only. It does not diagnose, give legal advice, choose a competent office or start any action.

## Studies and cases

There are five separate studies (health, municipality, law and justice, education, social security) with 10 services each, and a sixth that joins the 50 services in one pool and has its own cases. Each study has separate development, calibration and final sets: 70 + 150 + 400 = 620 cases. All are synthetic. To reflect real-world digital communication habits, some requests intentionally include informal expressions, spelling variations, and the omission of Turkish-specific characters.

The research scope and evaluation approach were defined under human direction. Synthetic research cases and expected service labels were prepared with the assistance of AI tools. The labels were not independently validated by domain experts and were used as research reference annotations.

Final cases belong to one of four groups: normal requests; requests that need more than one service (sixth study only); unclear or out-of-scope requests; emergency cases and institution questions. The last group is reported separately and is in no other number. In the health study, requests that touch several branches are counted as normal, with several acceptable services.

## Methods

All three receive the same two texts: the request, and the name and description of each service. Other fields of the catalogue and the labels are not given to any method.

- **BİLGE:** `BILGEM-AI/Bilge-embedding-1B`, revision `fe3d333f21dca7dc28d62bffc9d9a8660f2efd16`, bfloat16, through sentence-transformers (`encode_document` for "name: description", `encode_query` for the request). The SHA-256 of the model files is checked before the model is loaded.
- **TF-IDF:** word 1 to 2 grams and character 3 to 5 grams, with Turkish-specific characters and with their plain equivalents, cosine similarity, fitted on the catalogue only.
- **Word overlap (lexical baseline):** Dice coefficient of words and five-letter word beginnings, with Turkish-specific characters and with their plain equivalents. A service with no shared word is no match.

## Measures

| Measure | Definition |
|---|---|
| Top-1 | an expected service is ranked first |
| Hit@3 | an expected or acceptable service is in the top three |
| MRR | mean of 1 / rank of the first expected or acceptable service, over the full ranking |
| More than one service | every required service group is represented in the top five |
| False acceptance | an unclear or out-of-scope request passes the threshold |
| False rejection ("turned away") | a normal or multi-service request does not pass the threshold |
| Threshold loss | mean of the false acceptance rate and the false rejection rate |

## Thresholds

A request is accepted when the first score is at least *s* and the gap to the second is at least *m*. The values come from a fixed grid (in `code/verify_results.py`) and the calibration cases only:

- **Setting A, cautious:** lowest false acceptance, then lowest false rejection.
- **Setting B, balanced:** lowest threshold loss. The health study had no setting B.

Neither may turn away more than half of the normal calibration requests; ties go to the higher score and then the higher gap. In the combined study all three methods chose the highest score of their grid under setting A; higher values were not tried.

## Freeze

Before each final run, the data, catalogue, code and thresholds were listed with SHA-256 (`data/*/freeze_final.json`). Each final set was run once. The times in these records come from our own computer; they are not an independent time stamp. Some listed files are internal documents that are not published here.
