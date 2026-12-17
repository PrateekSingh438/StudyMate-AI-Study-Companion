"""Sanitize a local paired run. Never publish queries, drafts or private sources."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from .cases_v1 import HELD, course


def report(path):
    data = json.loads(Path(path).read_text())
    digest = sha256(Path(__file__).with_name("cases_v1.py").read_text(encoding="utf8").encode()).hexdigest()
    if (data["version"], data["suite"], data["dataset"], data["offline"], data["human_review"]) != (
            1, "paired", digest, True, False):
        raise ValueError("Unrecognized input or labels")
    expected = Counter((f"{i}-{j}", arm, case.category) for i, names in enumerate(HELD, 1)
                       for j, case in enumerate(course(names, i%2)[1]) for arm in "ABCMD")
    rows = [r for r in data["rows"] if r["course"]]
    if Counter((r["id"], r["arm"], r["category"]) for r in rows) != expected:
        raise ValueError("Missing or duplicate trial")
    from .paired import COMPLEX, summarize
    summary = summarize(rows)
    if summary != data["summary"]:
        raise ValueError("Stale summary")
    output = {k: data[k] for k in ("version", "suite", "dataset", "offline", "human_review", "commit",
                                    "generated_at", "platform", "threads", "embed_rev", "rerank_rev",
                                    "seed", "prompt", "candidates", "floor")}
    output["summary"] = summary
    for arm in "ABCMD":
        group = [r for r in rows if r["arm"] == arm]
        summary[arm].update(
            complex_success=sum(r["success"] for r in group if r["category"] in COMPLEX),
            tool_matches=sum(r["permitted"] for r in group),
            peak_calls=max(r["usage"].get("calls", 0) for r in group),
            peak_tokens=max(r["usage"].get("tokens", 0) for r in group),
            failures_by_category=dict(Counter(r["category"] for r in group if not r["success"])))
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input")
    parser.add_argument("output")
    args = parser.parse_args()
    result = report(args.input)
    with open(args.output, "x", encoding="utf8") as out:
        json.dump(result, out, indent=2)
        out.write("\n")
