function manifest(files, location) {
  try {
    return JSON.parse(files.get(location)?.toString() ?? "null");
  } catch {
    return null;
  }
}

function parts(value, pattern = false) {
  if (typeof value !== "string" || !value || value.length > 450) return null;
  const segments = value.replace(/^\.\//, "").replace(/\/$/, "").split("/");
  if (!segments.every(segment => pattern && segment === "*" ||
      /^[A-Za-z0-9._-]+$/.test(segment) && segment !== "." && segment !== ".." && segment !== "node_modules")) return null;
  return segments;
}

function declared(location, patterns) {
  return patterns.some(pattern => location.length === pattern.length
    && location.every((part, index) => pattern[index] === "*" || pattern[index] === part));
}

function patterns(value) {
  return Array.isArray(value) ? value.slice(0, 128).map(entry => parts(entry, true)).filter(Boolean) : [];
}

export function localWorkspaces(files, packages) {
  const root = manifest(files, "package.json");
  const sourcePatterns = patterns(root?.workspaces);
  const lockPatterns = packages[""]?.workspaces;
  const mirroredPatterns = patterns(lockPatterns);
  const verified = new Map(), links = new Set();
  if (!sourcePatterns.length) return { verified, links };
  for (const [location, fact] of Object.entries(packages)) {
    const target = parts(location);
    if (!target || location !== target.join("/") || fact?.link || fact?.resolved !== undefined || !declared(target, sourcePatterns)
        || (lockPatterns !== undefined && !declared(target, mirroredPatterns))) continue;
    const local = manifest(files, target.join("/") + "/package.json");
    if (typeof local?.name === "string" && /^(?:@[a-z\d_.-]+\/)?[a-z\d_.-]+$/.test(local.name)
        && local.name === fact?.name && (fact.version === undefined || local.version === fact.version)) {
      verified.set(target.join("/"), local.name);
    }
  }
  for (const [location, fact] of Object.entries(packages)) {
    if (fact?.link !== true) continue;
    const target = parts(fact.resolved);
    const name = target && verified.get(target.join("/"));
    if (name && location === "node_modules/" + name && (!fact.name || fact.name === name)) links.add(location);
  }
  return { verified, links };
}
