"""Checks the signed evidence of the demonstration. Needs Python 3.11+ and `cryptography`; no Portotify service, no network.

  python demonstration/verify_evidence.py

Each file goes to the stand-alone verifier in its own process, with the evidence file and the public key and nothing else. The verifier checks signatures and
links. It never says that an action is allowed. This script then reads the times inside the signed records of situation 4.
"""
import datetime
import json
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
TOOL, KEY = HERE / "verifier" / "verify_portotify_capsule.py", HERE / "evidence" / "research-test-key.TEST.pub"
RECORDS = {"1-valid-authority": 2, "2-human-approval-required": 1, "3-insufficient-authority": 1, "4-authority-revoked-later": 2, "4-authority-revoked-later.after-revocation": 1}


def verify(name, key=KEY):
    r = subprocess.run([sys.executable, "-I", "-B", str(TOOL), str(HERE / "evidence" / f"{name}.json"), str(key)], capture_output=True, text=True, encoding="utf-8")
    if r.returncode == 2:
        sys.exit(r.stderr.strip() or "the verifier could not start; is the `cryptography` package installed?")
    return r.returncode, r.stdout.splitlines()


ok = True
for name, n in RECORDS.items():
    code, lines = verify(name)
    good = code == 0 and lines == [f"SIGNATURES: VERIFIED ({n})", "CHAIN: COMPLETE", "AUTHORITY: NOT_EVALUATED"]
    ok &= good
    print("ok  " if good else "FAIL", f"{name}: {' | '.join(lines)}")
    if not name.endswith("after-revocation"):
        code, lines = verify(name + ".CHANGED-COPY")
        good = code == 1 and lines == ["FAILED: signature_mismatch"]
        ok &= good
        print("ok  " if good else "FAIL", f"{name}, copy with the amount changed by TRY 0.01: {' | '.join(lines)}")

records = [r["signedPayload"] for r in json.loads((HERE / "evidence/4-authority-revoked-later.json").read_text(encoding="utf-8"))["records"]]
at = datetime.datetime.fromisoformat
issued, expires, revoked, refused = at(records[0]["detail"]["issued_at"]), at(records[0]["detail"]["expires_at"]), at(records[1]["detail"]["grant"]["revoked_at"]), at(records[1]["observed_at"])
good = issued < revoked < refused < expires and records[1]["event"] == "EFFECT_REFUSED" and records[1]["detail"]["reason_code"] == "AUTHORITY_NOT_CURRENT"
ok &= good
print("ok  " if good else "FAIL", f"situation 4: permit issued {issued:%H:%M:%S}, authority revoked {revoked:%H:%M:%S}, use refused {refused:%H:%M:%S}; the permit itself was valid until {expires:%H:%M:%S} UTC")
print("OK. Signatures are evidence, not authority. The key is a local research key, not a Portotify production key." if ok else "FAILED")
sys.exit(not ok)
