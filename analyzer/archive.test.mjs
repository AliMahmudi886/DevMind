import assert from "node:assert/strict";
import { gzipSync } from "node:zlib";
import { test } from "node:test";
import { readArchive } from "./archive.mjs";
import { analyzeFiles } from "./analyze.mjs";

const sha = "1".repeat(40);

function archive(rows) {
  const blocks = [];
  for (const [file, type, content = ""] of rows) {
    const header = Buffer.alloc(512);
    header.write(file, 0, "utf8");
    header.write(Buffer.byteLength(content).toString(8).padStart(11, "0"), 124, "ascii");
    header[156] = type.charCodeAt(0);
    header.write("ustar", 257, "ascii");
    header.fill(32, 148, 156);
    const sum = header.reduce((total, byte) => total + byte, 0);
    header.write(sum.toString(8).padStart(6, "0") + "\0 ", 148, 8, "ascii");
    blocks.push(header, Buffer.from(content), Buffer.alloc((512 - Buffer.byteLength(content) % 512) % 512));
  }
  return gzipSync(Buffer.concat([...blocks, Buffer.alloc(1024)]));
}

test("a bounded repository archive is analyzed without installation or extraction", () => {
  const tree = readArchive(archive([
    ["repository/", "5"],
    ["repository/a.ts", "0", "import './b';"],
    ["repository/b.ts", "0", "import './a';"],
    ["repository/node_modules/module.js", "0", "ignored"],
  ]), sha);
  const report = analyzeFiles(tree, "github:12", null, sha);
  assert.equal(report.snapshot, sha);
  assert.match(report.sourceDigest, /^[a-f0-9]{64}$/);
  assert.equal(report.status, "partial");
  assert.deepEqual(report.findings.map(item => item.rule), ["TS.IMPORT_CYCLE"]);
  assert.deepEqual(report.coverage.excludedPaths, ["node_modules"]);
});

test("incompatible archive paths and special entries produce a rejected snapshot", () => {
  assert.throws(() => readArchive(archive([["repo/../entry.ts", "0"]]), sha), /Unsafe archive path/);
  assert.throws(() => readArchive(archive([["repo/a.ts", "2"]]), sha), /Only regular files/);
  assert.throws(() => readArchive(archive([["repo/a.ts", "0"], ["repo/A.ts", "0"]]), sha), /Duplicate/);
  assert.throws(() => readArchive(archive([["repo/a", "0"], ["repo/a/b.ts", "0"]]), sha), /Conflicting/);
  assert.throws(() => readArchive(archive([["repo/a", "0", "x".repeat(1048577)]]), sha), /exceeds policy/);
});
