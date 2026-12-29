// Run: node --test tests/*.test.ts   (Node 22.18+; no installs)
// `pull` against a made-up GitHub: a preload replaces fetch, so nothing leaves this machine.
import { test, type TestContext } from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { type LedgerRun, parseDay } from "../scripts/ledger-lib.ts";

const LEDGER = join(dirname(fileURLToPath(import.meta.url)), "..", "scripts", "ledger.ts");
const FETCH = `
import { appendFileSync, readFileSync } from "node:fs";
globalThis.fetch = async (url) => {
  const api = JSON.parse(readFileSync(process.env.FAKE_API, "utf-8"));
  const { pathname, searchParams } = new URL(url);
  appendFileSync(process.env.FAKE_API + ".log", pathname + "\\n");
  const page = Number(searchParams.get("page") ?? 1);
  const day = searchParams.get("created");
  if (pathname === "/rate_limit") return Response.json({ resources: { core: { remaining: api.remaining ?? 5000, reset: 0 } } });
  if (day) {
    const all = api.runs.filter((r) => pathname.startsWith("/repos/" + r.repo + "/") && r.created_at.startsWith(day));
    return Response.json({ total_count: all.length, workflow_runs: all.slice(page * 100 - 100, page * 100) });
  }
  const found = api[pathname];
  if (!found) return new Response("not found", { status: 404 });
  if (!Array.isArray(found)) return Response.json(found);
  return Response.json({ total_count: found.length, jobs: found.slice(page * 100 - 100, page * 100) });
};
`;

const daysAgo = (days: number, seconds = 0): string => new Date(Math.floor(Date.now() / 1000) * 1000 - days * 86_400_000 + seconds * 1000).toISOString().replace(".000Z", "Z");
const run = (repo: string, id: number, attempt: number, created: string, started = created, conclusion = "success") => ({
  repo, id, name: "CI", path: ".github/workflows/ci.yml", run_attempt: attempt, event: "push", conclusion, head_branch: "main", head_sha: `sha${id}`,
  display_title: `Commit ${id}`, pull_requests: [], created_at: created, run_started_at: started, updated_at: started, html_url: `https://github.com/${repo}/actions/runs/${id}`,
});
const job = (name: string, at: string, seconds: number, conclusion = "success") => ({
  id: 1, name, conclusion, created_at: at, started_at: at, completed_at: new Date(Date.parse(at) + seconds * 1000).toISOString(), labels: ["ubuntu-latest"], steps: [],
});

function setup(t: TestContext) {
  const root = mkdtempSync(join(tmpdir(), "ci-coverage-"));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  writeFileSync(join(root, "fetch.mjs"), FETCH);
  const api = join(root, "api.json");
  const ledger = (...args: string[]) => spawnSync(process.execPath, ["--disable-warning=ExperimentalWarning", "--import", join(root, "fetch.mjs"), LEDGER, ...args, "--root", root],
    { encoding: "utf-8", env: { ...process.env, GITHUB_TOKEN: "made-up", GITHUB_REPOSITORY: "", FAKE_API: api } });
  return {
    root, ledger,
    serve: (body: Record<string, unknown>) => writeFileSync(api, JSON.stringify(body)),
    asked: () => { const log = api + ".log"; const text = existsSync(log) ? readFileSync(log, "utf-8") : ""; writeFileSync(log, ""); return text; },
    lines: (): LedgerRun[] => {
      const dir = join(root, "docs/ledger/ci");
      return readdirSync(dir).sort().flatMap((f) => parseDay(readFileSync(join(dir, f), "utf-8"), f));
    },
  };
}

test("pull keeps every attempt, and an attempt holds only the jobs that ran in it", (t) => {
  const { serve, ledger, lines, asked } = setup(t);
  const [first, second, third] = [daysAgo(1), daysAgo(1, 1000), daysAgo(1, 2000)];
  const jobs = "/repos/o/a/actions/runs/7/attempts";
  serve({
    runs: [run("o/a", 7, 3, first, third)],
    // GitHub gives a later attempt its own created_at here, but the list keeps the first one.
    [`${jobs}/1`]: run("o/a", 7, 1, first, first, "failure"),
    [`${jobs}/2`]: run("o/a", 7, 2, second, second, "failure"),
    [`${jobs}/1/jobs`]: [job("build", first, 300), job("test", first, 60, "failure")],
    [`${jobs}/2/jobs`]: [job("build", first, 300), job("test", second, 60, "failure")],
    [`${jobs}/3/jobs`]: [job("build", first, 300), job("test", third, 60)],
  });
  const pulled = ledger("pull", "--repo", "o/a");
  assert.equal(pulled.status, 0, pulled.stderr);
  assert.deepEqual(lines().map((r) => [r.key, r.conclusion, r.createdAt, r.startedAt, r.jobSeconds, r.queueSeconds]), [
    ["7:1", "failure", first, first, 360, 0], ["7:2", "failure", first, second, 60, 0], ["7:3", "success", first, third, 60, 0],
  ]);
  asked();
  assert.match(ledger("pull", "--repo", "o/a").stdout, /0 new; 0 lines added/);
  assert.doesNotMatch(asked(), /attempts/, "an unchanged attempt is not read again");
  const report = ledger("report", "--days", "7").stdout;
  assert.match(report, /\| CI \| 3 \| 8\.0 \|/);
  assert.doesNotMatch(report, /lower bound|counted twice/);
});

test("a rerun inside the window counts, even when its run was created before --since", (t) => {
  const { serve, ledger, lines } = setup(t);
  const [created, rerun] = [daysAgo(20), daysAgo(1)];
  const jobs = "/repos/o/a/actions/runs/8/attempts";
  serve({
    runs: [run("o/a", 8, 2, created, rerun), run("o/a", 9, 1, created), run("o/a", 10, 2, created, daysAgo(19))],
    [`${jobs}/1`]: run("o/a", 8, 1, created, created, "failure"),
    [`${jobs}/1/jobs`]: [job("test", created, 60, "failure")],
    [`${jobs}/2/jobs`]: [job("test", rerun, 600)],
  });
  const pulled = ledger("pull", "--repo", "o/a");
  assert.equal(pulled.status, 0, pulled.stderr);
  assert.deepEqual(lines().map((r) => r.key), ["8:1", "8:2"]);
  assert.match(ledger("report", "--days", "3").stdout, /\| CI \| 1 \| 10\.0 \|/, "the rerun belongs to the day it ran");
});

test("lines from before attempts were split are read again, and until then the report says so", (t) => {
  const { root, serve, ledger, lines } = setup(t);
  const [first, second] = [daysAgo(1), daysAgo(1, 1000)];
  const jobs = "/repos/o/a/actions/runs/7/attempts";
  mkdirSync(join(root, "docs/ledger/ci"), { recursive: true });
  const old = { v: 1, key: "7:2", runId: 7, attempt: 2, workflow: "CI", path: null, event: "push", branch: "main", sha: "s", prs: [], title: "", conclusion: "success",
    createdAt: first, startedAt: second, completedAt: second, wallSeconds: 60, queueSeconds: 0, jobSeconds: 360, jobs: [], url: "https://github.com/o/a/actions/runs/7" };
  writeFileSync(join(root, `docs/ledger/ci/${first.slice(0, 10)}.jsonl`), JSON.stringify(old) + "\n");
  assert.match(ledger("report").stdout, /1 earlier attempt.*lower bound[\s\S]*1 rerun.*counted twice/);
  serve({
    runs: [run("o/a", 7, 2, first, second)],
    [`${jobs}/1`]: run("o/a", 7, 1, first, first, "failure"),
    [`${jobs}/1/jobs`]: [job("build", first, 300), job("test", first, 60, "failure")],
    [`${jobs}/2/jobs`]: [job("build", first, 300), job("test", second, 60)],
  });
  assert.equal(ledger("pull", "--repo", "o/a").status, 0);
  assert.deepEqual(lines().map((r) => [r.key, r.jobSeconds]), [["7:1", 360], ["7:2", 60]]);
});

const around = (from: number, middle: number, to: number) => ["--event", "push", "--before", `${daysAgo(from)}..${daysAgo(middle)}`, "--after", `${daysAgo(middle)}..${daysAgo(to)}`];

test("an attempt that GitHub does not return stays a gap until it can be read", (t) => {
  const { serve, ledger, lines } = setup(t);
  const runs = [run("o/a", 7, 1, daysAgo(2)), run("o/a", 8, 1, daysAgo(12)), { ...run("o/a", 9, 1, daysAgo(2)), name: "Docs", path: ".github/workflows/docs.yml" }];
  const api = {
    runs,
    "/repos/o/a/actions/runs/8/attempts/1/jobs": [job("test", runs[1]!.created_at, 60)],
    "/repos/o/a/actions/runs/9/attempts/1/jobs": [job("links", runs[2]!.created_at, 60)],
  };
  serve(api);
  for (let i = 0; i < 2; i++) {
    const pulled = ledger("pull", "--since", "20d", "--repo", "o/a");
    assert.equal(pulled.status, 3, "a second pull is not complete either");
    assert.match(pulled.stderr, /INCOMPLETE.*7:1/);
  }
  assert.match(ledger("report", "--days", "5").stdout, /1 attempt.*could not be read.*lower bound/);
  for (const job of ["test", "gone"]) {
    const blocked = ledger("compare", "--job", job, ...around(6, 4, 1));
    assert.equal(blocked.status, 2, blocked.stdout);
    assert.match(blocked.stderr, /7:1/);
  }
  assert.equal(ledger("compare", "--job", "test", ...around(15, 11, 6)).status, 3, "a window without the gap is only short of runs");
  assert.equal(ledger("compare", "--job", "links", ...around(6, 4, 1)).status, 3, "a gap in one workflow does not block another");
  serve({ ...api, "/repos/o/a/actions/runs/7/attempts/1/jobs": [job("test", runs[0]!.created_at, 120)] });
  assert.equal(ledger("pull", "--since", "20d", "--repo", "o/a").status, 0);
  assert.deepEqual(lines().filter((r) => r.runId === 7).map((r) => [r.key, r.jobSeconds, r.unread]), [["7:1", 120, undefined]]);
  assert.doesNotMatch(ledger("report", "--days", "5").stdout, /lower bound/);
  assert.equal(ledger("compare", "--job", "test", ...around(6, 4, 1)).status, 3);
});

test("a lost middle attempt blocks each window that it can have run in, and an old line is kept", (t) => {
  const { serve, ledger, lines } = setup(t);
  const [created, last] = [daysAgo(10), daysAgo(2)];
  const at = "/repos/o/a/actions/runs/7/attempts";
  serve({
    runs: [run("o/a", 7, 3, created, last)],
    [`${at}/1`]: run("o/a", 7, 1, created), [`${at}/1/jobs`]: [job("test", created, 60)], [`${at}/3/jobs`]: [job("test", last, 60)],
  });
  assert.equal(ledger("pull", "--since", "20d", "--repo", "o/a").status, 3);
  assert.deepEqual(lines().map((r) => [r.key, r.unread ?? false]), [["7:1", false], ["7:2", true], ["7:3", false]]);
  assert.match(ledger("compare", "--job", "test", ...around(7, 5, 3)).stderr, /7:2/);
  assert.match(ledger("report", "--days", "4").stdout, /1 attempt.*could not be read/);
  assert.equal(ledger("compare", "--job", "test", ...around(20, 15, 11)).stderr.includes("7:2"), false);
});

test("a run with more jobs than the pull reads is marked, and compare refuses it", (t) => {
  const { serve, ledger, lines } = setup(t);
  const runs = [4, 5].map((d, i) => run("o/a", 20 + i, 1, daysAgo(d)));
  serve({
    runs,
    "/repos/o/a/actions/runs/20/attempts/1/jobs": Array.from({ length: 1001 }, (_, i) => job(`test ${i}`, runs[0]!.created_at, 60)),
    "/repos/o/a/actions/runs/21/attempts/1/jobs": [job("test 0", runs[1]!.created_at, 60)],
  });
  const pulled = ledger("pull", "--since", "8d", "--repo", "o/a");
  assert.equal(pulled.status, 3);
  assert.match(pulled.stderr, /INCOMPLETE.*20:1/);
  const again = ledger("pull", "--since", "8d", "--repo", "o/a");
  assert.equal(again.status, 3, "a second pull is not complete either");
  assert.match(again.stderr, /INCOMPLETE.*20:1/);
  assert.deepEqual(lines().map((r) => [r.key, r.jobs.length, r.jobsTotal]), [["21:1", 1, undefined], ["20:1", 1000, 1001]]);
  assert.match(ledger("report", "--days", "8").stdout, /1 run.*part of their jobs.*lower bound/);
  const compared = ledger("compare", "--job", "test 0", "--event", "push", "--before", `${daysAgo(7)}..${daysAgo(4.5)}`, "--after", `${daysAgo(4.5)}..${daysAgo(3)}`);
  assert.equal(compared.status, 2, compared.stdout + compared.stderr);
  assert.match(compared.stderr, /only part of the jobs.*20:1/);
});

test("two repositories in one ledger are never added together", (t) => {
  const { serve, ledger } = setup(t);
  const at = daysAgo(3);
  serve({
    runs: [run("o/a", 30, 1, at), run("o/b", 31, 1, at)],
    "/repos/o/a/actions/runs/30/attempts/1/jobs": [job("test", at, 60)],
    "/repos/o/b/actions/runs/31/attempts/1/jobs": [job("test", at, 6000)],
  });
  assert.equal(ledger("pull", "--since", "9d", "--repo", "o/a").status, 0);
  assert.match(ledger("report").stdout, /`o\/a`/, "one repository needs no flag");
  assert.equal(ledger("pull", "--since", "9d", "--repo", "o/b").status, 0);
  const windows = ["--job", "test", "--event", "push", "--before", `${daysAgo(8)}..${daysAgo(5)}`, "--after", `${daysAgo(5)}..${daysAgo(2)}`];
  for (const command of [["report"], ["compare", ...windows]]) {
    const mixed = ledger(...command);
    assert.notEqual(mixed.status, 0);
    assert.match(mixed.stderr, /2 repositories \(o\/a, o\/b\).*--repo/);
  }
  assert.match(ledger("report", "--repo", "O/A").stdout, /\| CI \| 1 \| 1\.0 \|/);
  const stale = ledger("compare", ...windows, "--repo", "o/a");
  assert.equal(stale.status, 2);
  assert.match(stale.stderr, /last pull was for o\/b/);
  assert.equal(ledger("compare", ...windows, "--repo", "o/b").status, 3, "too few runs, but the right pull");
});

test("a pull of one workflow does not settle another", (t) => {
  const { serve, ledger } = setup(t);
  const at = daysAgo(3);
  serve({ runs: [run("o/a", 30, 1, at)], "/repos/o/a/actions/runs/30/attempts/1/jobs": [job("test", at, 60)] });
  const windows = ["--job", "test", "--event", "push", "--before", `${daysAgo(8)}..${daysAgo(5)}`, "--after", `${daysAgo(5)}..${daysAgo(2)}`];
  assert.equal(ledger("pull", "--since", "9d", "--repo", "o/a").status, 0);
  assert.equal(ledger("pull", "--since", "9d", "--repo", "o/a", "--workflow", "docs.yml").status, 0);
  const other = ledger("compare", ...windows);
  assert.equal(other.status, 2);
  assert.match(other.stderr, /last pull was for the workflow docs\.yml/);
  assert.equal(ledger("pull", "--since", "9d", "--repo", "o/a", "--workflow", "ci.yml").status, 0);
  assert.equal(ledger("compare", ...windows).status, 3);
});

test("the request check counts both requests an earlier attempt needs", (t) => {
  const { serve, ledger } = setup(t);
  const at = daysAgo(1);
  serve({ runs: [run("o/a", 7, 6, at)], remaining: 60 });
  const pulled = ledger("pull", "--repo", "o/a");
  assert.equal(pulled.status, 1);
  assert.match(pulled.stderr, /at least 11 GitHub API requests/);
});

/** Six slow runs 14 to 9 days ago and six fast ones 7 to 2 days ago, as `import` reads them. */
function saved(root: string) {
  const dir = join(root, "saved");
  mkdirSync(dir);
  const runs = Array.from({ length: 12 }, (_, i) => run("o/a", 100 + i, 1, daysAgo(i < 6 ? 14 - i : 13 - i)));
  const save = (name: string, body: unknown) => writeFileSync(join(dir, name), JSON.stringify(body));
  const list = (workflow_runs: unknown[]) => save("runs.json", { workflow_runs });
  list(runs);
  runs.forEach((r, i) => save(`jobs-${r.id}.json`, { jobs: [job("test", r.created_at, (i < 6 ? 600 : 300) + i)] }));
  return { dir, runs, save, list };
}
const SAVED_WINDOWS = ["compare", "--job", "test", ...around(16, 8, 1), "--assume-settled"];

test("import: a run with no jobs file stays a gap until its file is there", (t) => {
  const { root, ledger, lines } = setup(t);
  const { dir, runs, save } = saved(root);
  rmSync(join(dir, "jobs-111.json"));
  for (let i = 0; i < 2; i++) {
    const imported = ledger("import", "saved");
    assert.equal(imported.status, 3, imported.stdout + imported.stderr);
    assert.match(imported.stderr, /INCOMPLETE.*111:1/);
  }
  assert.deepEqual(lines().filter((r) => r.unread).map((r) => r.key), ["111:1"]);
  assert.match(ledger("report", "--days", "8").stdout, /1 attempt.*could not be read.*lower bound/);
  const blocked = ledger(...SAVED_WINDOWS);
  assert.equal(blocked.status, 2, blocked.stdout);
  assert.match(blocked.stderr, /111:1/);
  save("jobs-111.json", { jobs: [job("test", runs[11]!.created_at, 311)] });
  const repaired = ledger("import", "saved");
  assert.equal(repaired.status, 0, repaired.stderr);
  assert.equal(lines().length, 12);
  assert.doesNotMatch(ledger("report", "--days", "8").stdout, /lower bound/);
  const compared = ledger(...SAVED_WINDOWS);
  assert.equal(compared.status, 0, compared.stderr);
  assert.match(compared.stdout, /verdict: median faster \(6 before, 6 after\)/);
});

test("import: an attempt that the list has two times, on different days, counts once", (t) => {
  const { root, ledger, lines } = setup(t);
  const { save, list } = saved(root);
  const [first, second] = [daysAgo(9), daysAgo(1.5)];
  save("jobs-7-1.json", { jobs: [job("test", first, 600)] });
  save("jobs-7-2.json", { jobs: [job("test", second, 300)] });
  // One copy is from the runs list, the other is the attempt read by itself.
  list([run("o/a", 7, 1, first), run("o/a", 7, 2, first, second), run("o/a", 7, 2, second)]);
  assert.equal(ledger("import", "saved").status, 0);
  assert.deepEqual(lines().map((r) => r.key).sort(), ["7:1", "7:2"]);
});

test("import: an earlier attempt that is not in the list is a gap in each window it can have run in", (t) => {
  const { root, ledger, lines } = setup(t);
  const { runs, save, list } = saved(root);
  // Created 14 days ago, ran a third time 2 days ago. Attempt 2 ran some time between.
  const [created, second, last] = [daysAgo(14), daysAgo(10), daysAgo(2)];
  const [first, third] = [run("o/a", 7, 1, created), run("o/a", 7, 3, created, last)];
  save("jobs-7-1.json", { jobs: [job("test", created, 600)] });
  save("jobs-7-3.json", { jobs: [job("test", last, 300)] });
  list([...runs, first, third]);
  const imported = ledger("import", "saved");
  assert.equal(imported.status, 3, imported.stdout + imported.stderr);
  assert.match(imported.stderr, /INCOMPLETE.*7:2/);
  assert.equal(lines().some((r) => r.key === "7:2"), false, "its time is not known, so no line can hold it");
  assert.match(ledger("report", "--days", "8").stdout, /1 earlier attempt.*not in the ledger.*lower bound/);
  assert.match(ledger("compare", "--job", "test", ...around(8, 5, 3), "--assume-settled").stderr, /7:2/);
  assert.doesNotMatch(ledger("compare", "--job", "test", ...around(20, 18, 15), "--assume-settled").stderr, /7:2/);
  // GitHub gives an attempt read by itself its own created_at. The line must still fill the gap.
  save("jobs-7-2.json", { jobs: [job("test", second, 600)] });
  list([...runs, first, run("o/a", 7, 2, second), third]);
  assert.equal(ledger("import", "saved").status, 0);
  assert.equal(lines().filter((r) => r.runId === 7).length, 3);
  assert.match(ledger(...SAVED_WINDOWS).stdout, /\(8 before, 7 after\)/);
});

test("import: a missing first attempt can have run at any earlier time, until a pull reads it", (t) => {
  const { root, ledger, lines, serve } = setup(t);
  const { runs, save, list } = saved(root);
  // Saved by itself, attempt 2 says that it was created when it started.
  const [first, second] = [daysAgo(9), daysAgo(1.5)];
  save("jobs-7-2.json", { jobs: [job("test", second, 300)] });
  list([...runs, run("o/a", 7, 2, second)]);
  const imported = ledger("import", "saved");
  assert.equal(imported.status, 3);
  assert.match(imported.stderr, /INCOMPLETE.*7:1/);
  assert.equal(lines().length, 13, "no line for attempt 1");
  const older = ["compare", "--job", "test", ...around(16, 8, 1.7), "--assume-settled"];
  const blocked = ledger(...older);
  assert.equal(blocked.status, 2, blocked.stdout);
  assert.match(blocked.stderr, /7:1/);
  assert.doesNotMatch(ledger("compare", "--job", "test", ...around(1.4, 1, 0.5), "--assume-settled").stderr, /7:1/);
  const at = "/repos/o/a/actions/runs/7/attempts";
  serve({ runs: [run("o/a", 7, 2, first, second)], [`${at}/1`]: run("o/a", 7, 1, first), [`${at}/1/jobs`]: [job("test", first, 600)] });
  const pulled = ledger("pull", "--since", "3d", "--repo", "o/a");
  assert.equal(pulled.status, 0, pulled.stderr);
  const compared = ledger(...older);
  assert.equal(compared.status, 0, compared.stderr);
  assert.match(compared.stdout, /verdict: median faster \(7 before, 6 after\)/);
});

for (const how of ["pull", "import"]) {
  test(`a gap that ${how} fills under another day is replaced, not kept beside the attempt`, (t) => {
    const { root, ledger, lines, serve } = setup(t);
    const { save, list } = saved(root);
    const [first, second] = [daysAgo(9), daysAgo(1.5)];
    list([run("o/a", 7, 2, second)]);
    assert.equal(ledger("import", "saved").status, 3);
    const filed = lines().find((r) => r.key === "7:2");
    assert.deepEqual([filed?.createdAt, filed?.unread], [second, true]);
    const [before, after] = [[job("test", first, 600)], [job("test", second, 300)]];
    save("jobs-7-1.json", { jobs: before });
    save("jobs-7-2.json", { jobs: after });
    const both = [run("o/a", 7, 1, first), run("o/a", 7, 2, first, second)];
    list(both);
    const at = "/repos/o/a/actions/runs/7/attempts";
    serve({ runs: [both[1]], [`${at}/1`]: both[0], [`${at}/1/jobs`]: before, [`${at}/2/jobs`]: after });
    const filled = how === "pull" ? ledger("pull", "--since", "3d", "--repo", "o/a") : ledger("import", "saved");
    assert.equal(filled.status, 0, filled.stderr);
    assert.deepEqual(lines().map((r) => [r.key, r.createdAt, r.unread]), [["7:1", first, undefined], ["7:2", first, undefined]]);
  });
}

test("import: a jobs file of an earlier attempt does not fill a later one", (t) => {
  const { root, ledger, lines } = setup(t);
  const { save, list } = saved(root);
  const [first, second] = [daysAgo(9), daysAgo(3)];
  save("jobs-7.json", { jobs: [job("test", first, 600)] });
  list([run("o/a", 7, 1, first), run("o/a", 7, 2, first, second)]);
  const imported = ledger("import", "saved");
  assert.equal(imported.status, 3, imported.stdout);
  assert.match(imported.stderr, /INCOMPLETE.*7:2/);
  assert.equal(lines().find((r) => r.key === "7:2")?.unread, true);
});

test("import: a rerun takes jobs-<id>.json only when every job in it names that attempt", (t) => {
  const { root, ledger, lines } = setup(t);
  const { runs, save, list } = saved(root);
  const [first, second] = [daysAgo(12), daysAgo(3)];
  const skipped = { ...job("deploy", first, 0, "skipped"), started_at: null, completed_at: null };
  const stale = [job("test", first, 600), skipped];
  save("jobs-7-1.json", { jobs: stale });
  list([...runs, run("o/a", 7, 1, first), run("o/a", 7, 2, first, second)]);
  const says = (attempt: number, jobs: object[]) => jobs.map((j) => ({ ...j, run_attempt: attempt }));
  const rerun = [job("test", first, 600), job("deploy", second, 60)];
  const refused = { "no attempt number": stale, "attempt 1": says(1, stale), "one job of attempt 1": [...says(2, rerun), ...says(1, [skipped])], "no jobs": [] };
  for (const [what, jobs] of Object.entries(refused)) {
    save("jobs-7.json", { jobs });
    const imported = ledger("import", "saved");
    assert.equal(imported.status, 3, what);
    assert.match(imported.stderr, /INCOMPLETE.*7:2.*jobs-<runId>-<attempt>\.json/, what);
    assert.equal(lines().find((r) => r.key === "7:2")?.unread, true, what);
    assert.equal(ledger(...SAVED_WINDOWS).status, 2, what);
  }
  const own = (key: string) => lines().filter((r) => r.key === key).map((r) => [r.jobSeconds, r.jobs.length, r.carriedJobs, r.unread]);
  save("jobs-7.json", { jobs: says(2, rerun) });
  assert.equal(ledger("import", "saved").status, 0, "each job names attempt 2");
  assert.deepEqual(own("7:2"), [[60, 1, 1, undefined]]);
  rmSync(join(root, "docs"), { recursive: true });
  save("jobs-7.json", { jobs: stale });
  assert.equal(ledger("import", "saved").status, 3);
  save("jobs-7-2.json", { jobs: rerun });
  assert.equal(ledger("import", "saved").status, 0, "the file of attempt 2 fills the gap");
  assert.deepEqual([own("7:1"), own("7:2"), lines().length], [[[600, 2, undefined, undefined]], [[60, 1, 1, undefined]], 14]);
});

test("import: a file whose jobs name another attempt is refused, also under the name of this one", (t) => {
  const { root, ledger, lines } = setup(t);
  const { runs, save } = saved(root);
  save("jobs-111.json", { jobs: [{ ...job("test", runs[11]!.created_at, 311), run_attempt: 2 }] });
  save("jobs-110-1.json", { jobs: [{ ...job("test", runs[10]!.created_at, 310), run_attempt: 2 }] });
  assert.equal(ledger("import", "saved").status, 3);
  assert.deepEqual(lines().filter((r) => r.unread).map((r) => r.key), ["110:1", "111:1"]);
});

const trend = (report: string) => /^\| CI \| test \|(?: [^|]* \|){4} ([^|]*) \|/m.exec(report.split("## Jobs by total")[1]!)?.[1];
const shifts = (report: string) => report.split("## Where a job changed speed")[1]!;

test("report gives no trend and no change of speed across a gap in the earlier window", (t) => {
  const { root, ledger } = setup(t);
  const { dir, runs, save, list } = saved(root);
  const report = () => ledger("report", "--days", "8").stdout;
  const fresh = () => { rmSync(join(root, "docs"), { recursive: true, force: true }); return ledger("import", "saved").status; };
  assert.equal(fresh(), 0);
  assert.equal(trend(report()), "-49%");
  assert.match(shifts(report()), /\| CI \| test \|.*-49% \|/);
  assert.doesNotMatch(report(), /\bgap\b/);

  rmSync(join(dir, "jobs-105.json")); // the last slow run, 9 days ago
  assert.equal(fresh(), 3);
  assert.doesNotMatch(report(), /lower bound/, "the current window is complete");
  assert.equal(trend(report()), "gap");
  assert.match(report(), /trend says "gap" for `CI`/);
  assert.doesNotMatch(shifts(report()), /\| CI \|/);
  assert.match(shifts(report()), /`CI`.*gap/);
  assert.doesNotMatch(shifts(report()), /No job moved by 25% and 60 s between two five-run windows\./);

  save("jobs-105.json", { jobs: [job("test", runs[5]!.created_at, 605)] });
  rmSync(join(dir, "jobs-100.json")); // the oldest run: the five runs on each side of the shift are complete
  assert.equal(fresh(), 3);
  assert.equal(trend(report()), "gap");
  assert.match(shifts(report()), /\| CI \| test \|.*-49% \|/);
  assert.match(shifts(report()), /`CI`.*gap/, "a larger shift can be hidden near the gap");

  save("jobs-100.json", { jobs: [job("test", runs[0]!.created_at, 600)] });
  save("jobs-7-2.json", { jobs: [job("test", daysAgo(10), 600)] });
  list([...runs, run("o/a", 7, 2, daysAgo(12), daysAgo(10))]);
  assert.equal(fresh(), 3, "attempt 1 of run 7 has no line");
  assert.equal(trend(report()), "gap");
  assert.doesNotMatch(shifts(report()), /\| CI \|/);

  list([...runs, { ...run("o/a", 8, 1, daysAgo(9)), name: "Docs" }]);
  assert.equal(fresh(), 3);
  assert.equal(trend(report()), "-49%", "a gap in another workflow does not matter");
  assert.match(shifts(report()), /\| CI \| test \|.*-49% \|/);
});

test("import: an incomplete import never replaces a complete line", (t) => {
  const { root, ledger, lines } = setup(t);
  const { dir, runs, save, list } = saved(root);
  const [first, second] = [daysAgo(12), daysAgo(3)];
  save("jobs-7-1.json", { jobs: [job("test", first, 600)] });
  save("jobs-7-2.json", { jobs: [job("test", second, 300)] });
  list([...runs, run("o/a", 7, 1, first), run("o/a", 7, 2, first, second)]);
  assert.equal(ledger("import", "saved").status, 0);
  const complete = lines();
  rmSync(join(dir, "jobs-111.json"));
  save("jobs-110.json", { total_count: 2, jobs: [job("lint", runs[10]!.created_at, 5)] });
  const imported = ledger("import", "saved");
  assert.equal(imported.status, 3, "the saved files are still not complete");
  assert.match(imported.stderr, /INCOMPLETE.*110:1/);
  assert.match(imported.stderr, /INCOMPLETE.*111:1/);
  assert.deepEqual(lines(), complete);
  assert.equal(ledger(...SAVED_WINDOWS).status, 0);
  list([run("o/a", 7, 2, first, second)]);
  assert.equal(ledger("import", "saved").status, 0, "the ledger already holds attempt 1");
  assert.deepEqual(lines(), complete);
});

for (const [side, when] of [["before", 10], ["after", 3]] as const) {
  test(`compare refuses a rerun in the ${side} window whose jobs may be counted twice, until it is read again`, (t) => {
    const { root, ledger } = setup(t);
    const { runs, save, list } = saved(root);
    const [first, second] = [daysAgo(12), daysAgo(when)];
    // Only "lint" ran again. An older version kept "test" in the rerun too, with its first time.
    save("jobs-7-1.json", { jobs: [job("test", first, 600), job("lint", first, 60, "failure")] });
    save("jobs-7-2.json", { jobs: [job("test", first, 600), job("lint", second, 60)] });
    list([...runs, run("o/a", 7, 1, first), run("o/a", 7, 2, first, second)]);
    assert.equal(ledger("import", "saved").status, 0);
    const file = join(root, `docs/ledger/ci/${first.slice(0, 10)}.jsonl`);
    const old = (change: object) => writeFileSync(file, parseDay(readFileSync(file, "utf-8"), "day").map((r) => {
      if (r.key !== "7:2") return JSON.stringify(r);
      const { carriedJobs: _, ...rest } = r;
      return JSON.stringify({ ...rest, jobs: [...r.jobs.filter((j) => j.name === "lint"), { ...r.jobs[0], name: "test", seconds: 600 }], ...change });
    }).join("\n") + "\n");

    old({});
    assert.equal(trend(ledger("report", "--days", "8").stdout), "gap");
    for (const ask of [SAVED_WINDOWS, ["compare", "--metric", "wall", "--workflow", "CI", ...SAVED_WINDOWS.slice(3)]]) {
      const blocked = ledger(...ask);
      assert.equal(blocked.status, 2, blocked.stdout);
      assert.match(blocked.stderr, /7:2.*counted twice.*Pull again, or import/);
    }
    old({ workflow: "Docs" });
    assert.equal(ledger(...SAVED_WINDOWS.slice(0, 3), "--workflow", "CI", ...SAVED_WINDOWS.slice(3)).status, 0, "another workflow does not matter");

    assert.equal(ledger("import", "saved").status, 0);
    const compared = ledger(...SAVED_WINDOWS);
    assert.equal(compared.status, 0, compared.stderr);
    assert.match(compared.stdout, /verdict: median faster \(7 before, 6 after\)/);
  });
}

test("compare refuses an attempt that an older ledger leaves out with no line", (t) => {
  const { root, ledger, lines } = setup(t);
  const { runs, save, list } = saved(root);
  const [first, second] = [daysAgo(12), daysAgo(3)];
  save("jobs-7-1.json", { jobs: [job("test", first, 600)] });
  save("jobs-7-2.json", { jobs: [job("test", second, 300)] });
  list([...runs, run("o/a", 7, 1, first), run("o/a", 7, 2, first, second)]);
  assert.equal(ledger("import", "saved").status, 0);
  const file = join(root, `docs/ledger/ci/${first.slice(0, 10)}.jsonl`);
  writeFileSync(file, readFileSync(file, "utf-8").split("\n").filter((l) => !l.includes('"7:1"')).join("\n"));
  assert.equal(lines().some((r) => r.key === "7:1"), false);
  const blocked = ledger(...SAVED_WINDOWS);
  assert.equal(blocked.status, 2, blocked.stdout);
  assert.match(blocked.stderr, /7:1/);
});
