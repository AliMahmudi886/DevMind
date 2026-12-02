import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { analyze, analyzeFiles } from "./analyze.mjs";
import { analyzeArchive } from "./archive.mjs";
import { loadOsvIndex } from "./advisory.mjs";

const [revision, ...args] = process.argv.slice(2);
let result;
if (revision === "github") {
  const [commit, id, key, analyzer, indexRevision] = args;
  if (!/^[0-9a-f]{32}$/.test(key) || !/^[1-9][0-9]{0,18}$/.test(id)) throw new Error("Invalid archive selector");
  const tree = analyzeArchive("/spool/requests/" + key + ".tar.gz", commit);
  const index = indexRevision ? loadOsvIndex("/spool/requests/" + key + ".advisory.json", indexRevision) : null;
  result = analyzeFiles(tree, "github:" + id, index, commit, analyzer);
} else {
  if (!["baseline", "remediated"].includes(revision)) throw new Error("Unknown fixture revision");
  const fixtures = new URL("../fixtures/", import.meta.url);
  const index = JSON.parse(readFileSync(new URL("advisories.json", fixtures), "utf8"));
  result = analyze(fileURLToPath(new URL(revision, fixtures)), "northstar-fixture", index, args[0]);
}
process.stdout.write(JSON.stringify(result));
