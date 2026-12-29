/**
 * Estimate affected-test selection against past merged PRs. Plain node 22.18+.
 *
 *   node SKILL/scripts/selection-replay.ts --repo owner/name --prs 90 --tests 'test/*.test.ts'
 *   node SKILL/scripts/selection-replay.ts --root . --prs-file prs.json --tests-regex '\.test\.tsx?$' --json
 *
 * Saved PRs are an array of {number, title, files: [paths]}, newest first.
 * Add ciSkipped: true or false when the PR's CI run shows whether the tests ran.
 * Include both names of a renamed file. Input paths are relative to --root.
 */
import { execFileSync } from "node:child_process";
import { readdirSync, readFileSync } from "node:fs";
import { join, posix, resolve } from "node:path";

import { buildGraph, DEFAULT_KINDS, DEFAULT_TEST_DIRS, isCode, newestMerged, parseTimes, type Pull, renderReplay, replay } from "./selection-replay-lib.ts";

const USAGE = "usage: selection-replay.ts (--tests glob | --tests-regex pattern) (--repo owner/name | --prs-file file.json) " +
  "[--root dir] [--prs N] [--kind name=prefix/,prefix/]... [--test-dirs a/,b/] [--runner path] [--times file.tsv] [--json]";
const args = process.argv.slice(2);
const SKIP = new Set(["node_modules", ".git", "dist", "build", "coverage"]);

/** The code, and the names of outside packages when a package.json declares any. */
function sources(root: string): { files: Map<string, string>; packages?: Set<string> } {
  const files = new Map<string, string>();
  const manifests: Record<string, unknown>[] = [];
  function walk(dir: string): void {
    for (const entry of readdirSync(join(root, dir), { withFileTypes: true })) {
      const file = posix.join(dir, entry.name);
      if (entry.isDirectory() && !SKIP.has(entry.name)) walk(file);
      if (entry.isFile() && entry.name === "package.json") manifests.push(JSON.parse(readFileSync(join(root, file), "utf-8")));
      if (entry.isFile() && isCode(file)) files.set(file, readFileSync(join(root, file), "utf-8"));
    }
  }
  walk("");
  if (!manifests.length) return { files };
  const packages = new Set<string>();
  for (const manifest of manifests) {
    for (const field of ["dependencies", "devDependencies", "peerDependencies", "optionalDependencies"]) {
      for (const [name, version] of Object.entries(manifest[field] ?? {})) {
        if (!/^(?:workspace|file|link|portal):/.test(String(version))) packages.add(name.replace(/^@types\//, ""));
      }
    }
  }
  for (const manifest of manifests) packages.delete(String(manifest.name)); // a local package is not an outside one
  return { files, packages };
}

function savedPulls(text: string): Pull[] {
  const rows: unknown = JSON.parse(text);
  if (!Array.isArray(rows)) throw new Error("--prs-file: expected an array of merged PRs");
  for (const row of rows) {
    if (!row || !Number.isSafeInteger(row.number) || row.number < 1 || typeof row.title !== "string" ||
        ![undefined, true, false].includes(row.ciSkipped) || !Array.isArray(row.files) || !row.files.every((f: unknown) => typeof f === "string" && f && !posix.isAbsolute(f) && !f.split("/").includes(".."))) {
      throw new Error("--prs-file: expected {number, title, files: [repo-relative paths]} for each PR, with an optional ciSkipped: true or false");
    }
  }
  return rows.map((row) => ({ number: row.number, title: row.title, files: row.files.map((f: string) => posix.normalize(f)), ciSkipped: row.ciSkipped }));
}

function githubPulls(repo: string, count: number): Pull[] {
  if (!/^[\w.-]+\/[\w.-]+$/.test(repo) || repo.split("/").some((p) => p === "." || p === "..")) throw new Error("--repo: expected owner/name");
  const api = (endpoint: string, query: string): string => execFileSync("gh", ["api", endpoint, "--jq", query],
    { encoding: "utf-8", stdio: ["ignore", "pipe", "pipe"], maxBuffer: 64 * 1024 * 1024 });
  const pulls = `repos/${repo}/pulls`;
  return newestMerged(count,
    (page) => JSON.parse(api(`${pulls}?state=closed&per_page=100&sort=updated&direction=desc&page=${page}`,
      "[.[] | {number,title,merged_at,updated_at}]")),
    (number, page) => JSON.parse(api(`${pulls}/${number}/files?per_page=100&page=${page}`, "[.[] | {filename,previous_filename}]")));
}

function main(): void {
  const options = new Map<string, string>();
  const rules = { ...DEFAULT_KINDS };
  let json = false;
  for (let i = 0; i < args.length; i++) {
    const name = args[i]!;
    if (name === "--json") { json = true; continue; }
    if (!["--root", "--repo", "--prs", "--prs-file", "--tests", "--tests-regex", "--test-dirs", "--runner", "--times", "--kind"].includes(name)) {
      throw new Error(`unknown argument: ${name}`);
    }
    const value = args[++i];
    if (!value || value.startsWith("--")) throw new Error(`${name} needs a value`);
    if (name === "--kind") {
      const m = /^([a-z][a-z0-9-]*)=(.+)$/.exec(value);
      if (!m || ["other", "mixed", "overall", "constructor"].includes(m[1]!)) throw new Error("--kind: expected name=prefix/,prefix/");
      const prefixes = m[2]!.split(",");
      if (prefixes.some((p) => !p || p.startsWith("/"))) throw new Error("--kind: expected repo-relative prefixes");
      rules[m[1]!] = prefixes;
    } else options.set(name, value);
  }
  const root = resolve(options.get("--root") ?? ".");
  const glob = options.get("--tests");
  const pattern = options.get("--tests-regex");
  const saved = options.get("--prs-file");
  const repo = options.get("--repo");
  if (Boolean(glob) === Boolean(pattern) || (!repo && !saved)) {
    console.error(USAGE);
    process.exitCode = 2;
    return;
  }
  const n = options.get("--prs");
  if (n && !/^[1-9]\d{0,4}$/.test(n)) throw new Error("--prs: expected a whole number from 1 to 99999");
  const regex = pattern ? new RegExp(pattern) : null;
  const testDirs = options.get("--test-dirs")?.split(",").map((value) => {
    const dir = value.trim();
    if (!dir || posix.isAbsolute(dir) || dir.split("/").includes("..")) throw new Error("--test-dirs: expected repo-relative directories");
    return posix.normalize(dir).replace(/\/$/, "");
  });
  const { files, packages } = sources(root);
  const graph = buildGraph(files, (f) => regex ? regex.test(f) : posix.matchesGlob(f, glob!), testDirs, packages);
  const pulls = saved ? savedPulls(readFileSync(resolve(root, saved), "utf-8")).slice(0, n ? Number(n) : undefined)
    : githubPulls(repo!, Number(n ?? 90));
  const times = options.get("--times");
  const runner = options.get("--runner");
  const report = replay(graph, pulls, rules, runner && posix.normalize(runner), times ? parseTimes(readFileSync(resolve(root, times), "utf-8")) : undefined);
  console.log(json ? JSON.stringify(report, null, 2) : renderReplay(report));
}

try {
  if (args.includes("--help")) console.log([
    USAGE, "Read the newest merged PRs (default 90), or a saved array of {number, title, files: [paths]}, newest first.",
    "Paths are relative to --root (default cwd). --kind replaces that kind's prefixes. The default runner is scripts/run-tests.*.",
    `Dedicated test folders match any directory named ${DEFAULT_TEST_DIRS.join(", ")}. --test-dirs replaces these with root-relative paths.`,
    "Timings are tab-separated seconds, status and test path. With repeated paths, the longest timing counts.",
  ].join("\n"));
  else main();
} catch (err) {
  console.error(err instanceof Error ? err.message : String(err));
  process.exitCode = 1;
}
