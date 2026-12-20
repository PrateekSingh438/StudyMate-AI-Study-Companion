"""QASPER harness: reference building, paragraph matching and scoring, offline."""
import pytest

from app.eval import qasper

pytestmark = pytest.mark.fast


def annotation(**answer):
    base = dict(unanswerable=False, extractive_spans=[], free_form_answer="", yes_no=None, evidence=[])
    return {"answer": {**base, **answer}}


INTRO = ("Political speeches repeat the same structures and arguments regardless of the topic, and a party's "
         "wording often reveals its affiliation and opinion more clearly than its policies do.")
DATA = ("We trained both models on the Convote dataset, which contains transcripts of United States "
        "congressional floor debates labelled with the speaker's party and vote.")
RESULT = ("Manual evaluation rated most generated speeches as grammatically correct with smooth transitions "
          "between sentences, while the automatic scores favoured the topic model.")
PAPER = {
    "title": "Political Speech Generation",
    "abstract": "We generate political speeches for a chosen party and stance.",
    "full_text": [{"section_name": "Introduction", "paragraphs": [INTRO]},
                  {"section_name": "Method ::: Data", "paragraphs": [DATA, " "]},
                  {"section_name": None, "paragraphs": [RESULT]}],
    "figures_and_tables": [{"file": "t1.png", "caption": "Table 1: Results <by> party & stance."}],
    "qas": [],
}


def test_references_follow_the_official_evaluator():
    question = {"question_id": "q", "answers": [
        annotation(extractive_spans=["Convote", "debates"], evidence=[DATA]),
        annotation(free_form_answer="congressional debates"),
        annotation(yes_no=False),
        annotation(yes_no=True),
        annotation(unanswerable=True),
    ]}
    refs = qasper.references(question)
    assert [r["answer"] for r in refs] == ["Convote, debates", "congressional debates", "No", "Yes", "Unanswerable"]
    assert [r["type"] for r in refs] == ["extractive", "abstractive", "boolean", "boolean", "none"]
    assert refs[0]["evidence"] == [DATA] and refs[4]["evidence"] == []
    assert qasper.answerability(refs) == "mixed"
    assert qasper.answerability(refs[:1]) == "answerable"
    assert qasper.answerability(refs[4:]) == "unanswerable"
    with pytest.raises(ValueError):
        qasper.references({"question_id": "q", "answers": [annotation()]})


def test_printed_paper_shows_last_heading_and_escapes_text():
    page = qasper.html_document(PAPER)
    assert "<h3>Data</h3>" in page and "Method ::: Data" not in page
    assert "Results &lt;by&gt; party &amp; stance." in page
    assert "Figures and tables" in qasper.printed_text(PAPER)
    assert qasper.filename(PAPER) == "Political Speech Generation.pdf"
    assert qasper.filename({**PAPER, "title": "../../a:b*c?"}) == "a b c.pdf"


def test_matcher_maps_chunks_to_paragraphs():
    matcher = qasper.Matcher(PAPER)
    kinds = [kind for kind, _ in matcher.units]
    data, result = kinds.index("paragraph") + 2, len(kinds) - 2
    assert matcher.units[data][1] == DATA
    # A chunk spanning two paragraphs covers both; a short overlap tail covers neither.
    assert matcher.locate(DATA + " " + RESULT) == {data, result}
    assert matcher.locate("congressional floor debates labelled with the speaker's party") == {data}
    assert matcher.locate("something else entirely with no shared words at all") == set()
    # Gold evidence ignores whitespace; headings and figures count only when asked for.
    spaced = DATA.replace(" ", "  ")
    assert matcher.gold([spaced, "Introduction", "FLOAT SELECTED: Table 1: Results <by> party & stance."]) == {data}
    assert len(matcher.gold(["FLOAT SELECTED: Table 1: Results <by> party & stance."], kinds=("float",))) == 1
    # Predicted evidence is written the way the annotators spelled it, so the evaluator can match it.
    refs = [{"answer": "x", "evidence": [spaced], "type": "extractive"}]
    assert matcher.evidence({data, result}, refs) == [spaced, RESULT]


def test_retrieval_scores_take_the_best_annotator():
    mapped = [{1}, {7}, set(), {3, 4}]
    scores = qasper.retrieval_scores(mapped, [{9}, {3, 5}])
    assert scores == {"hit1": 0.0, "hit5": 1.0, "recall5": 0.5, "mrr": 0.25}
    assert qasper.retrieval_scores(mapped, [{1}])["hit1"] == 1.0
    assert qasper.retrieval_scores([], [{1}]) == {"hit1": 0.0, "hit5": 0.0, "recall5": 0.0, "mrr": 0.0}


def test_sample_is_fixed_and_takes_one_question_per_paper():
    data = {f"p{i}": {"qas": [{"question_id": f"p{i}-q{j}"} for j in range(3)]} for i in range(30)}
    first = qasper.sample_questions(data, size=10)
    assert first == qasper.sample_questions(data, size=10)
    assert len({q["paper"] for q in first}) == 10
    assert all(q["id"].startswith(q["paper"] + "-") for q in first)
    assert first != qasper.sample_questions(data, size=10, seed=1)


def test_extension_keeps_the_first_sample_and_adds_every_other_paper_once():
    data = {f"p{i}": {"qas": [{"question_id": f"p{i}-q{j}"} for j in range(3)]} for i in range(30)}
    first = qasper.sample_questions(data, size=10)
    more = qasper.extend_order(data, first)
    assert more == qasper.extend_order(data, first)
    assert more != qasper.extend_order(data, first, seed=1)
    papers = [q["paper"] for q in first + more]
    assert sorted(papers) == sorted(data)  # every paper exactly once, the first ten untouched
    assert all(q["id"].startswith(q["paper"] + "-") for q in more)


def test_reached_counts_the_prefix_and_the_questions_skipped_in_it():
    order = [{"id": c} for c in "abcde"]
    assert qasper.reached(order, set()) == (0, 0)
    assert qasper.reached(order, {"a", "b", "c"}) == (3, 0)
    assert qasper.reached(order, {"a", "c", "d"}) == (4, 1)


def test_a_run_stays_on_one_version_of_the_app():
    fresh = qasper.check_app(None, "a" * 40, started=False)
    assert fresh["app"] == "a" * 40 and fresh["changes"] == []
    assert qasper.check_app(fresh, "a" * 40, started=True) is fresh
    with pytest.raises(SystemExit):
        qasper.check_app(fresh, "b" * 40, started=True)  # changed, and no reason given
    with pytest.raises(SystemExit):
        qasper.check_app(fresh, None, started=True)  # uncommitted app changes
    with pytest.raises(SystemExit):
        qasper.check_app(None, "b" * 40, started=True)  # answers from before versions were recorded
    moved = qasper.check_app(fresh, "b" * 40, started=True, note="Logging only")
    assert moved["app"] == "b" * 40
    assert moved["changes"][0] | {"at": None} == {"from": "a" * 40, "to": "b" * 40, "at": None, "note": "Logging only"}
    assert qasper.check_app(None, "b" * 40, started=True, note="Checked")["changes"][0]["from"] is None


def test_answer_cleaning_and_token_f1():
    assert qasper.clean_answer("They use **Convote** [S1][S2] and `BLEU`.") == "They use Convote and BLEU ."
    assert qasper.clean_answer("state\u2011of\u2011the\u2011art\u00a0model [S3]") == "state-of-the-art model"
    assert qasper.token_f1("The Convote dataset", "convote") == pytest.approx(2 / 3)
    assert qasper.token_f1("Unanswerable", "Unanswerable") == 1.0
    assert qasper.token_f1("", "Yes") == 0.0
    assert qasper.token_f1("an apple", "the apple") == 1.0


def test_helpers_parse_judge_output_and_bound_the_mean():
    assert qasper.parse_json('```json\n{"grade": "correct"}\n```') == {"grade": "correct"}
    assert qasper.parse_json('Sure: {"short_answer": "Yes"} done') == {"short_answer": "Yes"}
    low, high = qasper.bootstrap([0.0, 1.0] * 50)
    assert low < 0.5 < high
    assert qasper.bootstrap([]) is None
    assert qasper.percentile([3, None, 1, 2], 0.5) == 2


def test_site_summary_counts_outcomes_and_pairs_runs():
    def part(hit5, returned):
        return {"hit1": 0.0, "hit5": hit5, "recall5": hit5, "mrr": 0.0, "returned": returned}

    rows = [{"production": part(0.0, 2), "production_no_floor": part(1.0, 5), "hybrid_no_rerank": part(1.0, 5)},
            {"production": part(1.0, 5), "production_no_floor": part(1.0, 5), "hybrid_no_rerank": part(1.0, 5)}]
    variant = {"hit1": 0, "hit5": 0.5, "recall5": 0.5, "mrr": 0, "empty": 0, "hit5_ci": [0, 1]}
    summary = {"questions": 2, "skipped": {"no text evidence": 3}, "chunks": 9, "candidates": 40, "rerank_floor": -8.0,
               "variants": {"production": variant, "production_no_floor": variant, "hybrid_no_rerank": variant,
                            "dense_rerank": variant}}

    def run(model, grades):
        qs = [{"id": "a", "kind": "answerable", "outcome": "answered", "verdict": "pass", "grade": grades[0], "hit5": 1.0},
              {"id": "b", "kind": "answerable", "outcome": "refused", "verdict": "", "grade": "incorrect", "hit5": 1.0},
              {"id": "c", "kind": "unanswerable", "outcome": "refused", "verdict": "", "grade": "correct", "hit5": None}]
        raw = {"Answer F1": 0.3, "Answer F1 CI": [0.1, 0.5], "Answer F1 by type": {"boolean": 0.0, "none": 1.0},
               "Evidence F1": 0.2, "Evidence F1 (text only)": 0.25}
        return {"scored": 3, "sample": 3, "by_model": {model: {}}, "questions": qs, "official": {"raw": raw},
                "judge": {"grades": {"correct": 1}, "score": 0.5, "score_ci": [0, 1]},
                "retrieval_on_sample": {"hit5": 1.0}, "latency_s": {"total_p50": 4.0},
                "tokens_per_question": {"mean": 3000}}

    out = qasper.site_summary(rows, summary, {"main": run("openai/gpt-oss-120b", ["correct"]),
                                              "gpt-oss-20b": run("openai/gpt-oss-20b", ["partial"])})
    assert "dense_rerank" not in out["retrieval"]["variants"]
    assert out["retrieval"]["skipped"] == 3 and out["retrieval"]["cut_short_by_floor"] == 1
    assert out["retrieval"]["hit5_gain_without_floor"]["mean"] == 0.5
    big = out["answers"]["gpt-oss-120b"]
    assert big["grades"] == {"correct": 1, "partial": 0, "incorrect": 0}
    assert big["answered"] == {"total": 1, "correct": 1, "partial": 0, "incorrect": 0,
                               "passed_check": 1, "wrong_passed_check": 0}
    assert big["refused"] == {"total": 2, "correct": 1, "incorrect": 1}
    assert big["refused_answerable"] == {"refused": 1, "of": 2, "evidence_shown": 1}
    assert big["refused_unanswerable"] == {"refused": 1, "of": 1}
    assert big["answer_f1_by_type"] == {"boolean": 0.0}
    # Both runs answered a, b and c: 120B gets 1 + 0 + 1, 20B gets 0.5 + 0 + 1.
    assert out["paired"] == {"questions": 3, "gpt-oss-120b": 0.667, "gpt-oss-20b": 0.5}


def test_harness_refuses_anything_but_a_local_api_and_database(monkeypatch):
    with pytest.raises(SystemExit):
        qasper._local_api("https://api.studymate.net.in")
    assert qasper._local_api("http://127.0.0.1:8010/") == "http://127.0.0.1:8010"
    monkeypatch.setenv("QASPER_DATABASE_URL", "postgresql://user:pw@db.example.com/prod")
    with pytest.raises(SystemExit):
        qasper._local_db()
