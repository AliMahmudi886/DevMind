import { readFileSync } from "node:fs";
import { analyze } from "./analyze.mjs";

const [revision] = process.argv.slice(2);
if (!["baseline", "remediated"].includes(revision)) throw new Error("Unknown fixture revision");
const fixtures = new URL("../fixtures/", import.meta.url);
const advisory = JSON.parse(readFileSync(new URL("advisories.json", fixtures), "utf8"));
const { fileURLToPath } = await import("node:url");
const result = analyze(fileURLToPath(new URL(revision, fixtures)), "northstar-fixture", advisory);
process.stdout.write(JSON.stringify(result));
