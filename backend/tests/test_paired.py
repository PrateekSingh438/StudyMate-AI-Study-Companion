from collections import Counter

import pytest

from app.eval.cases_v1 import course, HELD, DEV
from app.eval.paired import score

pytestmark = [pytest.mark.fast, pytest.mark.agent]


def test_holdout_separation_and_support():
    assert set(" ".join(DEV).split()).isdisjoint(" ".join(HELD).split())
    counts = Counter()
    for i, names in enumerate(HELD, 1):
        spans, cases = course(names, i % 2)
        assert len(spans) > 40 + 12
        counts.update(c.category for c in cases)
    assert counts == dict(fact=30, comparison=20, compound=20, dependent=20,
                          followup=10, exam=10, unanswerable=15, ambiguous=10,
                          conflict=10, partial=10, untrusted=10, personalized=15)


def test_citation_positions_are_one_based():
    spans, cases = course(DEV[0], False)
    case = cases[0]
    def grade(tag):
        return score(case, spans, [2,1], [1,2], spans[0]+tag, "answer", case.operations)
    assert grade(" [S2]")["success"]
    assert not grade(" [S1]")["success"]
    assert not grade("")["success"]
