import { spawn } from "node:child_process";
import { readdir, readFile, rename, rm, stat, writeFile } from "node:fs/promises";
import path from "node:path";
import { setTimeout as delay } from "node:timers/promises";
import { randomUUID } from "node:crypto";

const spool = "/spool";
const workPattern = /^[0-9a-f]{32}\.json\.work$/;
const requestPattern = /^[0-9a-f]{32}\.json$/;
const maxOutput = 3 * 1024 ** 2;

function run(revision) {
  return new Promise((resolve, reject) => {
    const child = spawn(process.execPath, ["--max-old-space-size=150", "/app/analyzer/cli.mjs", revision], {
      env: {}, stdio: ["ignore", "pipe", "ignore"],
    });
    let bytes = 0;
    const chunks = [];
    const timeout = setTimeout(() => child.kill("SIGKILL"), 12_000);
    child.stdout.on("data", chunk => {
      bytes += chunk.length;
      if (bytes > maxOutput) { child.kill("SIGKILL"); return; }
      chunks.push(chunk);
    });
    child.on("error", reject);
    child.on("close", code => {
      clearTimeout(timeout);
      if (code !== 0 || bytes > maxOutput) reject(new Error("Analyzer process failed"));
      else resolve(Buffer.concat(chunks).toString("utf8"));
    });
  });
}

async function processRequest(name) {
  const pending = path.join(spool, "requests", name);
  const claimed = pending + ".work";
  try { await rename(pending, claimed); } catch (error) {
    if (error.code === "ENOENT") return;
    throw error;
  }
  let output;
  try {
    if ((await stat(claimed)).size > 512) throw new Error("Invalid request");
    const { revision } = JSON.parse(await readFile(claimed, "utf8"));
    if (!["baseline", "remediated"].includes(revision)) throw new Error("Unknown fixture");
    output = await run(revision);
  } catch {
    output = JSON.stringify({ error: "The fixture analyzer failed. Try the scan again." });
  }
  const destination = path.join(spool, "results", name);
  const temporary = destination + "." + randomUUID() + ".tmp";
  await writeFile(temporary, output, { flag: "wx" });
  await rename(temporary, destination);
  await rm(claimed, { force: true });
}

const requests = path.join(spool, "requests");
for (const name of await readdir(requests)) {
  if (workPattern.test(name)) await rm(path.join(requests, name), { force: true });
}
for (;;) {
  const entries = (await readdir(requests)).filter(name => requestPattern.test(name)).sort();
  for (const name of entries) await processRequest(name);
  await delay(250);
}
