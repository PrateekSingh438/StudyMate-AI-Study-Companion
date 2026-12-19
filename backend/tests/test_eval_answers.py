import json

import pytest

from app.eval import answers, lexical
from app.rag.generator import NOT_FOUND_ANSWER

pytestmark = pytest.mark.fast


def done(**fields):
    return {"type": "done", "citations": [], **fields}


def test_streamed_text_is_the_answer_when_done_has_no_content():
    events = [{"type": "token", "content": "Paging maps "}, {"type": "token", "content": "pages [S1]."},
              done(verification={"verdict": "pass"},
                   citations=[{"source_file": "os.pdf", "page": 3, "used": True},
                              {"source_file": "os.pdf", "page": 9, "used": False}])]
    result = answers.classify(events)
    assert result["outcome"] == "answered" and result["answer"] == "Paging maps pages [S1]."
    assert result["cited"] == [("os.pdf", 3)]


def test_replaced_text_withheld_refusal_and_failure_are_told_apart():
    assert answers.classify([done(content=NOT_FOUND_ANSWER)])["outcome"] == "refused"
    withheld = done(content=NOT_FOUND_ANSWER, verification={"verdict": "fail", "withheld": True})
    assert answers.classify([withheld])["outcome"] == "withheld"
    failed = answers.classify([{"type": "token", "content": "x"}, {"type": "error", "code": "provider_limited"}])
    assert failed["outcome"] == "failed" and failed["error"] == "provider_limited"


def row(expect, outcome, verdict="", hit=None, total=4.0, first=1.0):
    return dict(expect=expect, outcome=outcome, verdict=verdict, page_hit=hit, total_s=total, first_token_s=first)


def test_summary_rates():
    rows = [row("answer", "answered", "pass", True, 3), row("answer", "answered", "pass", False, 5),
            row("answer", "withheld", total=7), row("answer", "failed", total=9, first=None),
            row("refuse", "refused", total=2), row("refuse", "answered", total=4)]
    summary = answers.summarize(rows)
    assert summary["false_refusal_rate"] == 0.25 and summary["withheld_rate"] == 0.25
    assert summary["correct_refusal_rate"] == 0.5 and summary["failure_rate"] == round(1 / 6, 3)
    assert summary["verified_rate"] == 0.5 and summary["cited_page_hit_rate"] == 0.5
    assert summary["total_p50_s"] == 4 and summary["total_p95_s"] == 7


def test_page_hit_needs_an_answer_and_expected_pages():
    expected = {"pages": [("os.pdf", 3)]}
    assert answers.page_hit(expected, {"outcome": "answered", "cited": [("os.pdf", 3)]}) is True
    assert answers.page_hit(expected, {"outcome": "refused", "cited": []}) is None
    assert answers.page_hit({"pages": []}, {"outcome": "answered", "cited": [("os.pdf", 3)]}) is None


def test_question_file_is_validated(tmp_path):
    good = tmp_path / "q.jsonl"
    good.write_text("# comment\n" + json.dumps({"question": "Why?", "expect": "answer",
                                                "pages": [["a.pdf", 1]]}) + "\n", encoding="utf-8")
    assert answers.load(good)[0]["pages"] == [("a.pdf", 1)]
    bad = tmp_path / "bad.jsonl"
    bad.write_text(json.dumps({"question": "Why?", "expect": "maybe"}), encoding="utf-8")
    with pytest.raises(ValueError):
        answers.load(bad)
    assert len(answers.load("app/eval/answers_template.jsonl")) == 7


def test_word_overlap_matches_the_benchmark():
    # Documented in docs/evaluation.md: the retrieval set is too easy to rank methods.
    result = lexical.evaluate()
    assert (result["questions"], result["first"], result["top_3"]) == (86, 80, 86)
