"""The written plan and a fingerprint of the plan and the code that decides a result."""
import hashlib
import json
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
PLAN = json.loads((HERE / "plan.json").read_text())


def fingerprint():
    h = hashlib.sha256()
    for f in [HERE / "plan.json", *sorted(HERE.glob("*.py"))]:
        h.update(f.name.encode() + b"\0" + f.read_bytes() + b"\0")
    return h.hexdigest()


def day(text):
    """Days since 1970."""
    return int(np.datetime64(text, "D").astype(np.int64))


def text(day_number):
    return str(np.datetime64(int(day_number), "D"))
