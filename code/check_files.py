"""Compares every file with SHA256SUMS. `--write` makes a new list."""
import hashlib
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
SKIP = {".git", ".venv", "__pycache__"}
now = {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(ROOT.rglob("*")) if p.is_file() and not SKIP & set(p.relative_to(ROOT).parts) and p.name != "SHA256SUMS"}
if "--write" in sys.argv:
    (ROOT / "SHA256SUMS").write_bytes("".join(f"{h}  {f}\n" for f, h in now.items()).encode("utf-8"))
listed = {f: h for h, f in (line.split("  ", 1) for line in (ROOT / "SHA256SUMS").read_text(encoding="utf-8").splitlines())}
bad = [f"{w}: {f}" for w, names in (("missing", listed.keys() - now.keys()), ("not listed", now.keys() - listed.keys()), ("changed", {f for f in now.keys() & listed.keys() if now[f] != listed[f]})) for f in sorted(names)]
print("\n".join(bad) or f"OK: {len(now)} files, none changed, none missing.")
sys.exit(bool(bad))
