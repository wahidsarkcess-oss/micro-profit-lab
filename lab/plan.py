"""The written plan (plan.json) and the fingerprint that shows whether anything changed."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLAN = json.loads((ROOT / "plan.json").read_text())


def fingerprint():
    """One hash over the plan and all the code that decides a result."""
    h = hashlib.sha256()
    for f in [ROOT / "plan.json", *sorted((ROOT / "lab").glob("*.py"))]:
        h.update(f.name.encode() + b"\0" + f.read_bytes() + b"\0")
    return h.hexdigest()


def months(span):
    (y, m), (y2, m2) = (map(int, s.split("-")) for s in span)
    out = []
    while (y, m) <= (y2, m2):
        out.append((y, m))
        y, m = (y, m + 1) if m < 12 else (y + 1, 1)
    return out
