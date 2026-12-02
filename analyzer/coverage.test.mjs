import assert from "node:assert/strict";
import { test } from "node:test";
import { analyzeFiles } from "./analyze.mjs";
import { LEGACY_ANALYZER } from "./revisions.mjs";

const index = {
  source: "OSV", revision: "coverage-test", unsupported: [],
  packages: {
    "external": [{ id: "TEST-LOCAL", severity: "low", versions: ["1.0.0"], segments: [] }],
  },
};

function scan(packages, scanFiles, analyzer) {
  const snapshot = new Map(Object.entries({
    "package.json": { workspaces: ["packages/*"] },
    "package-lock.json": { lockfileVersion: 3, packages },
    "packages/main/package.json": { name: "@team/main", version: "1.0.0" },
    ...scanFiles,
  }).map(([name,value]) => [name, Buffer.from(typeof value === "string" ? value : JSON.stringify(value))]));
  return analyzeFiles({ files: snapshot, excluded: [] }, "coverage-test", index, null, analyzer);
}

const packages = {
  "": { workspaces: ["packages/*"] },
  "packages/main": { name: "@team/main", version: "1.0.0" },
  "node_modules/@team/main": { resolved: "packages/main", link: true },
  "packages/main/node_modules/external": { version: "1.0.0", resolved: "https://registry.npmjs.org/external/-/external-1.0.0.tgz" },
};

test("a declared workspace and its installation link are accounted for separately from registry versions", () => {
  const report = scan(packages, {});
  assert.equal(report.status, "complete");
  assert.equal(report.coverage.localWorkspaces, 1);
  assert.equal(report.coverage.workspaceLinks, 1);
  assert.equal(report.findings[0].rule, "NPM.KNOWN_ADVISORY");
  assert.equal(report.findings[0].symbol, "external");
  const invalid = scan({ ...packages, "node_modules/@team/main": { resolved: "../packages/main", link: true } }, {});
  assert.equal(invalid.status, "partial");
  assert.equal(invalid.coverage.workspaceLinks, 0);
  assert.equal(invalid.diagnostics[0].detail, "node_modules/@team/main");
  const stale = scan(packages, { "package.json": { workspaces: ["another/*"] } });
  assert.equal(stale.coverage.localWorkspaces, 0);
  assert.equal(stale.coverage.workspaceLinks, 0);
  assert.equal(stale.status, "partial");
});

test("CSS imports require a real local file and do not become TypeScript graph edges", () => {
  const report = scan(packages, { "app.ts": "import './theme.css';", "theme.css": "body {}" });
  assert.equal(report.status, "complete");
  assert.equal(report.coverage.localStyleImports, 1);
  assert.deepEqual(report.graph.edges, []);
  const missing = scan(packages, { "app.ts": "import './missing.css';" });
  assert.equal(missing.status, "partial");
  assert.equal(missing.coverage.localStyleImports, 0);
  assert.equal(missing.diagnostics[0].kind, "unresolved_import");
});

test("the legacy analyzer revision retains its old coverage behavior for admitted jobs", () => {
  const report = scan(packages, { "app.ts": "import './theme.css';", "theme.css": "body {}" }, LEGACY_ANALYZER);
  assert.equal(report.analyzer, LEGACY_ANALYZER);
  assert.equal(report.status, "partial");
  assert.equal(report.coverage.localStyleImports, undefined);
  assert.deepEqual(report.diagnostics.map(item => item.kind), ["unresolved_import", "unsupported_package", "unsupported_package"]);
});
