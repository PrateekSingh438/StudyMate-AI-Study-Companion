import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

// The benchmark page and the landing read every number from this file, which
// `python -m app.eval.qasper report` writes. These checks keep it self-consistent.
const data = JSON.parse(readFileSync(new URL("../app/benchmark/qasper-v1.json", import.meta.url), "utf8"));
const inside = (value, [lo, hi]) => lo <= value && value <= hi;

test("qasper summary describes a published run", () => {
  assert.equal(data.version, 1);
  assert.match(data.commit, /^[a-f0-9]{40}$/);
  assert.ok(Number.isFinite(Date.parse(data.generated_at.replace(/([+-]\d\d)(\d\d)$/, "$1:$2"))));
  assert.equal(data.dataset.name, "QASPER");
  assert.equal(data.dataset.questions, 1451);
  assert.equal(data.dataset.papers, 416);
});

test("retrieval variants are rates with intervals around them", () => {
  const { retrieval } = data;
  assert.equal(retrieval.questions + retrieval.skipped, data.dataset.questions);
  for (const key of ["production", "production_no_floor", "hybrid_no_rerank", "dense", "keyword"]) {
    const v = retrieval.variants[key];
    for (const m of ["hit1", "hit5", "recall5", "mrr", "empty"]) assert.ok(v[m] >= 0 && v[m] <= 1, `${key}.${m}`);
    assert.ok(v.hit1 <= v.hit5, key);
    assert.ok(inside(v.hit5, v.hit5_ci), key);
  }
  assert.ok(inside(retrieval.hit5_gain_without_floor.mean, retrieval.hit5_gain_without_floor.ci));
  assert.ok(retrieval.cut_short_by_floor <= retrieval.questions);
});

test("answer outcomes add up for every model", () => {
  for (const [name, run] of Object.entries(data.answers)) {
    const { grades, answered, refused } = run;
    assert.equal(grades.correct + grades.partial + grades.incorrect, run.scored, name);
    assert.equal(answered.total + refused.total, run.scored, name);
    assert.equal(answered.correct + answered.partial + answered.incorrect, answered.total, name);
    assert.equal(refused.correct + refused.incorrect, refused.total, name);
    assert.equal(answered.correct + refused.correct, grades.correct, name);
    assert.equal(answered.partial, grades.partial, name);
    assert.equal(answered.incorrect + refused.incorrect, grades.incorrect, name);
    assert.ok(answered.passed_check <= answered.total && answered.wrong_passed_check <= answered.incorrect, name);
    assert.ok(run.refused_answerable.evidence_shown <= run.refused_answerable.refused, name);
    assert.ok(inside(run.score, run.score_ci) && inside(run.answer_f1, run.answer_f1_ci), name);
    assert.ok(run.scored <= run.sample, name);
    assert.equal(run.scored + run.gaps, run.reached, name); // the scored questions are a prefix of the order
    assert.ok(run.reached <= run.sample, name);
  }
  assert.ok(data.answers["gpt-oss-120b"] && data.answers["gpt-oss-20b"]);
});
