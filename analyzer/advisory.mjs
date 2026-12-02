import { createHash } from "node:crypto";
import { readFileSync, statSync } from "node:fs";
import semver from "semver";

const FORMAT = "osv-npm-v1-";
export const INDEX_REVISION = /^osv-npm-v1-[0-9a-f]{64}$/;
const MAX_INDEX = 24 * 1024 ** 2;

export function loadOsvIndex(path, revision) {
  if (!INDEX_REVISION.test(revision) || statSync(path).size > MAX_INDEX) throw new Error("Invalid OSV index");
  const buffer = readFileSync(path);
  if (createHash("sha256").update(buffer).digest("hex") !== revision.slice(FORMAT.length)) {
    throw new Error("The OSV advisory index digest did not match");
  }
  const index = JSON.parse(buffer);
  if (index?.source !== "OSV" || !index.packages || Array.isArray(index.packages)
      || typeof index.packages !== "object" || !Array.isArray(index.unsupported)) {
    throw new Error("Invalid OSV index structure");
  }
  return { ...index, revision };
}

function rangeHit(segment, version) {
  const [start, kind, end] = segment;
  if ((start !== "0" && !semver.valid(start)) || (end !== null && !semver.valid(end))) return null;
  if (start !== "0" && semver.lt(version, start)) return false;
  if (end === null) return true;
  return kind === "last_affected" ? semver.lte(version, end) : semver.lt(version, end);
}

export function matchAdvisories(index, name, version) {
  if (index.source !== "OSV") {
    return { uncertain: false, matches: index.records
      .filter(record => record.ecosystem === "npm" && record.package === name && semver.satisfies(version, record.range))
      .map(record => ({ id: record.id, severity: record.severity, fixed: record.fixed, basis: "Affected range: " + record.range })) };
  }
  const records = Object.hasOwn(index.packages, name) ? index.packages[name] : [];
  const matches = [];
  let uncertain = index.unsupported.includes(name);
  for (const record of records) {
    const hits = [];
    for (const segment of record.segments) {
      const match = rangeHit(segment, version);
      if (match === null) uncertain = true;
      else if (match) hits.push(segment);
    }
    const exact = record.versions.includes(version);
    if (!exact && !hits.length) continue;
    if (!hits.length) {
      matches.push({ id: record.id, severity: record.severity, fixed: null, basis: "Published exact version: " + version });
      continue;
    }
    for (const [start, kind, end] of hits) {
      const lower = start === "0" ? "any introduced version" : ">=" + start;
      const upper = end ? (kind === "last_affected" ? " <=" : " <") + end : "";
      matches.push({ id: record.id, severity: record.severity, fixed: kind === "fixed" ? end : null,
        basis: "Published SemVer range: " + lower + upper });
    }
  }
  return { matches, uncertain };
}
