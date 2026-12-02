import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import path from "node:path";
import { cpus, platform, tmpdir } from "node:os";
import { performance } from "node:perf_hooks";

const measurements = Number(process.env.DEVMIND_BENCH_SAMPLES ?? 20);
if (!Number.isInteger(measurements) || measurements < 1 || measurements > 100) throw new Error("Invalid sample count");
const sandbox = mkdtempSync(path.join(tmpdir(), "devmind-bench-"));
const index = JSON.parse(readFileSync(new URL("../fixtures/advisories.json", import.meta.url), "utf8"));
const lock = readFileSync(new URL("../fixtures/baseline/package-lock.json", import.meta.url));
const timer = Number(process.env.DEVMIND_BENCH_TIMEOUT ?? 120000);

const workload = String.raw`
import { analyze } from "./analyzer/analyze.mjs";
import { performance } from "node:perf_hooks";
const started = performance.now();
const result = analyze(process.argv[1], "benchmark", JSON.parse(process.argv[2]));
const elapsed = performance.now() - started;
process.stdout.write(JSON.stringify({
  elapsed, peakRssMiB: process.resourceUsage().maxRSS / 1024, count: result.coverage.parsed,
  status: result.status, snapshot: result.snapshot,
}));
`;

function evaluate(root) {
  const started = performance.now();
  const processResult = spawnSync(process.execPath, ["--input-type=module", "-e", workload, root, JSON.stringify(index)],
    { encoding: "utf8", timeout: timer, maxBuffer: 150_000 });
  if (processResult.status !== 0) throw new Error(processResult.error?.message ?? processResult.stderr);
  return { ...JSON.parse(processResult.stdout), processWall: performance.now() - started };
}

function fixture(name, count, bytesPerSource) {
  const root = path.join(sandbox, name);
  mkdirSync(path.join(root, "src"), { recursive: true });
  let bytes = lock.length;
  for (let i = 0; i < count; i++) {
    const next = i + 1 < count ? 'import "./f' + (i + 1) + '";\n' : "";
    const content = next + "export const value = " + i + ";\n";
    const source = content + "//" + "x".repeat(Math.max(0, bytesPerSource - content.length - 3)) + "\n";
    bytes += Buffer.byteLength(source);
    writeFileSync(path.join(root, "src", "f" + i + ".ts"), source);
  }
  writeFileSync(path.join(root, "package-lock.json"), lock);
  return { root, bytes };
}

function percentile(rows, metric, p) {
  const sorted = rows.map(row => row[metric]).sort((a, b) => a - b);
  return Math.round(sorted[Math.ceil(sorted.length * p) - 1] * 100) / 100;
}

try {
  console.log(JSON.stringify({ platform: platform(), cpu: cpus()[0]?.model, node: process.version,
    samples: measurements, cache: "Cold is first scan of a unique fixture copy in a fresh process. Warm rescans one copy in fresh processes. OS page cache is uncontrolled." }));
  for (const [size, count, bytesPerSource] of [["small", 100, 5200], ["medium", 1000, 8388], ["large", 4000, 13107]]) {
    const warm = fixture(size + "-warm", count, bytesPerSource);
    evaluate(warm.root);
    for (const mode of ["cold", "warm"]) {
      const rows = [];
      for (let i = 0; i < measurements; i++) {
        const input = mode === "warm" ? warm : fixture(size + "-" + i, count, bytesPerSource);
        try { rows.push(evaluate(input.root)); }
        finally { if (mode === "cold") rmSync(input.root, { recursive: true, force: true }); }
      }
      if (rows.some(row => row.status !== "complete" || row.count !== count || row.snapshot !== rows[0].snapshot)) {
        throw new Error("Benchmark fixture did not scan completely and deterministically");
      }
      console.log(JSON.stringify({ size, mode, count, bytes: warm.bytes, snapshot: rows[0].snapshot,
        analysisP50Ms: percentile(rows, "elapsed", .5), analysisP95Ms: percentile(rows, "elapsed", .95),
        processP95Ms: percentile(rows, "processWall", .95), peakRssP95MiB: percentile(rows, "peakRssMiB", .95) }));
    }
    rmSync(warm.root, { recursive: true, force: true });
  }
} finally {
  rmSync(sandbox, { recursive: true, force: true });
}
