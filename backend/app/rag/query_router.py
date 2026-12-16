"""Adaptive query routing: decide whether a turn needs retrieval at all.

Greetings, thanks, and questions about the conversation itself ("summarize what
we discussed") gain nothing from hitting the vector store, the reranker, and the
grounded prompt — and the grounded prompt actively hurts them, because its rules
force "not found" for anything outside the sources. Routing those turns to a
light conversational path skips the whole retrieval stack (lower latency, no
wasted rerank) and answers from history instead.

The classifier is deliberately a strict allowlist of heuristics: a false
"conversational" on a real study question would silently skip retrieval, which
is far worse than sending a stray "thanks!" through the pipeline. Anything not
clearly conversational gets the full pipeline."""
import re

# Pure pleasantries — match only when the WHOLE message is one of these.
_SMALL_TALK = re.compile(
    r"^\s*(hi|hii+|hello|hey|yo|thanks|thank you|thanks a lot|thank you so much|"
    r"ok|okay|cool|nice|great|good|got it|understood|bye|goodbye|see you|"
    r"good (morning|afternoon|evening|night))\s*[.!?]*\s*$", re.I)

# Meta-questions about the conversation, not the study material.
_META = re.compile(
    r"(?:please )?(?:(?:summari[sz]e|recap|repeat|list) "
    r"(?:(?:our|this|the) (?:chat|conversation|discussion)|what we discussed)"
    r"|what (?:did|have) (?:we|you) (?:discuss|talk about|say|cover)(?:ed)?)"
    r"(?: so far)?[.!?]*", re.I)

CONVERSATIONAL_SYSTEM = (
    "You are StudyMate, a friendly study assistant. The student is making small "
    "talk or asking about this conversation itself, not about their study "
    "material. Reply briefly and warmly using the conversation history. Do not "
    "invent facts about their documents."
)


def route(question: str) -> str:
    """Returns "conversational" (skip retrieval, answer from history) or
    "retrieval" (full pipeline). Strict allowlist — defaults to retrieval."""
    q = question.strip()
    if _SMALL_TALK.match(q):
        return "conversational"
    if _META.fullmatch(q):
        return "conversational"
    return "retrieval"
