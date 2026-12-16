import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createHash } from "node:crypto";

const read = path => readFileSync(new URL(path, import.meta.url), "utf8").replaceAll("\r\n", "\n");
const data = JSON.parse(read("../app/benchmark/results-v1.json"));
const baseline = JSON.parse(read("../../backend/app/eval/baseline.json"));
const hit = ranks => ranks.filter(r => r > 0 && r <= 3).length / ranks.length;

test("benchmark inputs and rank summaries are reproducible", () => {
  for (const [file, digest] of Object.entries(baseline)) {
    assert.equal(createHash("sha256").update(read("../../backend/app/eval/" + file)).digest("hex"), digest);
  }
  for (const suite of ["historical", "hybrid"]) {
    const run = data[suite];
    assert.equal(run.version, 1);
    assert.equal(run.suite, suite);
    assert.deepEqual(run.hashes, baseline);
    assert.equal(run.num_questions, 86);
    assert.equal(run.documents, 18);
    assert.equal(run.k, 3);
    assert.equal(run.candidates, 40);
    assert.equal(run.judge, null);
    assert.ok(Number.isFinite(Date.parse(run.generated_at)));
    for (const sha of [run.commit, run.embed_rev, run.rerank_rev]) assert.match(sha, /^[a-f0-9]{40}$/);
    for (const row of run.runs) {
      assert.equal(row.ranks.length, run.num_questions);
      assert.ok(row.ranks.every(r => Number.isInteger(r) && r >= 0 && r <= 5));
      assert.equal(hit(row.ranks), row.hit_rate_at_k);
      const mrr = row.ranks.reduce((sum, r) => sum + (r && r <= 3 ? 1 / r : 0), 0) / run.num_questions;
      assert.ok(Math.abs(mrr - row.mrr) < 1e-10);
      assert.ok(row.hit_ci95[0] <= row.hit_rate_at_k && row.hit_ci95[1] >= row.hit_rate_at_k);
    }
  }
});

test("historical tolerances and SQL candidate gate", () => {
  assert.equal(data.historical.runs.length, 4);
  for (const [size, hit3, mrr] of [[120, .988, .959], [220, .977, .917]]) {
    const row = data.historical.runs.find(r => r.config.chunk_size === size && r.config.use_reranker);
    assert.ok(Math.abs(row.hit_rate_at_k - hit3) <= .002);
    assert.ok(Math.abs(row.mrr - mrr) <= .002);
  }
  const [sql] = data.hybrid.runs;
  assert.equal(sql.candidate_ranks.length, 86);
  assert.equal(sql.exact_dense_ranks.length, 86);
  assert.equal(sql.candidate_recall, sql.candidate_ranks.filter(r => r > 0 && r <= 40).length / 86);
  assert.ok(sql.candidate_recall >= .95);
  assert.ok(hit(sql.ranks) >= hit(sql.control_ranks) - .01);
  assert.deepEqual(sql.failed, []);
});
