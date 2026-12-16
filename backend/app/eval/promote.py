"""Combine two reviewed offline results. Never overwrite a published snapshot."""
import json
from math import sqrt
from pathlib import Path
import sys


def interval(hits, n):
    """Descriptive Wilson interval. The single course prevents cluster inference."""
    p, z = hits / n, 1.96
    center = p + z*z / (2*n)
    delta = z * sqrt((p*(1-p) + z*z/(4*n)) / n)
    return [(center + sign*delta) / (1 + z*z/n) for sign in (-1, 1)]


def promote(historical, hybrid):
    result = {}
    for suite, path in [("historical", historical), ("hybrid", hybrid)]:
        data = json.loads(Path(path).read_text())
        if data["suite"] != suite or data["hashes"] != json.loads(Path(__file__).with_name("baseline.json").read_text()):
            raise ValueError("Unexpected suite or hashes")
        for row in data["runs"]:
            hits = sum(0 < r <= 3 for r in row["ranks"])
            row["hit_ci95"] = interval(hits, data["num_questions"])
        result[suite] = data
    with Path("../frontend/app/benchmark/results-v1.json").open("x") as out:
        json.dump(result, out, indent=2)


if __name__ == "__main__":
    promote(*sys.argv[1:])
