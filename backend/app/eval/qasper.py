"""QASPER benchmark: retrieval on every test paper, end-to-end answers on a fixed
sample, both scored against expert annotations with the dataset's official evaluator.

QASPER (Dasigi et al., NAACL 2021; CC BY 4.0) has 1,451 test questions about 416
NLP papers. People who had read only a paper's title and abstract asked them; other
experts answered from the full text and marked the evidence paragraphs. Each paper
becomes its own course holding one PDF, printed from the dataset's text by headless
Edge or Chrome, so upload, PDF parsing, chunking, indexing, retrieval and the chat
agent all run unchanged.

Run from backend/ against a local API and a local database, never production:

    python -m app.eval.qasper download    # test split and official evaluator, checked by SHA-256
    python -m app.eval.qasper prepare     # PDFs, a text-fidelity check, the answer sample
    python -m app.eval.qasper ingest --api http://127.0.0.1:8010
    python -m app.eval.qasper retrieval   # part 1: every question, no model calls
    python -m app.eval.qasper answer --api http://127.0.0.1:8010   # part 2: resumable
    python -m app.eval.qasper judge       # grades from Qwen on Groq (another model family)
    python -m app.eval.qasper score       # official F1 and the summary
    python -m app.eval.qasper report      # one JSON with results and settings, for the repo
    python -m app.eval.qasper status      # how far each run has got

Part 2 asks the papers in one fixed random order, one question each: the first 100
(seed 438), then the other 316 (`grow` adds them once). Every prefix of that order
is a random sample, so `answer --max 30` a day grows the sample without changing
its design. A run measures one version of the app: `answer` refuses to continue
after a commit that changes backend/app, unless --accept-app-change records why
the change cannot alter answers. Otherwise start a new run with --run.

QASPER_DATABASE_URL names the local database the API uses. Start the API the way the
production image runs it: per-minute limits, two model threads, and the tokenizer
vocabulary. Without TIKTOKEN_CACHE_DIR the app counts bytes as tokens and clips each
source to about 55 words before drafting, which wrecks answers. Groq's own daily
quota per model is the only daily cap:

    DATABASE_URL=$QASPER_DATABASE_URL QUEUE_BACKEND=inline STORAGE_BACKEND=postgres \\
    PROVIDER_RPM=24 PROVIDER_TPM=8000 PROVIDER_RPD=5000 PROVIDER_TPD=1000000 \\
    TIKTOKEN_CACHE_DIR=model-cache/tiktoken OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 \\
    python -m uvicorn app.main:app --port 8010

Fill the vocabulary cache once with TIKTOKEN_CACHE_DIR set and
`python -c "import tiktoken; tiktoken.get_encoding('o200k_base')"`.

Each question waits for an empty one-minute provider window, so it is measured the
way a single student would see it. `answer --model` picks either chat model; with
GPT-OSS 120B the draft uses 120B and the check uses 20B, as in production. The run
stops when Groq keeps refusing, and resumes where it left off. Data and results stay
in backend/eval_data/qasper.
"""
import argparse
import hashlib
import html
import json
import os
import random
import re
import secrets
import shutil
import statistics
import string
import subprocess
import sys
import tempfile
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse

ARCHIVE = "https://qasper-dataset.s3.us-west-2.amazonaws.com/qasper-test-and-evaluator-v0.3.tgz"
FILES = {"qasper-test-v0.3.json": "6e29ad410e6e39aa1936017fb965b30a20eb2e7751997f55b97c9d281aa884e5",
         "qasper_evaluator.py": "781aba7cd8e524bef4f0a1b4bf3504e5b02cb1d8d5bf32a8f0a89dfa83e86bfe"}
SEED, SAMPLE, K = 438, 100, 5
EMAIL = "qasper-eval@example.com"
LOCAL = {"127.0.0.1", "localhost", "::1"}
NO_ANSWER = {"refused", "withheld"}
DONE = NO_ANSWER | {"answered"}
# The official baseline's scores as the dataset card reports them (fine-tuned LED, Longformer).
BASELINE = {"model": "official LED baseline (allenai/qasper-led-baseline)", "answer_f1": 33.63,
            "evidence_f1": 39.37, "source": "https://huggingface.co/datasets/allenai/qasper"}

DATA = Path(os.environ.get("QASPER_DIR") or Path(__file__).resolve().parents[2] / "eval_data" / "qasper")
RAW, PDFS, OUT = DATA / "raw" / "test", DATA / "pdfs", DATA / "results"
GOLD, EVALUATOR = RAW / "qasper-test-v0.3.json", RAW / "qasper_evaluator.py"
COURSES, SAMPLE_FILE = DATA / "courses.json", DATA / "sample.json"
ANSWERS, JUDGED, PIN, SUFFIX = OUT / "answers.jsonl", OUT / "judged.jsonl", OUT / "app.json", ""
ROOT = Path(__file__).resolve().parents[3]
# What the answers measure: the app and its model pins, not this harness or the website.
APP_PATHS = ["backend/app", ":(exclude)backend/app/eval", "backend/model-sha256.txt"]


def use_run(name):
    """Keep a second pass (another model on the same sample) in its own files."""
    global ANSWERS, JUDGED, PIN, SUFFIX
    SUFFIX = "" if name == "main" else "-" + re.sub(r"[^A-Za-z0-9.-]+", "-", name)
    ANSWERS, JUDGED, PIN = OUT / f"answers{SUFFIX}.jsonl", OUT / f"judged{SUFFIX}.jsonl", OUT / f"app{SUFFIX}.json"

CSS = ("@page {size: letter; margin: 0.8in;} body {font-family: 'Segoe UI', Arial, sans-serif; font-size: 10pt;"
       " line-height: 1.35;} h1 {font-size: 16pt;} h2 {font-size: 12pt; margin: 12pt 0 4pt;}"
       " h3 {font-size: 10.5pt; margin: 10pt 0 3pt;} p {margin: 0 0 6pt;}")


# --- Dataset ------------------------------------------------------------------

def tokens(text):
    return re.findall(r"[^\W_]+", text.lower())


def _norm(text):
    return " ".join(text.split())


def references(question):
    """The official evaluator's references: one per annotator, max taken over them."""
    refs = []
    for item in question["answers"]:
        a = item["answer"]
        if a["unanswerable"]:
            refs.append({"answer": "Unanswerable", "evidence": [], "type": "none"})
        elif a["extractive_spans"]:
            refs.append({"answer": ", ".join(a["extractive_spans"]), "evidence": a["evidence"], "type": "extractive"})
        elif a["free_form_answer"]:
            refs.append({"answer": a["free_form_answer"], "evidence": a["evidence"], "type": "abstractive"})
        elif a["yes_no"] is not None:
            refs.append({"answer": "Yes" if a["yes_no"] else "No", "evidence": a["evidence"], "type": "boolean"})
        else:
            raise ValueError(f"Annotation without an answer: {question['question_id']}")
    return refs


def answerability(refs):
    none = sum(r["type"] == "none" for r in refs)
    return "unanswerable" if none == len(refs) else "answerable" if not none else "mixed"


def units(paper):
    """Evidence-sized pieces of a paper in reading order: (kind, text)."""
    out = [("title", paper["title"]), ("abstract", paper["abstract"])]
    for section in paper["full_text"]:
        if section["section_name"]:
            out.append(("section", section["section_name"]))
        out += [("paragraph", p) for p in section["paragraphs"] if p.strip()]
    return out + [("float", "FLOAT SELECTED: " + f["caption"]) for f in paper["figures_and_tables"]]


def html_document(paper):
    e = html.escape
    body = [f"<h1>{e(paper['title'])}</h1>", "<h2>Abstract</h2>", f"<p>{e(paper['abstract'])}</p>"]
    for section in paper["full_text"]:
        # QASPER joins nested headings with ":::"; a printed paper shows only the last one.
        parts = [p.strip() for p in (section["section_name"] or "").split(":::")]
        if parts[-1]:
            tag = "h2" if len(parts) == 1 else "h3"
            body.append(f"<{tag}>{e(parts[-1])}</{tag}>")
        body += [f"<p>{e(p)}</p>" for p in section["paragraphs"] if p.strip()]
    if paper["figures_and_tables"]:
        body.append("<h2>Figures and tables</h2>")
        body += [f"<p>{e(f['caption'])}</p>" for f in paper["figures_and_tables"]]
    return (f"<!doctype html><html><head><meta charset='utf-8'><title>{e(paper['title'])}</title>"
            f"<style>{CSS}</style></head><body>{''.join(body)}</body></html>")


def printed_text(paper):
    """The words html_document puts on the page, for the fidelity check."""
    words = [paper["title"], "Abstract", paper["abstract"]]
    for section in paper["full_text"]:
        words.append((section["section_name"] or "").split(":::")[-1])
        words += section["paragraphs"]
    if paper["figures_and_tables"]:
        words += ["Figures and tables"] + [f["caption"] for f in paper["figures_and_tables"]]
    return " ".join(words)


def filename(paper):
    name = " ".join(re.sub(r"[^A-Za-z0-9 ,()-]+", " ", paper["title"]).split())[:100].strip()
    return (name or "paper") + ".pdf"


def sample_questions(data, size=SAMPLE, seed=SEED):
    """One question from each of `size` random papers, so no paper dominates."""
    rng = random.Random(seed)
    papers = rng.sample(sorted(data), size)
    return [{"paper": p, "id": rng.choice(data[p]["qas"])["question_id"]} for p in papers]


def extend_order(data, first, seed=SEED):
    """Every other paper in its own fixed random order, one random question each.

    `first` is a random ordered subset of the papers, so first + extension is one random
    permutation of them, and every prefix is one random question from each of n random
    papers: the sample can grow a few questions a day and keep the same design."""
    rng = random.Random(f"{seed}:extend")
    taken = {s["paper"] for s in first}
    rest = [p for p in sorted(data) if p not in taken]
    rng.shuffle(rest)
    return [{"paper": p, "id": rng.choice(data[p]["qas"])["question_id"]} for p in rest]


def ordered_sample():
    """Part 2's questions in the order they are asked."""
    saved = _read(SAMPLE_FILE, {"questions": []})
    return saved["questions"] + saved.get("extension", [])


def reached(order, finished):
    """How far down the order a run has got, and the questions it skipped on the way."""
    end = max((i + 1 for i, s in enumerate(order) if s["id"] in finished), default=0)
    return end, sum(s["id"] not in finished for s in order[:end])


def _grams(words, n=3):
    return {tuple(words[i:i + n]) for i in range(len(words) - n + 1)}


class Matcher:
    """Maps retrieved chunk text back to a paper's paragraphs by shared word trigrams.

    A chunk covers a paragraph when it holds at least half of the paragraph, or when
    at least half of the chunk comes from it (a piece of a long paragraph). Headings
    and very short units are never matched."""

    def __init__(self, paper):
        self.units = units(paper)
        self.index = {}
        for i, (_, text) in enumerate(self.units):
            self.index.setdefault(_norm(text), i)
        self.grams = [(i, g) for i, (kind, text) in enumerate(self.units)
                      if kind in ("paragraph", "float") and len(g := _grams(tokens(text))) >= 3]

    def locate(self, text):
        grams = _grams(tokens(text))
        if not grams:
            return set()
        found = set()
        for i, unit in self.grams:
            shared = len(unit & grams)
            if shared and (shared >= len(unit) / 2 or shared >= len(grams) / 2):
                found.add(i)
        return found

    def gold(self, evidence, kinds=("paragraph",)):
        found = set()
        for text in evidence:
            i = self.index.get(_norm(text))
            if i is not None and self.units[i][0] in kinds:
                found.add(i)
        return found

    def evidence(self, found, refs):
        """Unit text for the official evaluator, in the annotators' exact spelling."""
        spelled = {_norm(e): e for r in refs for e in r["evidence"]}
        return [spelled.get(_norm(self.units[i][1]), self.units[i][1]) for i in sorted(found)]


def retrieval_scores(mapped, golds):
    """mapped: paragraph sets for ranked chunks. golds: one set per annotator; best one counts."""
    found = set().union(*mapped) if mapped else set()
    best = dict(hit1=0.0, hit5=0.0, recall5=0.0, mrr=0.0)
    for gold in golds:
        first = next((rank for rank, hit in enumerate(mapped, 1) if hit & gold), None)
        best["hit1"] = max(best["hit1"], float(first == 1))
        best["hit5"] = max(best["hit5"], float(first is not None))
        best["mrr"] = max(best["mrr"], 1 / first if first else 0.0)
        best["recall5"] = max(best["recall5"], len(gold & found) / len(gold))
    return best


# --- Scoring helpers ----------------------------------------------------------

_CITE = re.compile(r"\s*\[S\d+\]")
# Typographic characters the model writes and a reader sees as plain hyphens, spaces and quotes.
_PLAIN = str.maketrans({"\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-", "\u2014": "-",
                        "\u00a0": " ", "\u202f": " ", "\u2009": " ", "\u2018": "'", "\u2019": "'",
                        "\u201c": '"', "\u201d": '"'})


def clean_answer(text):
    """Drop citation tags, markdown and typography, which the student reads past and F1 would count."""
    return _norm(re.sub(r"[*_`#>|]+", " ", _CITE.sub("", text.translate(_PLAIN))))


_PUNCTUATION = set(string.punctuation)


def _squad_normal(text):
    text = "".join(c for c in text.lower() if c not in _PUNCTUATION)
    return " ".join(re.sub(r"\b(a|an|the)\b", " ", text).split())


def token_f1(prediction, reference):
    """Same arithmetic as the official evaluator, kept here for confidence intervals."""
    p, r = _squad_normal(prediction).split(), _squad_normal(reference).split()
    same = sum((Counter(p) & Counter(r)).values())
    if not same:
        return 0.0
    precision, recall = same / len(p), same / len(r)
    return 2 * precision * recall / (precision + recall)


def bootstrap(values, reps=2000, seed=SEED):
    """95% percentile interval for the mean, resampling questions."""
    if not values:
        return None
    rng = random.Random(seed)
    means = sorted(statistics.fmean(rng.choices(values, k=len(values))) for _ in range(reps))
    return [round(means[int(0.025 * reps)], 4), round(means[int(0.975 * reps) - 1], 4)]


def parse_json(text):
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    start, end = text.find("{"), text.rfind("}")
    return json.loads(text[start:end + 1])


def percentile(values, q):
    ordered = sorted(v for v in values if v is not None)
    return round(ordered[min(len(ordered) - 1, round(q * (len(ordered) - 1)))], 2) if ordered else None


# --- Files --------------------------------------------------------------------

def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _read(path, default):
    return json.loads(Path(path).read_text(encoding="utf-8")) if Path(path).exists() else default


def _write(path, value):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(str(path) + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding="utf-8")
    temporary.replace(path)


def _append(path, row):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def _latest(path):
    rows = {}
    if Path(path).exists():
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                rows[row["id"]] = row
    return rows


def load_split():
    if not GOLD.exists() or _sha(GOLD) != FILES[GOLD.name]:
        sys.exit("Run `python -m app.eval.qasper download` first.")
    return json.loads(GOLD.read_text(encoding="utf-8"))


def download():
    import tarfile

    import httpx

    if all((RAW / name).exists() and _sha(RAW / name) == digest for name, digest in FILES.items()):
        print(f"Already downloaded to {RAW}")
        return
    RAW.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as directory:
        archive = Path(directory) / "qasper.tgz"
        with httpx.stream("GET", ARCHIVE, timeout=120) as response, open(archive, "wb") as out:
            response.raise_for_status()
            for block in response.iter_bytes():
                out.write(block)
        with tarfile.open(archive) as tar:
            for name in FILES:
                tar.extract(tar.getmember(name), RAW, filter="data")
    for name, digest in FILES.items():
        if _sha(RAW / name) != digest:
            (RAW / name).unlink()
            sys.exit(f"{name} does not match its recorded SHA-256")
    print(f"Saved the test split and official evaluator to {RAW}")


# --- Part 0: PDFs and the sample ----------------------------------------------

def _browser():
    for path in (os.environ.get("QASPER_BROWSER"),
                 r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                 r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
                 r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                 shutil.which("google-chrome"), shutil.which("chromium"), shutil.which("msedge")):
        if path and Path(path).exists():
            return path
    sys.exit("Install Edge or Chrome, or set QASPER_BROWSER.")


def _print_pdf(browser, paper_id, paper):
    """Print one paper with a throwaway browser profile, then check no words were lost."""
    import pypdf

    target = PDFS / f"{paper_id}.pdf"
    if not target.exists():
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as directory:
            page = Path(directory) / "paper.html"
            page.write_text(html_document(paper), encoding="utf-8")
            partial = Path(directory) / "paper.pdf"
            subprocess.run([browser, "--headless", "--disable-gpu", "--no-pdf-header-footer",
                            f"--user-data-dir={Path(directory) / 'profile'}", f"--print-to-pdf={partial}",
                            page.as_uri()], check=True, capture_output=True, timeout=180)
            shutil.move(partial, target)
    pages = pypdf.PdfReader(target).pages
    source = Counter(tokens(printed_text(paper)))
    lost = sum((source - Counter(tokens(" ".join(p.extract_text() or "" for p in pages)))).values())
    return paper_id, len(pages), lost / max(1, sum(source.values()))


def prepare(workers):
    data = load_split()
    PDFS.mkdir(parents=True, exist_ok=True)
    browser = _browser()
    fidelity = {}
    with ThreadPoolExecutor(workers) as pool:
        jobs = [pool.submit(_print_pdf, browser, pid, data[pid]) for pid in sorted(data)]
        for n, job in enumerate(jobs, 1):
            pid, pages, lost = job.result()
            fidelity[pid] = {"pages": pages, "lost": round(lost, 5)}
            if n % 50 == 0 or n == len(jobs):
                print(f"{n}/{len(jobs)} PDFs")
    _write(PDFS / "fidelity.json", fidelity)
    worst = max(fidelity.items(), key=lambda item: item[1]["lost"])
    print(f"Text fidelity: worst paper {worst[0]} lost {worst[1]['lost']:.3%} of its words")
    if not SAMPLE_FILE.exists():
        first = sample_questions(data)
        _write(SAMPLE_FILE, {"seed": SEED, "size": SAMPLE, "split_sha256": FILES[GOLD.name], "questions": first,
                             "extension_seed": f"{SEED}:extend", "extension": extend_order(data, first)})
    print(f"Sample of {SAMPLE} questions, then {len(data) - SAMPLE} more, in {SAMPLE_FILE}")


def grow():
    """Add the other papers to a sample made before the extension existed; the first stay as they are."""
    saved = _read(SAMPLE_FILE, None)
    if saved is None:
        sys.exit("No sample yet. Run prepare first.")
    if saved["split_sha256"] != FILES[GOLD.name]:
        sys.exit("The sample was drawn from another version of the test split.")
    if "extension" not in saved:
        saved["extension_seed"] = f"{SEED}:extend"
        saved["extension"] = extend_order(load_split(), saved["questions"])
        _write(SAMPLE_FILE, saved)
    print(f"{len(saved['questions'])} questions, then {len(saved['extension'])} more, in {SAMPLE_FILE}")


# --- The version under test ---------------------------------------------------

def _git(*args):
    result = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)
    if result.returncode:
        sys.exit(f"git {args[0]} failed: {result.stderr.strip()}")
    return result.stdout.strip()


def app_version():
    """The last commit that changed the app, or None while the app has uncommitted changes."""
    if _git("status", "--porcelain", "--", *APP_PATHS):
        return None
    return _git("log", "-1", "--format=%H", "--", *APP_PATHS)


def check_app(pin, current, started, note=None):
    """Keep a run on one version of the app: answers from two versions would blur the result."""
    if current is None:
        sys.exit("The app has uncommitted changes. A run measures a committed version: commit or stash them.")
    if pin and pin["app"] == current:
        return pin
    if pin is None and not started:
        return {"app": current, "since": time.strftime("%Y-%m-%d"), "changes": []}
    if not note:
        was = f"{pin['app'][:7]}" if pin else "an unrecorded version"
        sys.exit(f"This run's answers came from {was}; the app is now {current[:7]}. Start a new run with --run <name>, "
                 "or, if the change cannot alter answers, pass --accept-app-change \"why\".")
    pin = pin or {"app": None, "since": None, "changes": []}
    change = {"from": pin["app"], "to": current, "at": time.strftime("%Y-%m-%d"), "note": note}
    return {**pin, "app": current, "changes": pin["changes"] + [change]}


# --- Local API and database ---------------------------------------------------

def _local_db():
    """Point the app at the evaluation database before any app module reads settings."""
    url = os.environ.get("QASPER_DATABASE_URL", "")
    if urlparse(url).hostname not in LOCAL:
        sys.exit("Set QASPER_DATABASE_URL to the local evaluation database (localhost only).")
    os.environ["DATABASE_URL"] = url


def _local_api(url):
    if urlparse(url).hostname not in LOCAL:
        sys.exit("--api must be a local StudyMate API; this harness never calls production.")
    return url.rstrip("/")


def _token():
    """Sign in as the evaluation account, creating it on first use."""
    from ..auth import create_access_token, hash_password
    from ..database import SessionLocal
    from ..models import User

    with SessionLocal.begin() as db:
        user = db.query(User).filter_by(email=EMAIL).one_or_none()
        if user is None:
            user = User(email=EMAIL, hashed_password=hash_password(secrets.token_urlsafe(32)))
            db.add(user)
            db.flush()
            db.refresh(user)
        return create_access_token(user)


def _call(client, method, path, headers=None, **kwargs):
    for attempt in range(8):
        response = client.request(method, path, headers={"Authorization": f"Bearer {_token()}", **(headers or {})},
                                  **kwargs)
        if response.status_code != 429:
            response.raise_for_status()
            return response.json()
        time.sleep(min(60, 8 * (attempt + 1)))
    response.raise_for_status()


def ingest(api, which):
    import httpx

    _local_db()
    data, sample = load_split(), _read(SAMPLE_FILE, None)
    if sample is None:
        sys.exit("Run `python -m app.eval.qasper prepare` first.")
    first = [q["paper"] for q in sample["questions"]]
    order = first + ([p for p in sorted(data) if p not in set(first)] if which == "all" else [])
    courses = _read(COURSES, {})
    with httpx.Client(base_url=_local_api(api), timeout=180) as client:
        existing = {kb["name"]: kb["id"] for kb in _call(client, "GET", "/kb")}
        for n, pid in enumerate(order, 1):
            entry = courses.setdefault(pid, {})
            if entry.get("status") == "ready":
                continue
            entry.setdefault("kb", existing.get(f"QASPER {pid}"))
            if not entry["kb"]:
                entry["kb"] = _call(client, "POST", "/kb", json={"name": f"QASPER {pid}"})["id"]
                _write(COURSES, courses)
            if not entry.get("doc"):
                pdf = (PDFS / f"{pid}.pdf").read_bytes()
                doc = _call(client, "POST", f"/kb/{entry['kb']}/documents", data={"doc_type": "notes"},
                            files={"file": (filename(data[pid]), pdf, "application/pdf")},
                            headers={"Idempotency-Key": f"qasper-{pid}"})
                entry["doc"] = doc["id"]
                _write(COURSES, courses)
            started = time.monotonic()
            while True:
                doc = next(d for d in _call(client, "GET", f"/kb/{entry['kb']}/documents") if d["id"] == entry["doc"])
                if doc["status"] != "processing" or time.monotonic() - started > 900:
                    break
                time.sleep(2)
            entry.update(status=doc["status"], chunks=doc["num_chunks"], error=doc.get("error"))
            _write(COURSES, courses)
            print(f"[{n}/{len(order)}] {pid}: {doc['status']}, {doc['num_chunks']} chunks", flush=True)
    ready = sum(c.get("status") == "ready" for c in courses.values())
    print(f"{ready} of {len(courses)} courses ready")


# --- Part 1: retrieval ----------------------------------------------------------

def _variants():
    from ..config import settings
    from ..rag.retriever import retrieve
    from ..rag.store import keyword_search

    n = settings.retrieve_candidates

    def no_floor(kb, q):  # the reranker's ordering without its score floor
        floor = settings.rerank_score_floor
        settings.rerank_score_floor = float("-inf")
        try:
            return retrieve(kb, q, top_n=n, top_k=K)
        finally:
            settings.rerank_score_floor = floor

    return {  # "production" is exactly what the chat agent's search tool calls
        "production": lambda kb, q: retrieve(kb, q, top_n=n, top_k=K),
        "production_no_floor": no_floor,
        "hybrid_no_rerank": lambda kb, q: retrieve(kb, q, top_n=n, top_k=K, use_reranker=False),
        "dense_rerank": lambda kb, q: retrieve(kb, q, top_n=n, top_k=K, use_hybrid=False),
        "dense": lambda kb, q: retrieve(kb, q, top_n=n, top_k=K, use_hybrid=False, use_reranker=False),
        "keyword": lambda kb, q: keyword_search(kb, q, top_n=K),
    }


def retrieval(limit=None, only=None):
    """Score every variant, or with `only`, add those variants to the saved per-question rows."""
    _local_db()
    from ..config import settings

    data, courses = load_split(), _read(COURSES, {})
    variants = _variants()
    if only:
        unknown = set(only) - set(variants)
        if unknown:
            sys.exit(f"Unknown variants: {', '.join(sorted(unknown))}")
        variants = {name: variants[name] for name in only}
    saved = {}
    if only and (OUT / "retrieval.jsonl").exists():
        saved = {r["id"]: r for r in map(json.loads, (OUT / "retrieval.jsonl").read_text(encoding="utf-8").splitlines())}
    rows, skipped = [], Counter()
    for pid in sorted(data):
        course = courses.get(pid, {})
        matcher = Matcher(data[pid])
        for q in data[pid]["qas"]:
            golds = [g for g in (matcher.gold(r["evidence"]) for r in references(q)) if g]
            if not golds:
                skipped["no text evidence"] += 1
                continue
            if course.get("status") != "ready":
                skipped["course not ready"] += 1
                continue
            row = saved.get(q["question_id"], {"id": q["question_id"], "paper": pid})
            for name, run in variants.items():
                started = time.perf_counter()
                hits = run(course["kb"], q["question"])
                row[name] = {**retrieval_scores([matcher.locate(h["text"]) for h in hits], golds),
                             "returned": len(hits), "ms": round((time.perf_counter() - started) * 1000)}
            rows.append(row)
            if len(rows) % 100 == 0:
                print(f"{len(rows)} questions", flush=True)
            if limit and len(rows) >= limit:
                break
        if limit and len(rows) >= limit:
            break
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / "retrieval.jsonl", "w", encoding="utf-8") as handle:
        handle.writelines(json.dumps(r) + "\n" for r in rows)
    summary = {"split": "test", "questions": len(rows), "skipped": dict(skipped), "k": K,
               "candidates": settings.retrieve_candidates, "embed_model": settings.embed_model,
               "rerank_model": settings.rerank_model, "rerank_floor": settings.rerank_score_floor,
               "chunks": sum(c.get("chunks") or 0 for c in courses.values()), "variants": {}}
    for name in [v for v in _variants() if all(v in r for r in rows)]:
        part = {m: round(statistics.fmean(r[name][m] for r in rows), 4) for m in ("hit1", "hit5", "recall5", "mrr")}
        part.update({f"{m}_ci": bootstrap([r[name][m] for r in rows]) for m in ("hit5", "recall5")})
        part["empty"] = round(statistics.fmean(r[name]["returned"] == 0 for r in rows), 4)
        part["ms_p50"] = percentile([r[name]["ms"] for r in rows], 0.5)
        if name != "production":  # paired: same questions, so the difference has a tighter interval
            diff = [r["production"]["recall5"] - r[name]["recall5"] for r in rows]
            part["production_recall5_gain"] = round(statistics.fmean(diff), 4)
            part["production_recall5_gain_ci"] = bootstrap(diff)
        summary["variants"][name] = part
    _write(OUT / "retrieval.json", summary)
    print(json.dumps(summary, indent=2))


# --- Part 2: answers ------------------------------------------------------------

def _receipts(since):
    from ..database import SessionLocal
    from ..models import Budget

    with SessionLocal() as db:
        return sorted(db.query(Budget.window, Budget.used).filter(
            Budget.key.like("provider:%"), ~Budget.key.like("provider:check:%"), Budget.window > since).all())


def _wait_for_budget(daily=0, need=9000):
    """Start each question in an empty provider minute; optionally keep under a daily token cap."""
    while True:
        now = time.time()
        rows = _receipts(now - 86400)
        used = sum(u for _, u in rows)
        if daily and used + need > daily:
            freed, wake = 0, now + 1800
            for window, spent in rows:
                freed += spent
                if used - freed + need <= daily:
                    wake = window + 86401
                    break
            print(f"Daily quota: {used:,} of {daily:,} tokens used. Resuming at "
                  f"{time.strftime('%a %H:%M', time.localtime(wake))}.", flush=True)
            time.sleep(max(30, wake - now))
            continue
        recent = [w for w, _ in rows if w > now - 60]
        if not recent:
            return
        time.sleep(max(1, max(recent) + 61 - now))


def _sources(citations):
    """Full text of every chunk shown to the model, read from the local database."""
    from sqlalchemy import tuple_

    from ..database import SessionLocal
    from ..models import Chunk

    keys = [(c["doc_id"], c["index_version"], c["chunk_index"]) for c in citations]
    if not keys:
        return []
    with SessionLocal() as db:
        text = {(c.doc_id, c.index_version, c.chunk_index): c.text for c in db.query(Chunk).filter(
            tuple_(Chunk.doc_id, Chunk.index_version, Chunk.chunk_index).in_(keys))}
    return [{"tag": c["tag"], "used": bool(c.get("used", True)), "text": text.get(k, "")}
            for c, k in zip(citations, keys)]


def answer(api, daily, most, timeout, model, accept=None):
    import httpx

    from .answers import ask, classify

    _local_db()
    data, courses = load_split(), _read(COURSES, {})
    sample = ordered_sample()
    questions = {q["question_id"]: q for p in data.values() for q in p["qas"]}
    tries = Counter(json.loads(line)["id"] for line in ANSWERS.read_text(encoding="utf-8").splitlines()
                    if line.strip()) if ANSWERS.exists() else Counter()
    pin = check_app(_read(PIN, None), app_version(), bool(tries), accept)
    _write(PIN, pin)
    # An answer whose check could not run (verdict "unavailable") is asked again on the next run.
    finished = {i for i, row in _latest(ANSWERS).items() if row["outcome"] in DONE and row["verdict"] != "unavailable"}
    todo = [s for s in sample if s["id"] not in finished and tries[s["id"]] < 4]
    missing = [s["paper"] for s in todo[:most] if courses.get(s["paper"], {}).get("status") != "ready"]
    if missing:
        sys.exit(f"{len(missing)} sampled papers are not indexed yet. Run ingest first.")
    print(f"{len(finished)} of {len(sample)} answered; {len(todo)} to go. App {pin['app'][:7]}.", flush=True)
    limited, unchecked, asked = 0, 0, 0
    with httpx.Client(base_url=_local_api(api)) as client:
        for s in todo:
            if most is not None and asked >= most:
                break
            question = questions[s["id"]]["question"]
            while True:
                _wait_for_budget(daily)
                started = time.time()
                events, first, total = ask(client, _token(), courses[s["paper"]]["kb"], question, timeout, model)
                result = classify(events)
                run = next((e for e in events if e.get("type") == "run_started"), None)
                if run:
                    client.delete(f"/chat/conversations/{run['conversation_id']}",
                                  headers={"Authorization": f"Bearer {_token()}"})
                if result["error"] not in ("provider_limited", "http 429"):
                    break
                limited += 1
                if limited >= 3:  # the per-minute window was empty, so this is the daily quota
                    print("Groq refused three times in a row: today's quota looks spent. Run again later.")
                    return
                print("Rate limited; waiting a minute.", flush=True)
                time.sleep(65)
            limited, asked = 0, asked + 1
            done = next((e for e in events if e.get("type") == "done"), {})
            spent = sum(u for w, u in _receipts(started - 1))
            row = {"id": s["id"], "paper": s["paper"], "model": model or "default", "app": pin["app"],
                   "outcome": result["outcome"], "error": result["error"],
                   "verdict": result["verdict"], "revised": result["revised"], "answer": result["answer"],
                   "sources": _sources(done.get("citations") or []), "tokens": spent,
                   "first_token_s": round(first, 2) if first is not None else None, "total_s": round(total, 2),
                   "at": time.strftime("%Y-%m-%dT%H:%M:%S")}
            _append(ANSWERS, row)
            print(f"{s['id']}: {row['outcome']} {row['verdict'] or ''} {total:.0f}s {spent:,} tokens", flush=True)
            unchecked = unchecked + 1 if row["verdict"] == "unavailable" else 0
            if unchecked >= 2:
                print("Two answers in a row could not be checked: the checking model's quota looks spent.")
                return
    left = len(sample) - len({i for i, r in _latest(ANSWERS).items() if r["outcome"] in DONE})
    print(f"Asked {asked} this time; {left} questions left." if left else "All sampled questions answered.")


# --- Judge ------------------------------------------------------------------------

# The default grader is Qwen on Groq: another model family than the GPT-OSS models that answer, and
# a free quota (100 requests a day) that fits one grading call per answer. Gemini's free tier
# allows 20 requests a day per model.
JUDGES = {"groq": ("https://api.groq.com/openai/v1/", "GROQ_API_KEY", "qwen/qwen3.8-27b"),
          "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai/", "GEMINI_API_KEY", "gemini-3.6-flash")}

EXTRACT = ("Question: {question}\n\nLong answer:\n{answer}\n\nRewrite the long answer as the shortest complete "
           "answer to the question: Yes or No for a yes/no question; for a question asking for names, numbers or "
           "items, those words copied from the long answer; for a how or why question, one sentence. Write "
           "Unanswerable if the long answer says the information is not available. Add nothing it does not say. "
           'Reply with JSON: {{"short_answer": "..."}}')
GRADE = ("Question about a research paper: {question}\n\nReference answers from expert annotators (matching any one "
         "is enough):\n{references}\n\nCandidate answer:\n{answer}\n\nGrade the candidate.\n"
         "correct: it gives the same answer as at least one reference; wording may differ and extra correct detail "
         "is fine.\npartial: it has part of a reference answer but misses a key part or adds a wrong claim.\n"
         "incorrect: it gives a different answer, contradicts the references, or does not answer. If every reference "
         "is Unanswerable, the candidate is correct only if it says the paper does not give this.\n"
         'Reply with JSON: {{"grade": "correct" | "partial" | "incorrect", "reason": "one sentence"}}')


def _key(name):
    if os.environ.get(name):
        return os.environ[name]
    from dotenv import dotenv_values

    value = dotenv_values(Path(__file__).resolve().parents[2] / ".env").get(name)
    if not value:
        sys.exit(f"Add {name} to backend/.env.")
    return value


def _complete(client, provider, model, key, prompt):
    body = {"model": model, "messages": [{"role": "user", "content": prompt}], "reasoning_effort": "low",
            "response_format": {"type": "json_object"}}
    if "qwen" in model:
        body.update(temperature=0, reasoning_effort="none")
    elif provider == "groq":
        body.update(temperature=0, include_reasoning=False)
    import httpx

    for attempt in range(7):
        try:
            response = client.post("chat/completions", json=body, headers={"Authorization": f"Bearer {key}"})
        except httpx.TransportError:  # an overloaded model can hold the connection past the timeout
            time.sleep(min(600, 30 * 2 ** attempt))
            continue
        if response.status_code == 400 and "response_format" in body:
            body.pop("response_format")  # older OpenAI-compatible layers reject JSON mode
            continue
        if response.status_code == 429 or response.status_code >= 500:
            time.sleep(min(600, 30 * 2 ** attempt))
            continue
        response.raise_for_status()
        return parse_json(response.json()["choices"][0]["message"]["content"])
    sys.exit("The judge is rate limited. Run judge again later; finished grades are kept.")


def judge(provider, model, pace, workers, extract):
    import threading

    import httpx

    base, variable, default = JUDGES[provider]
    model, key = model or default, _key(variable)
    data = load_split()
    questions = {q["question_id"]: q for p in data.values() for q in p["qas"]}
    graded = _latest(JUDGED)
    todo = [r for i, r in _latest(ANSWERS).items() if r["outcome"] in DONE and i not in graded]
    print(f"{len(graded)} graded; {len(todo)} to go with {model}.", flush=True)
    lock = threading.Lock()

    def grade_one(client, row):
        q = questions[row["id"]]
        refs = references(q)
        if row["outcome"] in NO_ANSWER:  # a refusal is right exactly when an annotator found no answer
            record = {"id": row["id"], "short": "Unanswerable", "by": "rule",
                      "grade": "correct" if any(r["type"] == "none" for r in refs) else "incorrect"}
        else:
            text = clean_answer(row["answer"])
            short = {}
            if extract:  # a separate call that never sees the references
                short = _complete(client, provider, model, key, EXTRACT.format(question=q["question"], answer=text))
                time.sleep(pace)
            listed = "\n".join(f"- {r['answer']}" for r in refs)
            grade = _complete(client, provider, model, key,
                              GRADE.format(question=q["question"], references=listed, answer=text))
            time.sleep(pace)
            verdict = str(grade.get("grade", "")).lower()
            record = {"id": row["id"], "short": str(short.get("short_answer", "")).strip() or None, "by": model,
                      "grade": verdict if verdict in ("correct", "partial", "incorrect") else "invalid",
                      "reason": grade.get("reason", "")}
        with lock:
            _append(JUDGED, record)
            print(f"{row['id']}: {record['grade']}", flush=True)

    with httpx.Client(base_url=base, timeout=120) as client, ThreadPoolExecutor(workers) as pool:
        for job in [pool.submit(grade_one, client, row) for row in todo]:
            job.result()


# --- Score ------------------------------------------------------------------------

def _official(predictions, gold, text_only):
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "predictions.jsonl"
        path.write_text("".join(json.dumps(p) + "\n" for p in predictions), encoding="utf-8")
        result = subprocess.run([sys.executable, "-I", "-X", "utf8", str(EVALUATOR), "--predictions", str(path),
                                 "--gold", str(gold)] + (["--text_evidence_only"] if text_only else []),
                                capture_output=True, text=True, check=True)
    return json.loads(result.stdout)


def score():
    data = load_split()
    sample = ordered_sample()
    answered, graded = _latest(ANSWERS), _latest(JUDGED)
    rows, gold = [], {}
    for s in sample:  # only finished questions are scored, so an interim score stays meaningful
        a, j = answered.get(s["id"], {}), graded.get(s["id"], {})
        if a.get("outcome") not in DONE:
            continue
        paper = data[s["paper"]]
        q = next(q for q in paper["qas"] if q["question_id"] == s["id"])
        gold[s["paper"]] = {**paper, "qas": [q]}
        refs, matcher, sources = references(q), Matcher(paper), a.get("sources", [])
        raw = "Unanswerable" if a["outcome"] in NO_ANSWER else clean_answer(a["answer"])
        shown = [matcher.locate(x["text"]) for x in sources]
        cited = set().union(*(m for m, x in zip(shown, sources) if x["used"]))
        golds = [g for g in (matcher.gold(r["evidence"]) for r in refs) if g]
        rows.append({"id": s["id"], "model": a.get("model", "default"), "kind": answerability(refs),
                     "outcome": a["outcome"], "verdict": a["verdict"],
                     "raw": raw, "short": (j.get("short") or raw) if a["outcome"] == "answered" else raw,
                     "evidence": matcher.evidence(cited, refs) if a["outcome"] == "answered" else [],
                     "grade": j.get("grade"), "refs": refs, "tokens": a.get("tokens"),
                     "first_token_s": a.get("first_token_s"), "total_s": a.get("total_s"),
                     "retrieval": retrieval_scores(shown, golds) if golds else None,
                     "f1": max(token_f1(raw, ref["answer"]) for ref in refs)})
    if not rows:
        sys.exit("No finished answers yet. Run answer first.")
    OUT.mkdir(parents=True, exist_ok=True)
    gold_path = OUT / f"gold-sample{SUFFIX}.json"
    gold_path.write_text(json.dumps(gold), encoding="utf-8")
    official = {}
    extracted = any(j.get("short") and j.get("by") != "rule" for j in graded.values())
    for name in ("raw", "short") if extracted else ("raw",):
        predictions = [{"question_id": r["id"], "predicted_answer": r[name], "predicted_evidence": r["evidence"]}
                       for r in rows]
        official[name] = _official(predictions, gold_path, False)
        official[name]["Evidence F1 (text only)"] = _official(predictions, gold_path, True)["Evidence F1"]
        mine = [max(token_f1(r[name], ref["answer"]) for ref in r["refs"]) for r in rows]
        if abs(statistics.fmean(mine) - official[name]["Answer F1"]) > 1e-9:
            raise RuntimeError("Local F1 disagrees with the official evaluator")
        official[name]["Answer F1 CI"] = bootstrap(mine)

    def rate(part, whole):
        return round(len(part) / len(whole), 4) if whole else None

    points = {"correct": 1.0, "partial": 0.5, "incorrect": 0.0}
    judged = [r for r in rows if r["grade"] in points]
    answerable = [r for r in rows if r["kind"] == "answerable"]
    unanswerable = [r for r in rows if r["kind"] == "unanswerable"]
    shown = [r for r in rows if r["outcome"] == "answered"]
    found = [r["retrieval"] for r in rows if r["retrieval"]]
    end, gaps = reached(sample, {r["id"] for r in rows})
    summary = {
        "split": "test", "scored": len(rows), "sample": len(sample), "reached": end, "gaps": gaps,
        "ungraded": len(rows) - len(judged), "seed": SEED, "app": _read(PIN, None),
        "kinds": dict(Counter(r["kind"] for r in rows)),
        "outcomes": dict(Counter(r["outcome"] for r in rows)),
        "official": official, "published_baseline": BASELINE,
        "judge": {"by": sorted({j.get("by") for j in graded.values()} - {"rule"}), "graded": len(judged),
                  "grades": dict(Counter(r["grade"] for r in judged)),
                  "score": round(statistics.fmean(points[r["grade"]] for r in judged), 4) if judged else None,
                  "score_ci": bootstrap([points[r["grade"]] for r in judged]),
                  "correct": rate([r for r in judged if r["grade"] == "correct"], judged),
                  "by_kind": {k: rate([r for r in judged if r["kind"] == k and r["grade"] == "correct"],
                                      [r for r in judged if r["kind"] == k]) for k in ("answerable", "unanswerable", "mixed")}},
        "refusals": {"false_refusal_rate": rate([r for r in answerable if r["outcome"] in NO_ANSWER], answerable),
                     "withheld_rate": rate([r for r in answerable if r["outcome"] == "withheld"], answerable),
                     "correct_refusal_rate": rate([r for r in unanswerable if r["outcome"] in NO_ANSWER], unanswerable)},
        "verification": dict(Counter(r["verdict"] or "none" for r in shown)),
        "retrieval_on_sample": {m: round(statistics.fmean(f[m] for f in found), 4) for m in ("hit5", "recall5")}
        if found else None,
        "latency_s": {"first_token_p50": percentile([r["first_token_s"] for r in rows], 0.5),
                      "total_p50": percentile([r["total_s"] for r in rows], 0.5),
                      "total_p95": percentile([r["total_s"] for r in rows], 0.95)},
        "tokens_per_question": {"mean": round(statistics.fmean(t)) if (t := [r["tokens"] for r in rows if r["tokens"]]) else None,
                                "p50": percentile(t, 0.5) if t else None},
    }
    summary["by_model"] = {}
    for model in sorted({r["model"] for r in rows}):
        part = [r for r in rows if r["model"] == model]
        marks = [points[r["grade"]] for r in part if r["grade"] in points]
        summary["by_model"][model] = {
            "questions": len(part), "outcomes": dict(Counter(r["outcome"] for r in part)),
            "answer_f1_raw": round(statistics.fmean(max(token_f1(r["raw"], x["answer"]) for x in r["refs"]) for r in part), 4),
            **({"answer_f1_short": round(statistics.fmean(max(token_f1(r["short"], x["answer"]) for x in r["refs"])
                                                         for r in part), 4)} if extracted else {}),
            "judge_score": round(statistics.fmean(marks), 4) if marks else None, "judge_score_ci": bootstrap(marks)}
    summary["questions"] = [{"id": r["id"], "model": r["model"], "kind": r["kind"], "outcome": r["outcome"],
                             "verdict": r["verdict"] or None, "grade": r["grade"], "answer_f1": round(r["f1"], 4),
                             "hit5": r["retrieval"]["hit5"] if r["retrieval"] else None,
                             "tokens": r["tokens"], "total_s": r["total_s"]} for r in rows]
    _write(OUT / f"answers-summary{SUFFIX}.json", summary)
    import csv

    pool = [r for r in judged if r["outcome"] == "answered"]
    review = random.Random(SEED).sample(pool, min(25, len(pool)))
    with open(OUT / f"judge-review{SUFFIX}.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["id", "question", "references", "answer", "short", "judge", "your_grade"])
        questions = {q["question_id"]: q["question"] for p in data.values() for q in p["qas"]}
        for r in review:
            writer.writerow([r["id"], questions[r["id"]], " | ".join(x["answer"] for x in r["refs"]),
                             r["raw"], r["short"], r["grade"], ""])
    print(json.dumps({k: v for k, v in summary.items() if k != "questions"}, indent=2))


SITE = Path(__file__).resolve().parents[3] / "frontend" / "app" / "benchmark" / "qasper-v1.json"
GRADE_POINTS = {"correct": 1.0, "partial": 0.5, "incorrect": 0.0}


def site_summary(retrieval_rows, retrieval_summary, answers):
    """The numbers the website's benchmark page shows, all derived from the published results."""
    variants = {name: {k: part[k] for k in ("hit1", "hit5", "recall5", "mrr", "empty", "hit5_ci")}
                for name, part in retrieval_summary["variants"].items() if name != "dense_rerank"}

    def paired(better, metric="hit5"):
        diff = [r[better][metric] - r["production"][metric] for r in retrieval_rows]
        return {"mean": round(statistics.fmean(diff), 4), "ci": bootstrap(diff)}

    retrieval = {"questions": retrieval_summary["questions"], "skipped": sum(retrieval_summary["skipped"].values()),
                 "chunks": retrieval_summary["chunks"], "candidates": retrieval_summary["candidates"],
                 "floor": retrieval_summary["rerank_floor"], "variants": variants,
                 "hit5_gain_without_rerank": paired("hybrid_no_rerank")}
    if "production_no_floor" in variants:
        retrieval["hit5_gain_without_floor"] = paired("production_no_floor")
        retrieval["cut_short_by_floor"] = sum(r["production"]["returned"] < r["production_no_floor"]["returned"]
                                              for r in retrieval_rows)
    runs = {}
    for name, summary in answers.items():
        qs = summary["questions"]
        answered = [q for q in qs if q["outcome"] == "answered"]
        answerable = [q for q in qs if q["kind"] == "answerable"]
        unanswerable = [q for q in qs if q["kind"] == "unanswerable"]
        refused = [q for q in answerable if q["outcome"] in NO_ANSWER]
        raw = summary["official"]["raw"]
        model = next(iter(summary["by_model"]))
        runs[model.split("/")[-1]] = {
            "model": model, "scored": summary["scored"], "sample": summary["sample"],
            "reached": summary.get("reached", summary["scored"]), "gaps": summary.get("gaps", 0),
            "grades": {g: summary["judge"]["grades"].get(g, 0) for g in GRADE_POINTS},
            "score": summary["judge"]["score"], "score_ci": summary["judge"]["score_ci"],
            "answered": {"total": len(answered), **{g: sum(q["grade"] == g for q in answered) for g in GRADE_POINTS},
                         "passed_check": sum(q["verdict"] == "pass" for q in answered),
                         "wrong_passed_check": sum(q["grade"] == "incorrect" and q["verdict"] == "pass" for q in answered)},
            "refused": {"total": sum(q["outcome"] in NO_ANSWER for q in qs),
                        **{g: sum(q["outcome"] in NO_ANSWER and q["grade"] == g for q in qs) for g in ("correct", "incorrect")}},
            "refused_answerable": {"refused": len(refused), "of": len(answerable),
                                   "evidence_shown": sum((q.get("hit5") or 0) > 0 for q in refused)},
            "refused_unanswerable": {"refused": sum(q["outcome"] in NO_ANSWER for q in unanswerable),
                                     "of": len(unanswerable)},
            "answer_f1": round(raw["Answer F1"], 4), "answer_f1_ci": raw.get("Answer F1 CI"),
            "answer_f1_by_type": {k: round(v, 4) for k, v in raw["Answer F1 by type"].items() if k != "none"},
            "evidence_f1": round(raw["Evidence F1"], 4), "evidence_f1_text": round(raw["Evidence F1 (text only)"], 4),
            "hit5_sample": summary["retrieval_on_sample"]["hit5"], "latency_s": summary["latency_s"],
            "tokens_mean": summary["tokens_per_question"]["mean"],
        }
    out = {"retrieval": retrieval, "answers": runs, "baseline": BASELINE}
    if len(runs) == 2:  # both models on the questions both answered: the only fair comparison
        a, b = ({q["id"]: GRADE_POINTS[q["grade"]] for q in s["questions"]} for s in answers.values())
        shared = sorted(a.keys() & b.keys())
        out["paired"] = {"questions": len(shared),
                         **{name: round(statistics.fmean(g[i] for i in shared), 3)
                            for name, g in zip(runs, (a, b))}} if shared else None
    return out


def report(force):
    """Publish one JSON with the results, settings and commit: ids and scores, no paper text."""
    from ..config import settings

    target = Path(__file__).parent / "qasper-v1.json"
    if target.exists() and not force:
        sys.exit(f"{target.name} exists. A new result needs a new version, or pass --force.")
    retrieval_rows = [json.loads(line) for line in (OUT / "retrieval.jsonl").read_text(encoding="utf-8").splitlines()]
    answers = {}
    for path in sorted(OUT.glob("answers-summary*.json")):
        answers[path.stem.removeprefix("answers-summary").lstrip("-") or "main"] = _read(path, None)
    commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    head = {"version": 1, "commit": commit, "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "dataset": {"name": "QASPER", "version": "0.3", "split": "test", "license": "CC BY 4.0",
                        "sha256": FILES[GOLD.name], "papers": len(_read(COURSES, {})),
                        "questions": sum(len(p["qas"]) for p in load_split().values())}}
    _write(target, {
        **head,
        "settings": {"chunk_words": 220, "overlap_words": 40, "embed_model": settings.embed_model,
                     "rerank_model": settings.rerank_model, "candidates": settings.retrieve_candidates,
                     "top_k": settings.retrieve_top_k, "rerank_floor": settings.rerank_score_floor,
                     "dedup_jaccard": settings.dedup_jaccard, "contextual_embeddings": settings.contextual_embeddings,
                     "provider_rpm": 24, "provider_tpm": 8000, "seed": SEED},
        "retrieval": _read(OUT / "retrieval.json", None),
        "retrieval_questions": [{"id": r["id"], **{m: r["production"][m] for m in ("hit1", "hit5", "recall5", "mrr")}}
                                for r in retrieval_rows],
        "answers": answers,
    })
    print(f"Wrote {target}")
    if SITE.parent.is_dir():
        _write(SITE, {**head, **site_summary(retrieval_rows, _read(OUT / "retrieval.json", None), answers)})
        print(f"Wrote {SITE}")


def status():
    """One line per run, from the last `score`: how far it has got and where its score stands."""
    today = time.strftime("%Y-%m-%d")
    for path in sorted(OUT.glob("answers-summary*.json")):
        s, name = _read(path, None), path.stem.removeprefix("answers-summary").lstrip("-") or "main"
        rows = _latest(OUT / f"answers{path.stem.removeprefix('answers-summary')}.jsonl").values()
        new = sum(r.get("at", "").startswith(today) and r["outcome"] in DONE for r in rows)
        j, f1 = s["judge"], s["official"]["raw"]
        lo, hi = j["score_ci"] or (0, 0)
        print(f"{name}: {s['scored']} of {s['sample']} scored ({new} today); grade score {j['score']:.3f} "
              f"({lo:.3f}-{hi:.3f}); answer F1 {f1['Answer F1']:.3f}"
              + (f"; {s['gaps']} failed and left out (retried until four failures)" if s.get("gaps") else "")
              + (f"; {s['ungraded']} not graded yet: run judge" if s.get("ungraded") else ""))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    steps = parser.add_subparsers(dest="step", required=True)
    steps.add_parser("download")
    steps.add_parser("prepare").add_argument("--workers", type=int, default=4)
    step = steps.add_parser("ingest")
    step.add_argument("--api", required=True)
    step.add_argument("--papers", choices=["sample", "all"], default="all")
    step = steps.add_parser("retrieval")
    step.add_argument("--limit", type=int, help="stop after this many questions")
    step.add_argument("--only", nargs="+", help="run these variants and add them to the saved results")
    step = steps.add_parser("answer")
    step.add_argument("--api", required=True)
    step.add_argument("--model", help="openai/gpt-oss-20b (default) or openai/gpt-oss-120b")
    step.add_argument("--daily-tokens", type=int, default=0, help="optional local daily token cap")
    step.add_argument("--max", type=int, help="stop after this many questions")
    step.add_argument("--timeout", type=float, default=240)
    step.add_argument("--accept-app-change", metavar="WHY",
                      help="continue this run on a changed app, recording why the change cannot alter answers")
    steps.add_parser("grow")
    steps.add_parser("status")
    step = steps.add_parser("judge")
    step.add_argument("--provider", choices=sorted(JUDGES), default="groq")
    step.add_argument("--model")
    step.add_argument("--pace", type=float, default=6, help="seconds between judge calls")
    step.add_argument("--workers", type=int, default=3, help="answers graded in parallel")
    step.add_argument("--extract", action="store_true", help="also ask for a short answer (one more call each)")
    steps.add_parser("score")
    steps.add_parser("report").add_argument("--force", action="store_true")
    for name in ("answer", "judge", "score"):
        steps.choices[name].add_argument("--run", default="main", help="name of a separate pass, e.g. gpt-oss-20b")
    args = parser.parse_args()
    if getattr(args, "run", "main") != "main":
        use_run(args.run)
    if args.step == "download":
        download()
    elif args.step == "prepare":
        prepare(args.workers)
    elif args.step == "ingest":
        ingest(args.api, args.papers)
    elif args.step == "retrieval":
        retrieval(args.limit, args.only)
    elif args.step == "answer":
        answer(args.api, args.daily_tokens, args.max, args.timeout, args.model, args.accept_app_change)
    elif args.step == "grow":
        grow()
    elif args.step == "judge":
        judge(args.provider, args.model, args.pace, args.workers, args.extract)
    elif args.step == "score":
        score()
    elif args.step == "status":
        status()
    else:
        report(args.force)


if __name__ == "__main__":
    main()
