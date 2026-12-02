import assert from "node:assert/strict";
import { test } from "node:test";
import { analyze } from "./analyze.mjs";
import { matchAdvisories } from "./advisory.mjs";
import { fileURLToPath } from "node:url";

const revision = "osv-npm-v1-" + "0".repeat(64);
const index = {
  source: "OSV", origin: "osv", revision, unsupported: [],
  packages: {
    "fixture-lib": [
      { id: "TEST-1", severity: "high", versions: [], segments: [["0", "fixed", "1.2.1"]] },
      { id: "TEST-2", severity: "unknown", versions: ["2.0.0-beta.1"], segments: [["1.0.0", "last_affected", "1.2.0"]] },
      { id: "TEST-3", severity: "medium", versions: [], segments: [["0", "limit", "1.0.0"]] },
    ],
  },
};

test("matches version boundaries and never mistakes a limit for a fixed release", () => {
  const versions = value => matchAdvisories(index, "fixture-lib", value).matches;
  assert.deepEqual(versions("1.2.0").map(item => [item.id, item.fixed]), [["TEST-1", "1.2.1"], ["TEST-2", null]]);
  assert.deepEqual(versions("1.2.1"), []);
  assert.match(versions("2.0.0-beta.1")[0].basis, /Published exact version/);
  assert.equal(versions("0.5.0").find(item => item.id === "TEST-3").fixed, null);
  assert.deepEqual(matchAdvisories(index, "constructor", "1.0.0").matches, []);
});

test("analysis uses the pinned verdict and preserves explicitly unsupported coverage", () => {
  const root = fileURLToPath(new URL("../fixtures/baseline", import.meta.url));
  const result = analyze(root, "osv-test", index);
  const npm = result.findings.filter(item => item.rule === "NPM.KNOWN_ADVISORY");
  assert.equal(npm.length, 2);
  assert.equal(result.advisory, revision);
  assert.match(npm.find(item => item.severity === "high").evidence.join(), /Published fixed releases: 1.2.1/);
  assert.equal(result.status, "complete");
  const uncertain = analyze(root, "osv-test", { ...index, unsupported: ["fixture-lib"] });
  assert.equal(uncertain.status, "partial");
  assert.equal(uncertain.diagnostics[0].kind, "advisory_range_unsupported");
});
