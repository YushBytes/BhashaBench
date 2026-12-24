import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

const { test: result, turns } = JSON.parse(readFileSync(new URL("../lib/demo-result.json", import.meta.url), "utf8"));

test("the recorded example agrees with itself", () => {
  const count = (status) => result.cases.filter((c) => c.status === status).length;
  assert.equal(result.total, result.cases.length);
  assert.equal(result.passed, count("passed"));
  assert.equal(result.failed, count("failed"));
  const ids = result.cases.map((c) => c.run_id);
  assert.deepEqual(Object.keys(turns).sort(), [...ids].sort());
  assert.ok(ids.every((id) => /^[\w-]+$/.test(id) && turns[id].length > 1));
  assert.ok(result.findings.flatMap((f) => f.run_ids).every((id) => ids.includes(id)));
});
