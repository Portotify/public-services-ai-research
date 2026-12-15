# Demonstration: signed evidence

English | [Türkçe](README.tr.md)

Three processes ran at the same time on one computer: Bilge-embedding-1B, a small application, and an unmodified Portotify backend. People, orders and payments are synthetic and no money moved. This is a Portotify demonstration, not a TÜBİTAK product, and not part of the research measurements.

**The model may produce incorrect results. This study is intended for research purposes and does not replace professional advice or official public services.**

| File | Content |
|---|---|
| `example-excerpt.json` | Selected fields of the two records of situation 4, for reading; not signed, it does not verify |
| `outcomes.json` | What happened in the five situations, taken from the answers and the database of the run (14 December 2026, UTC) |
| `evidence/*.json` | The signed records as Portotify exported them, unchanged |
| `evidence/*.CHANGED-COPY.json` | The same files with the amount changed by TRY 0.01; they must fail |
| `evidence/4-authority-revoked-later.after-revocation.json` | The permit exported again after the authority was revoked; its signature still verifies |
| `evidence/research-test-key.TEST.pub` | Public key of the run |
| `verifier/verify_portotify_capsule.py` | The stand-alone verifier, one file, unchanged |
| `screenshots/` | The screen after situation 4, from a later run of the same demonstration with another key |

```
pip install -r requirements.txt
python demonstration/verify_evidence.py
python -I demonstration/verifier/verify_portotify_capsule.py demonstration/evidence/4-authority-revoked-later.json demonstration/evidence/research-test-key.TEST.pub
```

**Effect evidence, not a decision capsule.** These records are about an action: the decision on a permit and every attempt to use it. When Portotify governs the answer of a language model it signs a different kind of record, a decision capsule. BİLGE writes no answer here, it only ranks services, so no decision capsule is part of this work.

The fields are explained, with the real values of situation 4, in the [README](../README.md#what-portotify-signed).

`SIGNATURES: VERIFIED (2)`: both records were signed with this key and are unchanged. `CHAIN: COMPLETE`: the records **presented** are linked to each other. `AUTHORITY: NOT_EVALUATED`: the verifier never says that an action is allowed.

## What it does not show

- **Not a production signature.** The key was made in memory for this run and its private part was never stored. It is not the Portotify production key, and the evidence does not show a live service.
- **No link to the model.** There is no cryptographic link between BİLGE's answer and the signed record. The records say so themselves: `proposal_origin: NOT_BOUND`.
- A signature is evidence, not authority. It does not reveal a record that was not presented, and does not show that the order data is correct or that money moved. The times come from the database of the run.
- The approval by a person was not shown, because it needs the session of a verified person. The authority was revoked with Portotify's own registry function and not through its administration screen.
- The key file is here next to the evidence for convenience. For real evidence take the key from a separate, trusted place.

Portotify is proprietary and not part of this repository; the situations can be checked, but not run again, from here.
