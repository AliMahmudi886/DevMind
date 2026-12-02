import assert from "node:assert/strict";
import { cpSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import path from "node:path";
import { tmpdir } from "node:os";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { analyze } from "./analyze.mjs";

const fixture = fileURLToPath(new URL("../fixtures/", import.meta.url));
const index = JSON.parse(readFileSync(path.join(fixture, "advisories.json")));
const scan = (root, advisory = index) => analyze(root, "northstar-fixture", advisory);

test("fixture baseline yields one finding from each rule and a cycle witness", () => {
  const result = scan(path.join(fixture, "baseline"));
  assert.equal(result.status, "complete");
  assert.deepEqual(result.findings.map(issue => issue.rule).sort(),
    ["NPM.KNOWN_ADVISORY", "TS.FUNCTION_SIZE", "TS.IMPORT_CYCLE"]);
  assert.equal(result.coverage.parsed, 3);
  assert.equal(result.graph.edges.length, 2);
  assert.equal(result.findings.find(f => f.rule === "TS.FUNCTION_SIZE").end, 64);
  assert.match(result.findings.find(f => f.rule === "TS.IMPORT_CYCLE").evidence.join(" "), /invoices.ts:1 → src\/payment.ts/);
  assert.deepEqual(scan(path.join(fixture, "baseline")), result);
});

test("revised fixture has equivalent coverage and no matching findings", () => {
  const previous = scan(path.join(fixture, "baseline"));
  const result = scan(path.join(fixture, "remediated"));
  assert.equal(result.status, "complete");
  assert.deepEqual(result.coverage, previous.coverage);
  assert.equal(result.findings.length, 0);
  assert.equal(result.graph.edges.length, 1);
  assert.notEqual(result.snapshot, previous.snapshot);
});

test("line-only moves change the snapshot and evidence but preserve the finding fingerprint", t => {
  const root = mkdtempSync(path.join(tmpdir(), "devmind-fixture-"));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  cpSync(path.join(fixture, "baseline"), root, { recursive: true });
  const locate = result => result.findings.find(issue => issue.rule === "TS.FUNCTION_SIZE");
  const baseline = scan(root);
  const target = path.join(root, "src", "orders.ts");
  writeFileSync(target, "\n\n" + readFileSync(target, "utf8"));
  const moved = scan(root);
  assert.equal(locate(baseline).fingerprint, locate(moved).fingerprint);
  assert.equal(locate(moved).start, locate(baseline).start + 2);
  assert.notEqual(baseline.snapshot, moved.snapshot);
});

test("parse failures, unresolved imports and an unavailable index mark coverage partial", t => {
  const root = mkdtempSync(path.join(tmpdir(), "devmind-partial-"));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  cpSync(path.join(fixture, "remediated"), root, { recursive: true });
  writeFileSync(path.join(root, "src", "broken.ts"), "export const broken = (");
  writeFileSync(path.join(root, "src", "missing.ts"), "import './unreachable';");
  const result = scan(root, null);
  assert.equal(result.status, "partial");
  assert.equal(result.coverage.parsed, 4);
  assert.deepEqual(result.diagnostics.map(item => item.kind).sort(),
    ["advisory_unavailable", "parse_error", "unresolved_import"]);
  assert.equal(result.findings.length, 0);
});
