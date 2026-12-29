/**
 * Replay merged diffs against the relative imports in one checkout. The graph
 * describes the files here today, including type imports and re-exports.
 */
import { isBuiltin } from "node:module";
import { posix as path } from "node:path";

import { quantile } from "./ledger-lib.ts";

const EXTENSIONS = [".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts"];
export const isCode = (file: string): boolean => EXTENSIONS.includes(path.extname(file));
export interface Pull {
  number: number;
  title: string;
  files: string[];
  /** Whether CI is known to have skipped the tests for this PR. Leave out when nobody checked. */
  ciSkipped?: boolean;
}

interface ClosedPull { number: number; title: string; merged_at: string | null; updated_at: string }
interface ChangedFile { filename: string; previous_filename?: string }

/** Pages of 100, newest update first. A later page's merges cannot be newer than its updates. */
export function newestMerged(count: number, listPage: (page: number) => ClosedPull[], listFiles: (number: number, page: number) => ChangedFile[]): Pull[] {
  const merged: ClosedPull[] = [];
  for (let page = 1; ; page++) {
    const rows = listPage(page);
    merged.push(...rows.filter((p) => p.merged_at !== null));
    merged.sort((a, b) => b.merged_at!.localeCompare(a.merged_at!) || b.number - a.number);
    if (merged.length > count) merged.length = count;
    if (rows.length < 100 || (merged.length === count && rows.at(-1)!.updated_at < merged[count - 1]!.merged_at!)) break;
  }
  return merged.map(({ number, title }) => {
    const files: string[] = [];
    for (let page = 1; ; page++) {
      const rows = listFiles(number, page);
      for (const row of rows) {
        if (row.previous_filename) files.push(row.previous_filename);
        files.push(row.filename);
      }
      if (rows.length < 100) break;
      // The files endpoint stops at 3,000. A partial diff could hide a full-run reason.
      if (page === 30) throw new Error(`PR #${number} reached the API file limit: supply complete paths with --prs-file`);
    }
    return { number, title, files };
  });
}

// Keep quoted strings intact: a URL in one must not hide the import after it.
function withoutComments(source: string): string {
  return source.replace(/"(?:\\[\s\S]|[^"\\])*"|'(?:\\[\s\S]|[^'\\])*'|`(?:\\[\s\S]|[^`\\])*`|\/\/[^\n]*|\/\*[\s\S]*?(?:\*\/|$)/g,
    (part) => part.startsWith("/") ? " " : part);
}

function imports(source: string): string[] {
  // Match at the from-clause so named, type and multiline re-exports work alike.
  // Consume other quoted text whole so examples in strings add no imports.
  const pattern = /\b(?:import|require)\s*\(\s*(["'])([^"'\n]+)\1\s*(?=[,)])|\b(?:import|from)\s*(["'])([^"'\n]+)\3|"(?:\\[\s\S]|[^"\\])*"|'(?:\\[\s\S]|[^'\\])*'|`(?:\\[\s\S]|[^`\\])*`/g;
  const out: string[] = [];
  for (const m of source.matchAll(pattern)) {
    const specifier = m[2] ?? m[4];
    if (specifier) out.push(specifier);
  }
  return out;
}

function resolveImport(files: Map<string, string>, from: string, specifier: string): string | undefined {
  const base = path.join(path.dirname(from), specifier);
  if (files.has(base)) return base;
  for (const ext of EXTENSIONS) if (files.has(base + ext)) return base + ext;
  for (const ext of EXTENSIONS) {
    const index = path.join(base, "index" + ext);
    if (files.has(index)) return index;
  }
  if (base.endsWith(".js")) {
    for (const ext of [".ts", ".tsx"]) {
      const ts = base.slice(0, -3) + ext;
      if (files.has(ts)) return ts;
    }
  }
}

/**
 * An import that points into this repository through a path alias, a base folder or a workspace
 * name. The graph has no edge for it. With no list of declared packages, only the usual alias
 * prefixes are certain.
 */
function isUnfollowed(specifier: string, packages?: Set<string>): boolean {
  if (/^[@~]\/|^#/.test(specifier)) return true;
  if (!packages || /^[./]|^[a-z]+:/i.test(specifier) || isBuiltin(specifier)) return false;
  return !packages.has(specifier.split("/", specifier.startsWith("@") ? 2 : 1).join("/"));
}

const PATH_READ = /\b(?:readFileSync|readdirSync|spawn(?:Sync)?|execFile(?:Sync)?|__dirname)\b|\b(?:readFile|readdir|exec|fork)\s*\(|\bprocess\s*\.\s*cwd\b|\bimport\s*\.\s*meta\s*\.\s*(?:url|dirname|filename|resolve)\b/;

export const DEFAULT_TEST_DIRS = ["test", "tests", "__tests__", "spec", "e2e", "fixtures", "__fixtures__", "__snapshots__"];

export function buildGraph(files: Map<string, string>, matchesTest: (file: string) => boolean, testDirs?: string[], packages?: Set<string>) {
  const tests = [...files.keys()].filter(matchesTest).sort();
  if (!tests.length) throw new Error("no test files matched: check --root and the test pattern");
  // Apply the rule to changed paths too, even if a whole directory was deleted.
  function testFolder(file: string): string | undefined {
    if (testDirs) return testDirs.find((dir) => dir === "." || file.startsWith(dir + "/"));
    const parts = file.split("/").slice(0, -1);
    const i = parts.findIndex((dir) => DEFAULT_TEST_DIRS.includes(dir));
    if (i >= 0) return parts.slice(0, i + 1).join("/");
  }
  const testFolders = new Set(testDirs);
  const codeFolders = new Set([...files.keys()].map((f) => path.dirname(f)));
  const readsPaths = new Set<string>();
  const edges = new Map<string, string[]>();
  const unresolvedImports: { file: string; specifier: string }[] = [];
  for (const [file, raw] of files) {
    const folder = testFolder(file);
    if (folder) testFolders.add(folder);
    const source = withoutComments(raw);
    if (matchesTest(file) || folder) {
      // Leave interpolated templates intact: their expressions can contain real reads.
      const code = source.replace(/"(?:\\[\s\S]|[^"\\])*"|'(?:\\[\s\S]|[^'\\])*'|`(?:\\[\s\S]|[^`\\])*`/g,
        (literal) => literal.startsWith("`") && literal.includes("${") ? literal : " ");
      if (PATH_READ.test(code)) readsPaths.add(file);
    }
    const deps: string[] = [];
    for (const specifier of new Set(imports(source))) {
      if (isUnfollowed(specifier, packages)) unresolvedImports.push({ file, specifier });
      const dep = /^\.\.?(?:\/|$)/.test(specifier) ? resolveImport(files, file, specifier) : undefined;
      if (dep) deps.push(dep);
    }
    edges.set(file, deps);
  }

  const reachedBy = new Map<string, Set<string>>();
  const alwaysRun = new Set<string>();
  for (const test of tests) {
    const stack = [test];
    while (stack.length) {
      const file = stack.pop()!;
      const visitors = reachedBy.get(file) ?? new Set<string>();
      if (visitors.has(test)) continue;
      visitors.add(test);
      reachedBy.set(file, visitors);
      if (readsPaths.has(file) && (file === test || !matchesTest(file))) alwaysRun.add(test);
      for (const dep of edges.get(file)!) stack.push(dep);
    }
  }
  return { tests, testFolders: [...testFolders].sort(), testFolder, matchesTest, codeFolders, reachedBy, alwaysRun,
    unresolvedImports: unresolvedImports.sort((a, b) => a.file.localeCompare(b.file) || a.specifier.localeCompare(b.specifier)) };
}

type Graph = ReturnType<typeof buildGraph>;

/** Root-level code flags sibling data. A nested code directory also covers its data subfolders. */
function underCode(file: string, folders: Set<string>): boolean {
  let dir = path.dirname(file);
  if (dir === ".") return folders.has(dir);
  while (dir !== ".") {
    if (folders.has(dir)) return true;
    dir = path.dirname(dir);
  }
  return false;
}

const PROGRAM = /\.(?:py|sh|bash|zsh|rb|pl|php|go|rs|java|kt|cs|c|cc|cpp|swift|ps1|bat)$/i;

function fullReason(file: string, graph: Graph, testFolder?: string, runner?: string): string | null {
  const name = path.basename(file);
  if (file.startsWith(".github/")) return "CI config";
  if (runner ? file === runner : /^scripts\/run-tests\.[^/]+$/.test(file)) return "test runner";
  if (/^(?:package-lock\.json|pnpm-lock\.yaml|yarn\.lock|bun\.lock.*)$/.test(name)) return "lock file";
  if (name === "package.json") return "package manifest";
  if (/^tsconfig.*\.json$/.test(name)) return "TypeScript config";
  if (isCode(file)) {
    if (testFolder && !graph.matchesTest(file)) return "test support";
  } else {
    if (/(?:^|\/)(?:fixtures|__fixtures__|__snapshots__)\//.test(file)) return "fixture or snapshot";
    if (/\.md$/i.test(file) || (/(?:^|\/)docs\//.test(file) && !PROGRAM.test(file))) return null;
    if (underCode(file, graph.codeFolders)) return "non-code file under code";
    // The graph cannot say who uses it: a test may start this program or read this file.
    return "unsupported file";
  }
  return null;
}

export const DEFAULT_KINDS: Record<string, string[]> = {
  docs: ["docs/"], pages: ["src/pages/", "src/web/", "test/e2e/"], core: ["src/core/"], server: ["src/server/"],
};

function classify(files: string[], rules: Record<string, string[]>): string {
  if (files.length && files.every((f) => /\.md$/i.test(f) || rules.docs!.some((prefix) => f.startsWith(prefix)))) return "docs";
  const kinds = Object.keys(rules).filter((k) => k !== "docs" && files.some((f) => rules[k]!.some((prefix) => f.startsWith(prefix))));
  if (kinds.length > 1) return "mixed";
  return kinds[0] ?? "other";
}

/** Section 0 uses the maximum observed seconds per file across shards. */
export function parseTimes(text: string): Map<string, number> {
  const times = new Map<string, number>();
  for (const line of text.split(/\r?\n/)) {
    const cols = line.split("\t");
    if (cols.length !== 3) continue;
    const [raw, status, file] = cols.map((c) => c.trim());
    const seconds = Number(raw);
    if (!raw || !status || !file || !Number.isFinite(seconds) || seconds < 0) continue;
    const key = path.normalize(file);
    times.set(key, Math.max(times.get(key) ?? 0, seconds));
  }
  return times;
}

export function replay(graph: Graph, pulls: Pull[], rules = DEFAULT_KINDS, runner?: string, times?: Map<string, number>) {
  const { tests, reachedBy, alwaysRun } = graph;
  const testFolders = new Set(graph.testFolders);
  const timedTests = times ? tests.filter((t) => times.has(t)).length : null;
  // A missing duration is unknown. Treating it as zero would manufacture a time saving.
  const seconds = (selected: string[]) => selected.reduce((sum, t) => sum + times!.get(t)!, 0);
  const totalSeconds = timedTests === tests.length ? seconds(tests) : 0;
  const prs = pulls.map(({ number, title, files, ciSkipped }) => {
    const reasons: string[] = [];
    const reasonKinds = new Set<string>();
    const affected = new Set(alwaysRun);
    for (const file of new Set(files)) {
      const folder = graph.testFolder(file);
      if (folder) testFolders.add(folder);
      const reason = fullReason(file, graph, folder, runner);
      if (reason) {
        reasonKinds.add(reason);
        const detail = reason === "test support" && reachedBy.has(file) ? " (imported helper)" : "";
        reasons.push(`${reason}${detail}: ${file}`);
      }
      for (const test of reachedBy.get(file) ?? []) affected.add(test);
    }
    // What CI did is evidence. Without it, a docs-only change is only presumed to skip the tests.
    const skippedAlready = ciSkipped ?? (reasons.length === 0 && !files.some(isCode));
    const skipEvidence = skippedAlready ? (ciSkipped === undefined ? "inferred" : "measured") : null;
    const forcedFull = !skippedAlready && reasons.length > 0;
    let selected: string[] = [];
    if (forcedFull) selected = tests;
    else if (!skippedAlready) selected = tests.filter((t) => affected.has(t));
    return {
      number, title, kind: classify(files, rules), forcedFull, skippedAlready, skipEvidence, reasons, reasonKinds: [...reasonKinds], selected,
      fileShare: skippedAlready ? null : selected.length / tests.length,
      timeShare: !skippedAlready && totalSeconds > 0 ? seconds(selected) / totalSeconds : null,
    };
  });
  const summary = (kind: string, group: typeof prs) => {
    const running = group.filter((pr) => !pr.skippedAlready);
    const unforced = running.filter((pr) => !pr.forcedFull);
    const reasonCounts: Record<string, number> = {};
    for (const pr of running) {
      for (const reason of pr.reasonKinds) reasonCounts[reason] = (reasonCounts[reason] ?? 0) + 1;
    }
    return {
      kind, prs: group.length, forcedFull: running.length - unforced.length, skippedAlready: group.length - running.length, reasonCounts,
      medianFileShare: quantile(running.map((pr) => pr.fileShare!), 0.5),
      medianUnforcedFileShare: quantile(unforced.map((pr) => pr.fileShare!), 0.5),
      medianTimeShare: quantile(running.flatMap((pr) => pr.timeShare ?? []), 0.5),
    };
  };
  const kinds = [...Object.keys(rules), "mixed", "other"].map((kind) => summary(kind, prs.filter((pr) => pr.kind === kind)));
  const fanIn = [...reachedBy].map(([file, visitors]) => ({ file, count: visitors.size, share: visitors.size / tests.length }))
    .sort((a, b) => b.count - a.count || a.file.localeCompare(b.file));
  const topFanIn = fanIn.slice(0, 10);
  return {
    note: "Report only: selection replay does not change what CI runs.",
    rules, testFolders: [...testFolders].sort(), testCount: tests.length, alwaysRun: [...alwaysRun], timedTests,
    prs, kinds, overall: summary("overall", prs), topFanIn, warnings: topFanIn.filter((f) => f.share > 0.5),
    measuredSkips: prs.filter((pr) => pr.skipEvidence === "measured").length,
    unresolvedImports: graph.unresolvedImports,
    highFanInCount: fanIn.filter((f) => f.share > 0.5).length,
  };
}

export function renderReplay(report: ReturnType<typeof replay>): string {
  const pct = (share: number | null) => share === null ? "—" : `${Number((100 * share).toFixed(1))}%`;
  const lines = [
    report.note,
    `${report.testCount} tests in the current checkout, ${report.alwaysRun.length} always-run (the test itself or a helper it reaches in a dedicated test folder reads by path).`,
    `Test folders: ${report.testFolders.join(", ") || "none"}.`,
    "Kinds: docs if every path is .md or under a docs prefix. Otherwise one matching prefix kind, mixed for several, other for none.",
    Object.entries(report.rules).map(([k, v]) => `${k}=${v.join(",")}`).join("  "),
    "Medians use the ledger's nearest-rank p50 over PRs that run tests. Unforced leaves forced full runs out.",
  ];
  if (report.overall.skippedAlready) lines.push(`Skipped already: ${report.measuredSkips} measured (ciSkipped in --prs-file), ${report.overall.skippedAlready - report.measuredSkips} inferred from docs-only paths. Check an inferred skip against its CI run.`);
  const missed = report.unresolvedImports;
  if (missed.length) {
    lines.push(`WARNING ${missed.length} imports were not followed (a path alias, a base folder or a workspace name), so the selections can be too low:`);
    for (const m of missed.slice(0, 10)) lines.push(`  ${m.file}: ${m.specifier}`);
    if (missed.length > 10) lines.push(`  and ${missed.length - 10} more (--json lists all)`);
  }
  const timed = report.timedTests !== null;
  if (timed) lines.push(`Timings for ${report.timedTests}/${report.testCount} tests. Time share needs every test timed and a positive total.`);
  const table = [["kind", "PRs", "full", "skipped already", "median files", "unforced files", ...(timed ? ["median time"] : []), "forced full by reason (PRs)"]];
  for (const row of [...report.kinds, report.overall]) {
    table.push([row.kind, String(row.prs), String(row.forcedFull), String(row.skippedAlready), pct(row.medianFileShare),
      pct(row.medianUnforcedFileShare), ...(timed ? [pct(row.medianTimeShare)] : []),
      Object.entries(row.reasonCounts).map(([reason, count]) => `${reason} ${count}`).join(", ") || "—"]);
  }
  const widths = table[0]!.map((_, i) => Math.max(...table.map((r) => r[i]!.length)));
  lines.push("", ...table.map((r) => r.map((s, i) => s.padEnd(widths[i]!)).join("  ").trimEnd()), "", "Top fan-in (tests reaching each file):");
  for (const f of report.topFanIn) lines.push(`${f.count}/${report.testCount}  ${pct(f.share)}  ${f.file}`);
  for (const f of report.warnings) lines.push(`WARNING ${f.file} (${pct(f.share)}): one change here runs most tests`);
  lines.push(`${report.highFanInCount} files are reached by more than 50% of tests`);
  return lines.join("\n");
}
