import { createHash } from "node:crypto";
import { readFileSync, readdirSync, lstatSync } from "node:fs";
import path from "node:path";
import ts from "typescript";
import semver from "semver";
import { matchAdvisories } from "./advisory.mjs";
import { localWorkspaces } from "./workspaces.mjs";

import { CURRENT_ANALYZER, LEGACY_ANALYZER } from "./revisions.mjs";

const MAX_ENTRIES = 5_000;
const MAX_FILE = 1024 ** 2;
const MAX_BYTES = 100 * 1024 ** 2;
const EXTENSIONS = [".ts", ".tsx", ".js", ".jsx", ".mts", ".cts", ".mjs", ".cjs"];
const EXCLUDED = new Set([".git", "node_modules", "dist", "coverage", ".next"]);
const RULES = { size: "TS.FUNCTION_SIZE", cycle: "TS.IMPORT_CYCLE", advisory: "NPM.KNOWN_ADVISORY" };
const sha = value => createHash("sha256").update(value).digest("hex");
const isSource = file => EXTENSIONS.includes(path.posix.extname(file)) && !/\.d\.[cm]?ts$/.test(file);

function readTree(root) {
  const files = new Map(), excluded = [];
  let entries = 0, bytes = 0;
  function walk(directory, relative = "") {
    for (const name of readdirSync(directory).sort()) {
      if (++entries > MAX_ENTRIES || /[\\\x00-\x1f]/.test(name)) throw new Error("Source tree exceeds policy");
      const file = relative + name;
      const full = path.join(directory, name);
      const stat = lstatSync(full);
      if (EXCLUDED.has(name)) { excluded.push(file); continue; }
      if (stat.isDirectory()) { walk(full, file + "/"); continue; }
      if (!stat.isFile() || stat.size > MAX_FILE || (bytes += stat.size) > MAX_BYTES) {
        throw new Error("Source file exceeds policy");
      }
      files.set(file, readFileSync(full));
    }
  }
  if (!lstatSync(root).isDirectory()) throw new Error("Snapshot root is invalid");
  walk(root);
  return { files, excluded };
}

function finding(repo, rule, locator, values) {
  return {
    fingerprint: sha(JSON.stringify([repo, rule, 1, locator])),
    rule, version: 1, confidence: "high",
    ...values,
  };
}

function line(source, offset) {
  return source.getLineAndCharacterOfPosition(offset).line + 1;
}

function functionName(node) {
  if (ts.isFunctionDeclaration(node) || ts.isMethodDeclaration(node)) {
    return node.name && (ts.isIdentifier(node.name) || ts.isStringLiteral(node.name))
      ? node.name.text : undefined;
  }
  if ((ts.isArrowFunction(node) || ts.isFunctionExpression(node)) && ts.isVariableDeclaration(node.parent)) {
    return ts.isIdentifier(node.parent.name) ? node.parent.name.text : undefined;
  }
}

function relativePath(file, spec) {
  const target = path.posix.normalize(path.posix.join(path.posix.dirname(file), spec));
  return target === ".." || target.startsWith("../") ? null : target;
}

function resolveRelative(file, spec, files) {
  const target = relativePath(file, spec);
  if (!target) return undefined;
  const extensions = file.includes(".") && /\.[cm]?tsx?$/.test(file) ? EXTENSIONS : [".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts"];
  const alternatives = /\.mjs$/.test(target) ? [target.replace(/\.mjs$/, ".mts")]
    : /\.cjs$/.test(target) ? [target.replace(/\.cjs$/, ".cts")]
    : /\.jsx?$/.test(target) ? [target.replace(/\.jsx?$/, ".ts"), target.replace(/\.jsx?$/, ".tsx")]
    : [];
  return [target, ...alternatives, ...extensions.map(ext => target + ext),
    ...extensions.map(ext => path.posix.join(target, "index" + ext))].find(candidate => files.has(candidate));
}

function typeOnly(statement) {
  if (statement.isTypeOnly || statement.importClause?.isTypeOnly) return true;
  const bindings = statement.importClause?.namedBindings ?? statement.exportClause;
  return !statement.importClause?.name && bindings?.elements?.length > 0
    && bindings.elements.every(element => element.isTypeOnly);
}

function readAst(file, content, candidates, diagnostics, repo, findings, edges, styles) {
  const source = ts.createSourceFile(file, content.toString("utf8"), ts.ScriptTarget.Latest, true);
  if (source.parseDiagnostics.length) {
    for (const diagnostic of source.parseDiagnostics.slice(0, 10)) {
      diagnostics.push({ path: file, line: line(source, diagnostic.start ?? 0), kind: "parse_error",
        detail: ts.flattenDiagnosticMessageText(diagnostic.messageText, " ").slice(0, 220) });
    }
    return false;
  }
  const symbols = new Map();
  function visit(node, scope = []) {
    const name = functionName(node);
    const container = (ts.isClassDeclaration(node) || ts.isModuleDeclaration(node)) && node.name?.text;
    const next = name || container ? [...scope, name || container] : scope;
    if (name) {
      const symbol = next.join(".");
      const start = line(source, node.getStart(source));
      const end = line(source, node.getEnd() - 1);
      const occurrences = symbols.get(symbol) ?? [];
      occurrences.push({ start, end });
      symbols.set(symbol, occurrences);
    }
    if (ts.isCallExpression(node) && (node.expression.kind === ts.SyntaxKind.ImportKeyword
        || ts.isIdentifier(node.expression) && node.expression.text === "require")) {
      diagnostics.push({ path: file, line: line(source, node.getStart(source)), kind: "unsupported_import",
        detail: "Dynamic import or CommonJS call is outside the static graph." });
    }
    ts.forEachChild(node, child => visit(child, next));
  }
  visit(source);
  for (const [symbol, occurrences] of symbols) {
    if (occurrences.length > 1) {
      diagnostics.push({ path: file, line: occurrences[0].start, kind: "ambiguous_symbol", detail: symbol });
      continue;
    }
    const { start, end } = occurrences[0], span = end - start + 1;
    if (span <= 60) continue;
    findings.push(finding(repo, RULES.size, [file, symbol], {
      title: "Large function", category: "Maintainability", severity: "medium", path: file, symbol, start, end,
      evidence: [span + " physical lines, including blank lines and comments. Threshold: 60."],
      rationale: "A long function can make separate changes harder to review.",
      remediation: "Extract independently testable responsibilities into named functions.",
      verification: "Run the scanner again and check that this symbol is at or below 60 lines.",
    }));
  }
  for (const statement of source.statements) {
    if (ts.isImportEqualsDeclaration(statement)) {
      diagnostics.push({ path: file, line: line(source, statement.getStart(source)), kind: "unsupported_import",
        detail: "TypeScript import assignments are outside the static graph." });
    }
    if ((!ts.isImportDeclaration(statement) && !ts.isExportDeclaration(statement))
        || !statement.moduleSpecifier || !ts.isStringLiteral(statement.moduleSpecifier) || typeOnly(statement)) continue;
    const spec = statement.moduleSpecifier.text;
    const anchor = line(source, statement.moduleSpecifier.getStart(source));
    if (!spec.startsWith("./") && !spec.startsWith("../")) {
      if (spec.startsWith("@/") || spec.startsWith("~/") || spec.startsWith("#") || spec.startsWith("/")) {
        diagnostics.push({ path: file, line: anchor, kind: "unsupported_import", detail: spec.slice(0, 220) });
      }
      continue;
    }
    const target = resolveRelative(file, spec, candidates);
    const asset = styles && ts.isImportDeclaration(statement) && relativePath(file, spec);
    if (asset && asset.endsWith(".css") && styles.files.has(asset)) styles.count++;
    else if (target) edges.push({ source: file, target, line: anchor });
    else diagnostics.push({ path: file, line: anchor, kind: "unresolved_import", detail: spec.slice(0, 220) });
  }
  return true;
}

// Iterative traversal keeps the call stack bounded on long import chains.
function addCycles(repo, nodes, edges, findings) {
  const forward = new Map(nodes.map(node => [node, []]));
  const reverse = new Map(nodes.map(node => [node, []]));
  for (const edge of edges) {
    forward.get(edge.source).push(edge);
    reverse.get(edge.target).push(edge.source);
  }
  const visited = new Set(), finished = [];
  for (const node of nodes) {
    if (visited.has(node)) continue;
    const stack = [[node, 0]];
    visited.add(node);
    while (stack.length) {
      const frame = stack.at(-1), outgoing = forward.get(frame[0]);
      if (frame[1] >= outgoing.length) { finished.push(frame[0]); stack.pop(); continue; }
      const target = outgoing[frame[1]++].target;
      if (!visited.has(target)) { visited.add(target); stack.push([target, 0]); }
    }
  }
  const assigned = new Set();
  for (const node of finished.reverse()) {
    if (assigned.has(node)) continue;
    const members = [], stack = [node];
    assigned.add(node);
    while (stack.length) {
      const current = stack.pop();
      members.push(current);
      for (const parent of reverse.get(current)) if (!assigned.has(parent)) { assigned.add(parent); stack.push(parent); }
    }
    const root = members.sort()[0], memberSet = new Set(members);
    const first = forward.get(root).find(edge => memberSet.has(edge.target));
    if (!first) continue;
    const queue = [first.target], previous = new Map([[first.target, null]]);
    for (let cursor = 0; cursor < queue.length && !previous.has(root); cursor++) {
      for (const edge of forward.get(queue[cursor])) {
        if (memberSet.has(edge.target) && !previous.has(edge.target)) {
          previous.set(edge.target, edge);
          queue.push(edge.target);
        }
      }
    }
    const tail = [];
    for (let at = root; previous.get(at); at = previous.get(at).source) tail.push(previous.get(at));
    const witness = [first, ...tail.reverse()];
    findings.push(finding(repo, RULES.cycle, members, {
      title: "Static import cycle", category: "Architecture", severity: "medium", path: root,
      symbol: null, start: first.line, end: first.line,
      evidence: [members.length + " linked module(s).",
        ...witness.slice(0, 10).map(edge => edge.source + ":" + edge.line + " → " + edge.target)],
      rationale: "Circular references can couple module initialization and changes.",
      remediation: "Move the shared contract to a dependency both modules can import independently.",
      verification: "Verify all participating modules scan and the cycle no longer appears.",
    }));
  }
}

function scanLockfile(repo, files, index, findings, diagnostics, coverage) {
  const file = "package-lock.json";
  let lock;
  try { lock = JSON.parse(files.get(file)?.toString() ?? "null"); } catch { /* reported below */ }
  if (lock?.lockfileVersion !== 3 || !lock.packages || typeof lock.packages !== "object"
      || Array.isArray(lock.packages)) {
    diagnostics.push({ path: file, line: null, kind: "lockfile_unsupported", detail: "A supported root npm v3 lockfile is required." });
    return;
  }
  const local = coverage ? localWorkspaces(files, lock.packages) : null;
  if (coverage) {
    coverage.localWorkspaces = local.verified.size;
    coverage.workspaceLinks = local.links.size;
  }
  if (!(index?.source === "OSV" || Array.isArray(index?.records))) {
    diagnostics.push({ path: file, line: null, kind: "advisory_unavailable", detail: "No fresh npm advisory index was available for this scan." });
    return;
  }
  const matches = new Map();
  const uncertain = new Set();
  for (const [location, fact] of Object.entries(lock.packages)) {
    if (location === "" || local?.verified.has(location) || local?.links.has(location)) continue;
    const name = /(?:^|\/)node_modules\/((?:@[a-z\d_.-]+\/)?[a-z\d_.-]+)$/i.exec(location)?.[1];
    const artifact = name?.split("/").at(-1);
    const expected = "https://registry.npmjs.org/" + name + "/-/" + artifact + "-" + fact?.version + ".tgz";
    if (!name || !semver.valid(fact?.version) || fact?.link || (fact?.name && fact.name !== name)
        || fact?.resolved !== expected) {
      diagnostics.push({ path: file, line: null, kind: "unsupported_package", detail: location.slice(0, 220) });
      continue;
    }
    const matched = matchAdvisories(index, name, fact.version);
    if (matched.uncertain) uncertain.add(name);
    for (const advisory of matched.matches) {
      const key = name + ":" + advisory.id;
      const match = matches.get(key) ?? { name, advisory, installs: new Set(), basis: new Set(), fixed: new Set() };
      match.installs.add((fact.version + " at " + location).slice(0, 512));
      match.basis.add(advisory.basis);
      if (advisory.fixed) match.fixed.add(advisory.fixed);
      matches.set(key, match);
    }
  }
  for (const name of uncertain) {
    diagnostics.push({ path: file, line: null, kind: "advisory_range_unsupported", detail: name });
  }
  for (const { name, advisory, installs, basis, fixed } of matches.values()) {
    findings.push(finding(repo, RULES.advisory, [file, name, advisory.id], {
      title: "Known dependency advisory", category: "Dependencies", severity: advisory.severity, path: file,
      symbol: name, start: null, end: null,
      evidence: [advisory.id + " · npm · " + (index.origin === "github-reviewed" ? "GitHub reviewed · " : "") + index.revision, ...[...basis].sort().slice(0, 3),
        ...(fixed.size ? ["Published fixed releases: " + [...fixed].sort().slice(0, 2).join(", ").slice(0, 300)]
          : ["A fixed release was not reported for this match."]), ...[...installs].sort().slice(0, 8)],
      rationale: index.source === "OSV" ? "The installed version matches published npm advisory data from OSV."
        : "The resolved version matches this synthetic advisory's affected range.",
      remediation: fixed.size ? "Review the reported fixed releases and select a compatible unaffected version."
        : "Review the upstream advisory and update to an unaffected release when available.",
      verification: "Rescan the lockfile with comparable advisory data and verify no affected install remains.",
    }));
  }
}

export function analyze(root, repo, index, analyzer = CURRENT_ANALYZER) {
  return analyzeFiles(readTree(root), repo, index, null, analyzer);
}

export function analyzeFiles({ files, excluded }, repo, index, commit = null, analyzer = CURRENT_ANALYZER) {
  if (![LEGACY_ANALYZER, CURRENT_ANALYZER].includes(analyzer)) throw new Error("Unknown analyzer revision");
  const styles = analyzer === CURRENT_ANALYZER ? { files, count: 0 } : null;
  const extraCoverage = styles ? { localWorkspaces: 0, workspaceLinks: 0 } : null;
  const sourceDigest = sha(JSON.stringify([...files].sort(([a], [b]) => a.localeCompare(b, "en"))
    .map(([file, bytes]) => [file, sha(bytes)])));
  const candidates = new Set([...files.keys()].filter(isSource));
  const diagnostics = [], findings = [], edges = [], nodes = [];
  for (const file of candidates) {
    if (readAst(file, files.get(file), candidates, diagnostics, repo, findings, edges, styles)) nodes.push(file);
  }
  const parsed = new Set(nodes);
  const validEdges = edges.filter(edge => parsed.has(edge.target));
  addCycles(repo, nodes, validEdges, findings);
  scanLockfile(repo, files, index, findings, diagnostics, extraCoverage);
  return {
    snapshot: commit ?? sourceDigest, ...(commit ? { sourceDigest } : {}), analyzer, compiler: ts.version,
    advisory: index?.revision ?? "unavailable",
    status: diagnostics.length ? "partial" : "complete",
    coverage: { eligible: candidates.size, parsed: nodes.length, excluded: excluded.length,
      excludedPaths: excluded.slice(0, 100), diagnosticsTotal: diagnostics.length,
      ...(styles ? { localStyleImports: styles.count, ...extraCoverage } : {}) },
    diagnostics: diagnostics.slice(0, 100),
    findings: findings.sort((a, b) => a.fingerprint.localeCompare(b.fingerprint, "en")),
    graph: { nodes, edges: validEdges },
  };
}
