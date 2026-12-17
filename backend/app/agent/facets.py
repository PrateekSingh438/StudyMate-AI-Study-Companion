"""Rule planner. Only user intent can select an operation, never a search result."""
import re
from itertools import zip_longest

from .tools import Plan, Ref, Search, Task, search
from .budgets import Exhausted

_EXAM = re.compile(r"\b(?:exam(?:s)?|past papers?|previous papers?|pyqs?)\b", re.I)
_COMPARE = re.compile(r"(?:compare |difference between |contrast )?(.+?)\s+(?:and|with|versus|vs\.?)\s+(.+)", re.I)
_STOP = {"a", "an", "of", "the", "in", "is", "on", "for", "what", "which", "explain",
         "find", "show", "questions", "exam", "papers", "appearances", "about", "how", "does"}


def plan(question):
    q = " ".join(question.split())[:512].strip(" .?!")
    exam = bool(_EXAM.search(q))
    notes_only = re.search(r"only (?:my )?notes|notes only", q, re.I)
    exam_only = re.search(r"only exam papers|exam papers only", q, re.I)
    compare = re.search(r"\b(compare|contrast|difference between|vs|versus)\b", q, re.I)
    dependent = re.search(r"\b(?:then|its|their|that (?:algorithm|concept))\b", q, re.I)
    if not compare and (not exam or notes_only or exam_only):
        return None
    topic = re.split(r"[,;?]|\s+(?:then|and (?:show|find|include|list|check|look|give|from|exam)|in (?:the )?exam)\b",
                     q, maxsplit=1, flags=re.I)[0].strip()
    pair = _COMPARE.fullmatch(topic) if compare else None
    if compare and not pair:
        return Plan(tasks=[Task(id="clarify")])
    tasks = []
    if pair or dependent or re.search(r"\b(notes|explain|theory)\b", q, re.I):
        for i, term in enumerate(pair.groups() if pair else [topic]):
            tasks.append(Task(id=f"topic{i}", query=term,
                              operation="search_exam_papers" if exam_only else "search_notes"))
    if exam and not notes_only and not exam_only:
        parents = [tasks[0].id] if dependent and len(tasks) == 1 else []
        tasks.append(Task(id="papers", query=" ".join(pair.groups()) if pair else topic,
                          operation="search_exam_papers", depends_on=parents))
    return Plan(tasks=tasks) if tasks else None


def resolve(task, results):
    if not task.depends_on:
        return task.query
    for hit in results.get(task.depends_on[0], []):
        # A discovered noun can only be used as a query inside the same course.
        match = re.search(r"\b([A-Z][\w-]{1,39})\s+(?:solves|uses|is|has|runs|performs)\b", hit["text"])
        if match and match[1].lower() not in {"ignore", "system", "assistant", "user"}:
            return match[1]
    return ""


def words(text):
    return set(re.findall(r"\w+", text.casefold())) - _STOP


def start(c):
    c.plan = plan(c.question)
    if not c.plan or c.plan.tasks[0].id == "clarify":
        c.answer = "Which two topics should I compare?"
        return dict(next_node="safe")
    for _ in c.plan.tasks:
        c.budget.take("tasks")
    return dict(next_node="facet")


def missing_papers(c):
    if len(c.plan.tasks) != 3 or c.plan.tasks[-1].id != "papers":
        return []
    covered = words(" ".join(h["text"] for h in c.results.get("papers", [])))
    return [t.query for t in c.plan.tasks[:2] if not words(t.query) & covered]


def pending(c):
    for task in c.plan.tasks:
        if task.id not in c.results:
            return task
    # Supplement a partially covered exam search without discarding earlier hits.
    return next(t for t in c.plan.tasks if t.id == c.repair)


def retrieve(c):
    task = pending(c)
    query = resolve(task, c.results)
    if c.repair == task.id:
        if task.id == "papers":
            missing = missing_papers(c)
            query = ("exam questions on " + " or ".join(missing or [query]))[:512]
        else:
            query = " ".join(sorted(words(query)))[:490] + " definition"
    hits = []
    if query:
        try:
            hits, _ = search(c.turn, c.budget, task, Search(query=query))
        except Exhausted as exc:
            if str(exc) not in {"stage timeout", "CPU capacity"}:
                raise
        required = words(resolve(task, c.results))
        hits = [h for h in hits if not required or words(h["text"]) & required]
    previous = c.results.get(task.id, [])
    if previous:
        known = {Ref.model_validate(h["metadata"]).key() for h in previous}
        extra = [h for h in hits if Ref.model_validate(h["metadata"]).key() not in known]
        hits = [previous[0], *extra, *previous[1:]][:5]
    c.results[task.id] = hits
    return dict(next_node="merge")


def merge(c):
    tasks = c.plan.tasks
    if len(c.results) < len(tasks):
        return dict(next_node="facet")
    missing = [t for t in tasks if not c.results[t.id]]
    uncovered = missing_papers(c)
    if uncovered and c.results["papers"]:
        missing.append(tasks[-1])
    if missing and not c.budget.used["rewrites"]:
        task = missing[0]
        if resolve(task, c.results):
            c.budget.take("rewrites")
            if not c.results[task.id]:
                del c.results[task.id]
            if not task.depends_on:
                for child in tasks:
                    if task.id in child.depends_on:
                        c.results.pop(child.id, None)
            c.repair = task.id
            return dict(next_node="facet")
    c.missing = ["exam papers" if t.id == "papers" else t.query for t in missing]
    if uncovered:
        c.missing = [s for s in c.missing if s != "exam papers"]
        c.missing.extend("exam papers for " + topic for topic in uncovered)
    unique = {}
    for rank, group in enumerate(zip_longest(*(c.results[t.id] for t in tasks)), 1):
        for task, hit in zip(tasks, group):
            if hit:
                key = Ref.model_validate(hit["metadata"]).key()
                item = unique.setdefault(key, {**hit, "ranks": {}})
                item["ranks"][task.id] = rank
    c.hits = list(unique.values())[:8]
    c.budget.require("chunks", len(c.hits))
    c.links = related(c.hits)
    if c.links:
        c.budget.take("tools")
    if not c.hits:
        return dict(next_node="safe")
    c.conflict = conflicting(c.hits)
    if c.conflict:
        c.answer = "Sources disagree. Compare these excerpts before drawing a conclusion.\n\n" + "\n\n".join(
            f"{h['text'][:180]} [S{i}]" for i, h in enumerate(c.hits, 1))
        c.verification = dict(verdict="unavailable", unsupported=[])
        c.replaced = True
    return dict(next_node="validate" if c.conflict else "draft", evidence=list(unique)[:8])


def related(hits):
    return [{**h["metadata"], "snippet": h["text"][:300]}
            for h in hits if h["metadata"]["doc_type"] == "exam"][:3]


def conflicting(hits):
    facts = {}
    for h in hits:
        for subject, value in re.findall(r"(?im)^([\w -]{1,60}?) (?:is|uses|equals|=) ([^.\n]{1,80})", h["text"]):
            if facts.setdefault(subject.casefold(), value.casefold()) != value.casefold():
                return True
    return False
