// Run: node --test tests/*.test.ts   (Node 22.18+; no installs)
import { test, type TestContext } from "node:test";
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { buildGraph, newestMerged, type Pull, renderReplay, replay } from "../scripts/selection-replay-lib.ts";

const CLI = join(dirname(fileURLToPath(import.meta.url)), "..", "scripts", "selection-replay.ts");
const tests = ["test/unit/a.test.ts", "test/unit/b.test.ts", "test/unit/c.test.ts", "test/unit/d.test.ts", "test/unit/e.test.ts"];
const [a, b, c, d, e] = tests;
const files: Record<string, string> = {
  "src/core/hub.ts": "export { load } from './indexer';",
  "src/core/indexer/index.ts": "import '../hub'; export function load() {}",
  "src/server/service.mts": "export * from '../core/hub.js';",
  "src/web/page.tsx": "export const page = 1;",
  "src/server/unrelated.cjs": "",
  [a!]: "import {\nload\n} from '../../src/core/hub.js';",
  [b!]: "require('../../src/server/service');",
  [c!]: "import '../../src/web/page.js'; const later = () => import('../../src/core/hub');",
  [d!]: "import { readFileSync } from 'node:fs'; readFileSync('data');",
  [e!]: "import '../support/helper';",
  "test/support/helper.ts": "export { where } from './where';",
  "test/support/where.ts": "export const where = import.meta.dirname;",
  "test/support/setup.ts": "",
  "test/fixtures/input.json": "{}",
  "docs/guide.md": "# Guide",
  "scripts/run-tests.sh": "",
  "node_modules/ignored/no.test.ts": "",
  "dist/ignored.test.ts": "",
};

const pulls: Pull[] = [
  { number: 10, title: "Hub", files: ["src/core/hub.ts"] },
  { number: 9, title: "Server", files: ["src/server/service.mts"] },
  { number: 8, title: "Page", files: ["src/web/page.tsx"] },
  { number: 7, title: "Unrelated code", files: ["src/server/unrelated.cjs"] },
  { number: 6, title: "Test moved", files: ["test/unit/old.test.ts", a!] },
  { number: 5, title: "Fixture", files: ["test/fixtures/input.json"] },
  { number: 4, title: "Lock", files: ["pnpm-lock.yaml"] },
  { number: 3, title: "CI", files: [".github/workflows/test.yml"] },
  { number: 2, title: "Runner", files: ["scripts/run-tests.sh"] },
  { number: 1, title: "Guide", files: ["docs/guide.md"] },
];

function fixture(t: TestContext): string {
  const root = mkdtempSync(join(tmpdir(), "ci-selection-"));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  for (const [file, source] of Object.entries(files)) {
    mkdirSync(dirname(join(root, file)), { recursive: true });
    writeFileSync(join(root, file), source);
  }
  writeFileSync(join(root, "prs.json"), JSON.stringify(pulls));
  writeFileSync(join(root, "times.tsv"), ["seconds\tstatus\tpath", "bad\tline", `oops\tok\t${a}`,
    ...tests.map((f, i) => `${[1, 2, 3, 4, 10][i]}\tpassed\t./${f}`)].join("\n"));
  return root;
}

function cli(root: string, ...args: string[]): string {
  return execFileSync(process.execPath, [CLI, "--root", root, "--prs-file", "prs.json", ...args],
    { encoding: "utf-8", stdio: ["ignore", "pipe", "pipe"] });
}

test("offline CLI: closures, forced runs and skipped PRs have distinct selections and denominators", (t) => {
  const root = fixture(t);
  const args = ["--tests", "test/**/*.test.ts", "--times", "times.tsv"];
  const r: ReturnType<typeof replay> = JSON.parse(cli(root, ...args, "--json"));
  assert.equal(r.testCount, 5);
  assert.deepEqual(r.alwaysRun, [d, e]);
  assert.deepEqual(r.prs.map((p) => p.selected), [tests, [b, d, e], [c, d, e], [d, e], [a, d, e], tests, tests, tests, tests, []]);
  assert.deepEqual(r.prs.map((p) => p.kind), ["core", "server", "pages", "server", "other", "other", "other", "other", "other", "docs"]);
  assert.deepEqual(r.prs.map((p) => p.reasons), [[], [], [], [], [], ["fixture or snapshot: test/fixtures/input.json"],
    ["lock file: pnpm-lock.yaml"], ["CI config: .github/workflows/test.yml"], ["test runner: scripts/run-tests.sh"], []]);
  assert.deepEqual(r.overall, { kind: "overall", prs: 10, forcedFull: 4, skippedAlready: 1,
    reasonCounts: { "fixture or snapshot": 1, "lock file": 1, "CI config": 1, "test runner": 1 },
    medianFileShare: 1, medianUnforcedFileShare: 0.6, medianTimeShare: 1 });
  assert.equal(r.prs.at(-1)!.skippedAlready, true);
  assert.equal(r.prs.at(-1)!.fileShare, null);
  assert.equal(r.kinds.find((k) => k.kind === "docs")!.medianTimeShare, null);
  assert.equal(r.kinds.find((k) => k.kind === "pages")!.medianTimeShare, 17 / 20);
  assert.deepEqual(r.warnings.map((f) => [f.file, f.count, f.share]), [
    ["src/core/hub.ts", 3, 0.6], ["src/core/indexer/index.ts", 3, 0.6],
  ]);
  assert.equal(r.topFanIn.length, 10);
  const text = cli(root, ...args);
  assert.match(text, /Report only: selection replay does not change what CI runs/);
  assert.match(text, /overall\s+10\s+4\s+1\s+100%\s+60%\s+100%/);
  assert.match(text, /^overall\s+.*fixture or snapshot 1, lock file 1, CI config 1, test runner 1$/m);
  assert.match(text, /WARNING src\/core\/hub.ts \(60%\): one change here runs most tests/);
});

test("custom kind prefixes, test regex, limit, ignored directories and incomplete timings", (t) => {
  const root = fixture(t);
  writeFileSync(join(root, "times.tsv"), `1\tpass\t${a}\n-2\tpass\t${b}\n`);
  const r: ReturnType<typeof replay> = JSON.parse(cli(root, "--tests-regex", "\\.test\\.ts$", "--prs", "3", "--json",
    "--kind", "core=src/core/,src/server/", "--kind", "pages=www/", "--times", "times.tsv"));
  assert.equal(r.testCount, 5);
  assert.deepEqual(r.prs.map((p) => p.kind), ["core", "mixed", "other"]);
  assert.equal(r.timedTests, 1);
  assert.equal(r.overall.medianTimeShare, null);
});

test("helpers, code-adjacent data and shared configuration force full, even on their own", () => {
  const graph = buildGraph(new Map(Object.entries(files)), (f) => tests.includes(f));
  const reasons = new Map([
    ["test/support/helper.ts", "test support (imported helper)"], ["test/support/setup.ts", "test support"],
    ["src/server/data/schema.sql", "non-code file under code"], ["old/__snapshots__/out.snap", "fixture or snapshot"],
    ["pkg/package.json", "package manifest"], ["pkg/tsconfig.test.json", "TypeScript config"],
    ["bun.lockb", "lock file"], ["scripts/check.cjs", "test runner"],
  ]);
  const prs = [...reasons.keys()].map((file, i) => ({ number: i + 1, title: "", files: [file] }));
  const r = replay(graph, prs, undefined, "scripts/check.cjs");
  for (const [i, [file, reason]] of [...reasons].entries()) {
    assert.deepEqual(r.prs[i]!.reasons, [`${reason}: ${file}`]);
    assert.deepEqual(r.prs[i]!.selected, tests);
  }
});

test("comments and quoted examples add no edges or reads, and only the top ten files warn", () => {
  const sources = new Map<string, string>([
    ["test/one.ts", "import 'package'; /* readFileSync(); import '../dead' */\nconst example = \"require('../dead')\";\nimport '../f0';"],
    ["test/two.ts", "const url = 'https://example.test'; const example = 'readFileSync()'; import '../f0'; // spawn()"],
    ["dead.ts", ""],
  ]);
  for (let i = 0; i < 12; i++) sources.set(`f${i}.ts`, `export * from './f${(i + 1) % 12}';`);
  const r = replay(buildGraph(sources, (f) => f.startsWith("test/")), [{ number: 1, title: "", files: ["dead.ts"] }]);
  assert.deepEqual(r.prs[0]!.selected, []);
  assert.equal(r.topFanIn.length, 10);
  assert.deepEqual(r.warnings, r.topFanIn);
  assert.equal(renderReplay(r).match(/^WARNING /gm)?.length, 10);
  assert.match(renderReplay(r), /^12 files are reached by more than 50% of tests$/m);
});

test("co-located production changes select dependants and dedicated helper changes force full", () => {
  const sources = new Map(Object.entries({
    "src/a.ts": "readFileSync('input')",
    "src/a.test.ts": "import './a'",
    "src/b.test.ts": "import './a.test'",
    "src/c.test.ts": "process.cwd()",
    "src/d.test.ts": "import '../nested/test/support/spool'",
    "src/free.test.ts": "",
    "nested/test/support/spool.ts": "readdir('.')",
  }));
  const graph = buildGraph(sources, (f) => f.endsWith(".test.ts"));
  const r = replay(graph, [
    { number: 1, title: "", files: ["src/a.ts"] },
    { number: 2, title: "", files: ["nested/test/support/spool.ts", "nested/test/removed.ts", "yarn.lock"] },
  ]);
  assert.deepEqual(r.alwaysRun, ["src/c.test.ts", "src/d.test.ts"]);
  assert.deepEqual(r.testFolders, ["nested/test"]);
  assert.equal(r.prs[0]!.forcedFull, false);
  assert.deepEqual(r.prs[0]!.selected, ["src/a.test.ts", "src/b.test.ts", ...r.alwaysRun]);
  assert.equal(r.prs[1]!.forcedFull, true);
  assert.deepEqual(r.overall.reasonCounts, { "test support": 1, "lock file": 1 });
});

test("--test-dirs replaces the defaults and accepts multiple root-relative folders", (t) => {
  const root = fixture(t);
  writeFileSync(join(root, "src/core/indexer/index.ts"), "export const location = process.cwd()");
  const args = ["--tests", "test/**/*.test.ts", "--test-dirs", "./src/core/,src/web/"];
  const r: ReturnType<typeof replay> = JSON.parse(cli(root, ...args, "--json"));
  assert.deepEqual(r.testFolders, ["src/core", "src/web"]);
  assert.deepEqual(r.alwaysRun, [a, b, c, d]);
  assert.deepEqual(r.prs.slice(0, 4).map((p) => p.forcedFull), [true, false, true, false]);
  assert.match(cli(root, ...args), /Test folders: src\/core, src\/web/);
});

test("default directory names match complete components, including helpers removed since the PR", () => {
  const graph = buildGraph(new Map([["a.test.ts", ""]]), (f) => f.endsWith(".test.ts"));
  const names = ["test", "tests", "__tests__", "spec", "e2e", "fixtures", "__fixtures__", "__snapshots__"];
  const prs = [...names, "contest", "specs", "fixtures-old"].map((name, i) =>
    ({ number: i + 1, title: "", files: [`nested/${name}/removed.ts`] }));
  const r = replay(graph, prs);
  assert.deepEqual(r.testFolders, names.map((name) => `nested/${name}`).sort());
  assert.deepEqual(r.prs.filter((pr) => pr.forcedFull).map((pr) => pr.number), names.map((_, i) => i + 1));
});

test("code-adjacent docs can skip while data and fixtures still force full", () => {
  const graph = buildGraph(new Map(Object.entries(files)), (f) => tests.includes(f));
  const paths = ["src/server/readme.md", "src/server/docs/example.json", "src/server/sample.json",
    "src/server/data.yml", "src/server/docs/fixtures/guide.md"];
  const r = replay(graph, paths.map((file, i) => ({ number: i + 1, title: "", files: [file] })));
  assert.deepEqual(r.prs.map((p) => p.skippedAlready), [true, true, false, false, false]);
});

test("newest merges can be on a later page and a rename on the last files page counts both paths", () => {
  const closed = Array.from({ length: 100 }, (_, i) => ({
    number: i + 1, title: "", merged_at: i === 0 ? "2026-01-01" : null, updated_at: "2026-03-01",
  }));
  const pulls = newestMerged(1,
    (page) => page === 1 ? closed : [{ number: 101, title: "", merged_at: "2026-02-01", updated_at: "2026-02-01" }],
    (number, page) => {
      assert.equal(number, 101);
      if (page === 1) return Array.from({ length: 100 }, (_, i) => ({ filename: `docs/${i}.md` }));
      return [{ filename: "new.ts", previous_filename: "old.ts" }];
    });
  assert.equal(pulls.length, 1);
  assert.equal(pulls[0]!.files.length, 102);
  assert.deepEqual(pulls[0]!.files.slice(-2), ["old.ts", "new.ts"]);
});

test("path reads and process calls in tests always run, while application reads do not pin their tests", () => {
  const operations = ["readFileSync", "readdirSync", "readFile('x')", "readdir('x')", "spawn", "execFile", "exec('x')",
    "fork('x')", "process.cwd()", "import.meta.url", "import.meta.dirname", "import.meta.filename", "import.meta.resolve('x')", "__dirname"];
  const files = new Map(operations.map((source, i) => [`tests/${i}.ts`, source]));
  const pinned = [...files.keys()].sort();
  files.set("src/app.ts", "readFileSync('data')");
  files.set("tests/app.ts", "import '../src/app'");
  const r = replay(buildGraph(files, (f) => f.startsWith("tests/")), [{ number: 1, title: "", files: ["other.ts"] }]);
  assert.deepEqual(r.prs[0]!.selected, pinned);
});

test("a changed program in another language runs everything: nothing shows that CI skipped it", () => {
  const graph = buildGraph(new Map(Object.entries({
    "test/build.test.ts": "import { spawnSync } from 'node:child_process'; spawnSync('python3', ['tools/build.py']);",
    "test/other.test.ts": "",
  })), (f) => f.endsWith(".test.ts"));
  const all = ["test/build.test.ts", "test/other.test.ts"];
  const one = (file: string, extra: Partial<Pull> = {}) => replay(graph, [{ number: 1, title: "", files: [file], ...extra }]).prs[0]!;
  const tool = one("tools/build.py");
  assert.deepEqual([tool.skippedAlready, tool.forcedFull, tool.selected], [false, true, all]);
  assert.deepEqual(tool.reasons, ["unsupported file: tools/build.py"]);
  assert.deepEqual([one("docs/a.md").skippedAlready, one("docs/a.md").skipEvidence], [true, "inferred"]);
  const measured = one("tools/build.py", { ciSkipped: true });
  assert.deepEqual([measured.skippedAlready, measured.skipEvidence, measured.selected], [true, "measured", []]);
  const ran = one("docs/a.md", { ciSkipped: false });
  assert.deepEqual([ran.skippedAlready, ran.skipEvidence, ran.selected], [false, null, ["test/build.test.ts"]]);
});

test("imports the graph cannot follow are listed, and real packages are not", (t) => {
  const root = fixture(t);
  writeFileSync(join(root, "package.json"), JSON.stringify({ name: "app", dependencies: { react: "1", "@scope/ui": "1", "@app/core": "workspace:*" } }));
  writeFileSync(join(root, "src/web/page.tsx"), ["react/jsx", "@scope/ui", "node:fs", "fs/promises", "@/hub", "~/hub", "#hub", "@app/core", "src/core/hub"]
    .map((name) => `import '${name}';`).join("\n"));
  const args = ["--tests", "test/**/*.test.ts"];
  const r: ReturnType<typeof replay> = JSON.parse(cli(root, ...args, "--json"));
  assert.deepEqual(r.unresolvedImports.map((m) => m.specifier).sort(), ["#hub", "@/hub", "@app/core", "src/core/hub", "~/hub"]);
  assert.match(cli(root, ...args), /5 imports were not followed.*too low[\s\S]*src\/web\/page\.tsx: #hub/);
});
