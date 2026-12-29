// Run: node --test tests/*.test.ts   (Node 22.18+; no installs)
import { test } from "node:test";
import assert from "node:assert/strict";

import { scanWorkflow } from "../scripts/workflow-scan.ts";

const codes = (file: string, text: string): string[] => scanWorkflow(file, text).map((h) => h.code).sort();

const job = (extra = ""): string => `jobs:
  a:
    timeout-minutes: 5
    steps:
      - run: echo ok
${extra}`;

test("double-trigger: push with no branch filter plus pull_request", () => {
  assert.deepEqual(codes("a.yml", `on: [push, pull_request]\nconcurrency:\n  group: x\n${job()}`), ["double-trigger"]);
  assert.deepEqual(codes("a.yml", `on:\n  push:\n  pull_request:\nconcurrency:\n  group: x\n${job()}`), ["double-trigger"]);
  assert.deepEqual(codes("a.yml", `on:\n  - push\n  - pull_request\nconcurrency:\n  group: x\n${job()}`), ["double-trigger"]);
});

test("double-trigger stays quiet when push is filtered or there is no pull_request", () => {
  const branches = `on:\n  push:\n    branches: [main]\n  pull_request:\nconcurrency:\n  group: x\n${job()}`;
  assert.deepEqual(codes("a.yml", branches), []);
  const tags = `on:\n  push:\n    tags: ["v*"]\n  pull_request:\nconcurrency:\n  group: x\n${job()}`;
  assert.deepEqual(codes("a.yml", tags), []);
  assert.deepEqual(codes("a.yml", `on: push\n${job()}`), []);
  assert.deepEqual(codes("a.yml", `on:\n  pull_request:\nconcurrency:\n  group: x\n${job()}`), []);
});

test("masked-failure, serial-matrix and fixed-sleep", () => {
  const wf = `on: push
jobs:
  a:
    timeout-minutes: 5
    continue-on-error: true
    strategy:
      max-parallel: 1
      matrix:
        n: [1, 2]
    steps:
      - run: docker compose up -d && sleep 30
`;
  assert.deepEqual(codes("a.yml", wf), ["fixed-sleep", "masked-failure", "serial-matrix"]);
  const expr = `on: push\njobs:\n  a:\n    timeout-minutes: 5\n    continue-on-error: \${{ matrix.experimental }}\n    steps:\n      - run: echo sleeper\n`;
  assert.deepEqual(codes("a.yml", expr), [], "an expression is not a literal true, and a word is not a sleep");
});

test("unstable-cache-key needs a commit or run id and no restore-keys", () => {
  const bad = `on: push\njobs:\n  a:\n    timeout-minutes: 5\n    steps:\n      - uses: actions/cache@v4\n        with:\n          path: ~/.npm\n          key: npm-\${{ github.sha }}\n`;
  assert.deepEqual(codes("a.yml", bad), ["unstable-cache-key"]);
  const withFallback = bad + "          restore-keys: npm-\n";
  assert.deepEqual(codes("a.yml", withFallback), []);
  const stable = bad.replace("github.sha", "hashFiles('package-lock.json')");
  assert.deepEqual(codes("a.yml", stable), []);
});

test("edited-trigger: the edited type under pull_request only", () => {
  const wf = (on: string): string => `on:\n${on}concurrency:\n  group: x\n${job()}`;
  assert.deepEqual(codes("a.yml", wf("  pull_request:\n    types: [opened, synchronize, edited]\n")), ["edited-trigger"]);
  assert.deepEqual(codes("a.yml", wf("  pull_request:\n    types:\n      - opened\n      - edited\n")), ["edited-trigger"]);
  assert.deepEqual(codes("a.yml", wf("  pull_request:\n    types: [opened, synchronize]\n  issues:\n    types: [edited]\n")), []);
});

test("edited-trigger: quoted keys, flow maps and indentless lists", () => {
  const wf = (on: string): string => `${on}\nconcurrency:\n  group: x\n${job()}`;
  for (const on of [
    "on:\n  'pull_request':\n    \"types\": ['opened', 'edited'] # comment",
    "\"on\":\n  \"pull_request\": {types: [\"edited\"]}",
    "on: {pull_request: {types: [opened, edited]}, issues: {types: [opened]}}",
    "'on': {\"issues\": {types: [opened]}, 'pull_request': {'types': ['edited']}} # comment",
    "on:\n  pull_request:\n    types:\n    - opened\n    - edited # comment",
  ]) assert.deepEqual(codes("a.yml", wf(on)), ["edited-trigger"], on);
  for (const on of [
    "on: {pull_request: {types: [opened]}, issues: {types: [edited]}}",
    "on:\n  'pull_request': {types: [opened]}\n  'issues': {types: [edited]}",
    "on: {pull_request_target: {types: [edited]}, pull_request: {types: [opened]}}",
    "on:\n  pull_request:\n    branches: [edited]\n    types: [opened] # edited",
    "on:\n  issues:\n    types: [edited]",
    "on:\n  pull_request:\n    types: [opened, not_edited]",
    "on: {pull_request: {branches: ['types: [edited], comment # inside'], types: [opened]}}",
  ]) assert.deepEqual(codes("a.yml", wf(on)), [], on);
});

test("long-serial-job: only actual background or parallel steps suppress the hint", () => {
  const wf = (extra = ""): string => `on: push\njobs:\n  a:\n    timeout-minutes: 5\n    steps:\n${"      - run: echo ok\n".repeat(10)}${extra}`;
  assert.deepEqual(codes("a.yml", wf()), ["long-serial-job"]);
  assert.deepEqual(codes("a.yml", wf("        background: false\n")), ["long-serial-job"]);
  assert.deepEqual(codes("a.yml", wf("      - background: false # no concurrency\n        run: echo done\n")), ["long-serial-job"]);
  assert.deepEqual(codes("a.yml", wf("      - uses: example/tool@v1\n        with:\n          background: true\n")), ["long-serial-job"]);
  assert.deepEqual(codes("a.yml", wf("      - run: |\n          background: true\n          parallel:\n")), ["long-serial-job"]);
  assert.deepEqual(codes("a.yml", wf("        background: true # actual background step\n")), []);
  assert.deepEqual(codes("a.yml", wf("      - background: true\n        run: echo done\n")), []);
  assert.deepEqual(codes("a.yml", wf("      - parallel:\n          - run: echo x\n          - run: echo y\n")), []);
});
