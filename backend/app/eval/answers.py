"""End-to-end answer evaluation against a running StudyMate API.

Retrieval metrics say whether the right file was found. This measures what a
student sees: each question goes through the real chat endpoint (route, search,
draft, check, revise) and the final answer is classified.

    python -m app.eval.answers --api https://api.example --kb 12 \
        --questions app/eval/answers_template.jsonl --out answers.csv

Set STUDYMATE_TOKEN, or STUDYMATE_EMAIL and STUDYMATE_PASSWORD. Questions are
JSON lines: {"id", "question", "expect": "answer" | "refuse", "pages": [[file, page]]}.
"pages" is optional and lists pages a correct answer should cite.

Requests are paced (default 12 s apart) because the free model tier allows about
8,000 tokens a minute and a full answer with its check uses roughly 5,000. Every
run makes real model calls: keep the question set small and run it rarely.
The CSV has an empty "grade" column for a human to mark each answer correct,
partly correct or wrong; refusal and failure rates need no grading.
"""
import argparse
import csv
import json
import os
import statistics
import sys
import time
import uuid

import httpx

from ..rag.generator import NOT_FOUND_ANSWER

OUTCOMES = ("answered", "refused", "withheld", "failed")


def load(path):
    rows = []
    with open(path, encoding="utf-8") as handle:
        for n, line in enumerate(handle, 1):
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            row = json.loads(line)
            if row.get("expect") not in {"answer", "refuse"} or not row.get("question"):
                raise ValueError(f"{path}:{n} needs a question and expect=answer|refuse")
            row.setdefault("id", str(n))
            row["pages"] = [tuple(p) for p in row.get("pages", [])]
            rows.append(row)
    return rows


def classify(events):
    """Fold one run's SSE events into the fields the report needs."""
    done = next((e for e in events if e.get("type") == "done"), None)
    if done is None:
        error = next((e for e in events if e.get("type") == "error"), {})
        return dict(outcome="failed", error=error.get("code") or error.get("error") or "no done event",
                    answer="", verdict="", revised=False, cited=[])
    content = done.get("content")
    if content is None:  # v2 sends content only when it replaced the streamed text
        content = "".join(e.get("content", "") for e in events if e.get("type") == "token")
    verification = done.get("verification") or {}
    cited = [(c.get("source_file"), c.get("page")) for c in done.get("citations") or [] if c.get("used", True)]
    if verification.get("withheld"):
        outcome = "withheld"
    elif content.strip() == NOT_FOUND_ANSWER:
        outcome = "refused"
    else:
        outcome = "answered"
    return dict(outcome=outcome, error="", answer=content, verdict=verification.get("verdict", ""),
                revised=bool(verification.get("revised")), cited=cited)


def page_hit(row, result):
    if not row["pages"] or result["outcome"] != "answered":
        return None
    return any(tuple(c) in set(row["pages"]) for c in result["cited"])


def percentile(values, q):
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(q * (len(ordered) - 1)))]


def summarize(rows):
    """Rates over the graded set. Withheld counts as a refusal the student sees."""
    def rate(part, whole):
        return round(len(part) / len(whole), 3) if whole else None

    answerable = [r for r in rows if r["expect"] == "answer"]
    unanswerable = [r for r in rows if r["expect"] == "refuse"]
    no_answer = {"refused", "withheld"}
    hits = [r["page_hit"] for r in rows if r["page_hit"] is not None]
    totals = [r["total_s"] for r in rows if r["outcome"] != "failed"]
    firsts = [r["first_token_s"] for r in rows if r["first_token_s"] is not None]
    return {
        "questions": len(rows),
        "answerable": len(answerable),
        "unanswerable": len(unanswerable),
        "false_refusal_rate": rate([r for r in answerable if r["outcome"] in no_answer], answerable),
        "withheld_rate": rate([r for r in answerable if r["outcome"] == "withheld"], answerable),
        "correct_refusal_rate": rate([r for r in unanswerable if r["outcome"] in no_answer], unanswerable),
        "failure_rate": rate([r for r in rows if r["outcome"] == "failed"], rows),
        "verified_rate": rate([r for r in answerable if r["outcome"] == "answered" and r["verdict"] == "pass"],
                              answerable),
        "cited_page_hit_rate": round(sum(hits) / len(hits), 3) if hits else None,
        "first_token_p50_s": percentile(firsts, 0.5),
        "total_p50_s": percentile(totals, 0.5),
        "total_p95_s": percentile(totals, 0.95),
    }


def sign_in(client):
    token = os.environ.get("STUDYMATE_TOKEN")
    if token:
        return token
    email, password = os.environ.get("STUDYMATE_EMAIL"), os.environ.get("STUDYMATE_PASSWORD")
    if not (email and password):
        sys.exit("Set STUDYMATE_TOKEN, or STUDYMATE_EMAIL and STUDYMATE_PASSWORD.")
    res = client.post("/auth/login", data={"username": email, "password": password})
    res.raise_for_status()
    return res.json()["access_token"]


def ask(client, token, kb, question, timeout, model=None):
    """Run one question in a fresh conversation; return events and timings."""
    events, first, started = [], None, time.monotonic()
    body = dict(question=question, stream_version=2, request_id=uuid.uuid4().hex)
    if model:
        body["model"] = model
    headers = {"Authorization": f"Bearer {token}"}
    try:
        with client.stream("POST", f"/chat/{kb}", json=body, headers=headers, timeout=timeout) as res:
            if res.status_code != 200:
                res.read()
                return [{"type": "error", "code": f"http {res.status_code}"}], None, time.monotonic() - started
            for line in res.iter_lines():
                if not line.startswith("data:"):
                    continue
                event = json.loads(line[5:])
                if event.get("type") == "token" and first is None:
                    first = time.monotonic() - started
                events.append(event)
                if event.get("type") in {"done", "error", "cancelled"}:
                    break
    except (httpx.HTTPError, json.JSONDecodeError) as exc:
        events.append({"type": "error", "code": type(exc).__name__})
    return events, first, time.monotonic() - started


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--api", required=True)
    parser.add_argument("--kb", type=int, required=True)
    parser.add_argument("--questions", required=True)
    parser.add_argument("--out", default="answers.csv")
    parser.add_argument("--pace", type=float, default=12.0, help="seconds between questions")
    parser.add_argument("--timeout", type=float, default=120.0)
    parser.add_argument("--keep", action="store_true", help="keep the conversations the run creates")
    args = parser.parse_args()

    rows = load(args.questions)
    results = []
    with httpx.Client(base_url=args.api.rstrip("/")) as client:
        token = sign_in(client)
        headers = {"Authorization": f"Bearer {token}"}
        for i, row in enumerate(rows):
            if i:
                time.sleep(args.pace)
            events, first, total = ask(client, token, args.kb, row["question"], args.timeout)
            result = classify(events)
            result.update(first_token_s=round(first, 2) if first is not None else None, total_s=round(total, 2))
            result["page_hit"] = page_hit(row, result)
            results.append({**row, **result})
            print(f"[{i + 1}/{len(rows)}] {row['id']}: {result['outcome']} {result['verdict']} {total:.1f}s",
                  file=sys.stderr)
            started = next((e for e in events if e.get("type") == "run_started"), None)
            if started and not args.keep:
                client.delete(f"/chat/conversations/{started['conversation_id']}", headers=headers)

    with open(args.out, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["id", "expect", "outcome", "verdict", "revised", "page_hit", "first_token_s",
                         "total_s", "error", "question", "answer", "cited", "grade"])
        for r in results:
            writer.writerow([r["id"], r["expect"], r["outcome"], r["verdict"], r["revised"], r["page_hit"],
                             r["first_token_s"], r["total_s"], r["error"], r["question"], r["answer"],
                             "; ".join(f"{f} p{p}" for f, p in r["cited"]), ""])
    print(json.dumps(summarize(results), indent=2))


if __name__ == "__main__":
    main()
