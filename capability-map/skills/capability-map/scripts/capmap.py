#!/usr/bin/env python3
"""Capability map: .feature rules, their proof, and a check. Standard library only."""
import argparse, datetime, hashlib, json, pathlib, re, shlex, subprocess, sys, tempfile

ID = re.compile(r"^[A-Za-z0-9._-]+$")
KIND = r"(?:tests?|specs?|examples?|scenarios?|passed|passing)\b"
NO_TESTS = re.compile(rf"(?<![\d.,])0 {KIND}|\btests 0\b|\bcollected 0 items|\bno tests? (?:ran|found|to run|files?)", re.I)
SOME_TESTS = re.compile(rf"(?<![\d.,])[1-9]\d* {KIND}|\btests [1-9]", re.I)


def parse(text, path):
    """Return {id: {title, tags, words}} for the rules in one .feature file."""
    rules, tags, shared, rule, in_text = [], [], [], None, None
    inherited = []
    text = text.lstrip("\ufeff")
    # A Gherkin file with no rules and no ids belongs to another tool.
    if not re.search(r"^\s*Rule:|@id:", text, re.M):
        return {}
    for raw in text.splitlines():
        line = raw.strip()
        if in_text:
            (rule["lines"] if rule else shared).append(raw.rstrip())
            in_text = None if line.startswith(in_text) else in_text
            continue
        if not line or line.startswith("#"):
            continue
        if line.startswith("@"):
            tags += line.split()
            continue
        if line.startswith("Feature:"):
            inherited, tags = tags, []
        if line.startswith("Rule:"):
            rule = {"title": line[5:].strip(), "tags": inherited + tags, "lines": [line]}
            rules.append(rule)
        elif rule:
            rule["lines"] += tags + [line]
        elif line.startswith(("Scenario:", "Scenario Outline:", "Example:")):
            raise SystemExit(f"{path}: '{line}' is before the first Rule:; move it under a Rule")
        elif not line.startswith("Feature:"):
            shared += tags + [line]
        tags = []
        if line.startswith(('"""', "```")):
            in_text = line[:3]
    if not rules:
        raise SystemExit(f"{path}: no Rule: found")
    found = {}
    for r in rules:
        ids = [t[4:] for t in r["tags"] if t.startswith("@id:")]
        if len(ids) != 1 or not ID.match(ids[0]) or ids[0] in found:
            raise SystemExit(f"{path}: rule '{r['title']}' needs one unique @id:<name> tag")
        # @planned is a state, not words: it goes when the rule is built.
        body = "\n".join(sorted(t for t in r["tags"] if t != "@planned") + shared + r["lines"])
        found[ids[0]] = {"title": r["title"], "tags": r["tags"],
                         "words": hashlib.sha256(body.encode()).hexdigest()[:16]}
    return found


def collect(files):
    rules = {}
    for path, text in files:
        for key, rule in parse(text, path).items():
            rule["path"] = str(path)
            if key in rules:
                raise SystemExit(f"{path}: @id:{key} is used twice")
            rules[key] = rule
    return rules


def read(path):
    try:
        return path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raise SystemExit(f"{path}: not UTF-8; save it as UTF-8")


def load(root):
    return collect((p, read(p)) for p in sorted(root.rglob("*.feature")))


def now():
    # One clock for the person's machine and CI.
    return datetime.datetime.now(datetime.timezone.utc).date()


def git(*args, cwd):
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8")
    if done.returncode:
        raise SystemExit(f"git {args[0]} failed: {done.stderr.strip()}")
    return done.stdout


def rules_at(ref, root):
    names = git("ls-tree", "-r", "--name-only", "-z", ref, "--", ".", cwd=root).split("\0")
    return collect((n, git("show", f"{ref}:./{n}", cwd=root)) for n in names if n.endswith(".feature"))


def proofs_at(ref, root):
    if "proof.json" not in git("ls-tree", "--name-only", ref, "--", "proof.json", cwd=root).split():
        return {}
    try:
        return json.loads(git("show", f"{ref}:./proof.json", cwd=root))
    except ValueError:
        return {}


def no_op(command):
    """The obvious commands that pass and test nothing. It cannot catch them all."""
    name = pathlib.PurePath(command[0]).name
    return (name in ("", "true", ":", "echo", "printf")
            or (name.startswith(("python", "node")) and command[1:2] in (["-c"], ["-e"]) and command[2:] in (["pass"], [""]))
            or (name in ("sh", "bash", "dash", "zsh") and command[1:2] == ["-c"]
                and "".join(command[2:3]).strip() in ("", "true", ":", "exit", "exit 0")))


def run(command, out):
    """The exit code, and whether the output says that no test ran. A temporary file, so a left-over child cannot block."""
    with tempfile.TemporaryFile() as output:
        try:
            code = subprocess.run(command, stdout=output, stderr=subprocess.STDOUT).returncode
        except OSError as error:
            print(error, file=sys.stderr)
            return 1, False
        output.seek(0)
        text = output.read().decode("utf-8", "replace")
    out.write(text)
    out.flush()
    plain = re.sub(r"\x1b\[[0-9;]*m", "", text)
    return code, bool(NO_TESTS.search(plain)) and not SOME_TESTS.search(plain)


def agreed(rules):
    return {key: rule for key, rule in rules.items() if "@draft" not in rule["tags"]}


def changes(before, after):
    """Each change of the agreed rules, with the approval that is valid for this exact change only."""
    before, after = agreed(before), agreed(after)
    for key in sorted(before.keys() | after.keys()):
        old, new = before.get(key), after.get(key)
        if not old:
            what = "new agreed rule"
        elif not new:
            what = "agreed rule removed"
        elif old["words"] != new["words"]:
            what = "agreed rule changed"
        elif "@planned" in new["tags"] and "@planned" not in old["tags"]:
            what = "agreed rule marked @planned again, so it needs no proof"
        else:
            continue
        states = [f"{r['words']} {'@planned' in r['tags']}" if r else "none" for r in (old, new)]
        # A GitHub label has room for 34 characters of the id. The words have the full id, so the digest does too.
        yield key, what, f"rule:{key[:34]}@{hashlib.sha256(' > '.join(states).encode()).hexdigest()[:10]}"


def tag(rule, name, default=None):
    return next((t[len(name) + 2:] for t in rule["tags"] if t.startswith(f"@{name}:")), default)


def digest(path):
    # Line endings differ between checkouts, so they are not part of the report.
    return hashlib.sha256(pathlib.Path(path).read_bytes().replace(b"\r\n", b"\n")).hexdigest()[:16]


def load_proofs(store):
    if not store.is_file():
        return {}
    try:
        proofs = json.loads(store.read_text(encoding="utf-8"))
        for key, proof in proofs.items():
            datetime.date.fromisoformat(proof["date"])
            proof["words"]
            # Match the exclusive choice in prove, even for a manually edited or cached proof.
            if ("file" in proof) == ("run" in proof):
                raise ValueError(f"{key}: proof must have exactly one of run or file")
            if "file" in proof:
                if not isinstance(proof["file"], str) or not proof["file"]:
                    raise ValueError(f"{key}: file is not a non-empty path")
            elif not (isinstance(proof["run"], list) and proof["run"] and all(isinstance(part, str) for part in proof["run"])):
                raise ValueError(f"{key}: run is not a command")
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise SystemExit(f"{store} is not valid ({error!r}); restore it from git, then run prove again")
    return proofs


def problems(rules, proofs, today):
    for key, rule in rules.items():
        if "@draft" in rule["tags"]:
            continue
        sla = "@sla" in rule["tags"]
        if sla and not tag(rule, "source"):
            yield key, "SLA has no @source: tag"
        if sla and not re.search(r"\d", rule["title"]):
            yield key, "SLA has no number in its words"
        proof = proofs.get(key)
        if "@planned" in rule["tags"]:
            if proof:
                yield key, "has proof, so remove @planned"
            continue
        if not proof:
            yield key, "no proof"
            continue
        if proof["words"] != rule["words"]:
            yield key, "stale: the words changed after the proof"
        if "run" in proof and no_op(proof["run"]):
            yield key, f"the proof command tests nothing: {shlex.join(proof['run'])}"
        if "file" in proof:
            if not pathlib.Path(proof["file"]).is_file():
                yield key, f"proof file is missing: {proof['file']}"
            elif proof.get("sha") != digest(proof["file"]):
                yield key, "stale: the proof file changed after the proof"
        limit = tag(rule, "max-age", "30" if sla else None)
        if limit and not (limit.isascii() and limit.isdigit()):
            yield key, f"@max-age:{limit} is not a number of days"
            continue
        age = (today - datetime.date.fromisoformat(proof["date"])).days
        if age < 0:
            yield key, f"proof is dated in the future: {proof['date']}"
        elif limit and age > int(limit):
            yield key, f"stale: proof is {age} days old, limit {limit}"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default="features", type=pathlib.Path)
    sub = parser.add_subparsers(dest="verb", required=True)
    lister = sub.add_parser("list", help="list [word]: rules with the word in their file path, id or title")
    lister.add_argument("word", nargs="?", default="")
    lister.add_argument("--all", action="store_true", help="print each rule found, not only the first 10")
    prove = sub.add_parser("prove", help="prove <id> -- <command>, or prove <id> --file <report>")
    prove.add_argument("id")
    prove.add_argument("--file")
    prove.add_argument("--date", type=datetime.date.fromisoformat, help="date of the --file report")
    prove.add_argument("command", nargs="*")
    check = sub.add_parser("check")
    check.add_argument("--cached", action="store_true", help="trust proof.json; do not run the proof commands")
    check.add_argument("--base", help="fail if an agreed rule or its proof changed since this git ref")
    check.add_argument("--approved", action="store_true", help="the owner approved all those changes")
    check.add_argument("--approve", action="append", default=[], metavar="KIND:ID@DIGEST",
                       help="the owner approved this one change; the check prints the value")
    for command in (lister, check):
        command.add_argument("--json", action="store_true", help="print one JSON object")
    args = parser.parse_args(argv)

    if not args.root.is_dir():
        raise SystemExit(f"no {args.root}/ folder; add {args.root}/<area>/<name>.feature, or give --root")
    rules = load(args.root)
    store = args.root / "proof.json"
    proofs = load_proofs(store)
    today = now()

    if args.verb == "list":
        bad = {}
        for key, why in problems(rules, proofs, today):
            bad.setdefault(key, why)
        word = args.word.lower()
        found = [{"id": key, "state": "draft" if "@draft" in rule["tags"] else bad.get(
                      key, "planned" if "@planned" in rule["tags"] else "proven"),
                  "title": rule["title"], "path": rule["path"]}
                 for key, rule in rules.items() if any(word in text.lower() for text in (key, rule["path"], rule["title"]))]
        # A broad word must not fill the reader's context.
        total, found = len(found), found if args.all else found[:10]
        if args.json:
            print(json.dumps({"rules": found, "total": total}))
        else:
            for rule in found:
                print(f"{rule['id']}\t{rule['state']}\t{rule['title']}")
            if total > len(found):
                print(f"{total - len(found)} more; give a narrower word, or --all")
        return 0

    if args.verb == "prove":
        if args.id not in rules:
            raise SystemExit(f"no rule with @id:{args.id}; run `list` to see the ids")
        if bool(args.file) == bool(args.command):
            raise SystemExit("give either --file <report> or -- <command>")
        if args.file and not pathlib.Path(args.file).is_file():
            raise SystemExit(f"no file {args.file}")
        if args.command and no_op(args.command):
            raise SystemExit(f"{shlex.join(args.command)} tests nothing; give the command of a real test")
        code, empty = run(args.command, sys.stdout) if args.command else (0, False)
        if empty and not code:
            raise SystemExit(f"{args.id}: the command ran no tests, so nothing was recorded")
        if code:
            print(f"{args.id}: the command failed, so nothing was recorded", file=sys.stderr)
            return 1
        date = args.date or today
        if args.file and "@sla" in rules[args.id]["tags"] and not re.search(rb"\d", pathlib.Path(args.file).read_bytes()):
            raise SystemExit(f"{args.file} has no number; an SLA report needs the measured value")
        old = proofs.get(args.id, {})
        # The same report is the same measurement, so it keeps its date.
        if args.file and not args.date and old.get("sha") == digest(args.file):
            date = old["date"]
        proof = {"words": rules[args.id]["words"], "date": str(date)}
        proof.update({"file": args.file, "sha": digest(args.file)} if args.file else {"run": args.command})
        proofs[args.id] = proof
        proofs = {key: value for key, value in proofs.items() if key in rules}
        store.write_text(json.dumps(proofs, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(f"{args.id}: proof recorded")
        if "@planned" in rules[args.id]["tags"]:
            print(f"{args.id}: now remove @planned from the rule")
        return 0

    failed = [f"{key}: {why}" for key, why in problems(rules, proofs, today)]
    notes = [f"{key}: proof for a rule that is gone; the next prove removes it" for key in proofs if key not in rules]
    waiting = False
    if args.base:
        before = proofs_at(args.base, args.root)
        for key, proof in proofs.items():
            old = before.get(key)
            kinds = [json.dumps([p.get("run"), p.get("file")]) for p in (old, proof) if p]
            if old and key in rules and kinds[0] != kinds[1]:
                # The words have a lock, so the proof needs one too: a weaker command still passes.
                approval = f"proof:{key[:33]}@{hashlib.sha256((key + ' ' + ' > '.join(kinds)).encode()).hexdigest()[:10]}"
                if args.approved or approval in args.approve:
                    notes.append(f"{key}: the proof was replaced since {args.base} (approved by the owner)")
                else:
                    waiting = True
                    failed.append(f"{key}: the proof was replaced since {args.base}; the owner must approve this: {approval}")
        for key, what, approval in changes(rules_at(args.base, args.root), rules):
            if args.approved or approval in args.approve:
                notes.append(f"{key}: {what} (approved by the owner)")
            else:
                waiting = True
                failed.append(f"{key}: {what}; the owner must approve this: {approval}")
    if waiting and not args.cached:
        # A command that the owner has not seen must not run, also not through a rule that shares it.
        notes.append("no proof command ran: a change still needs the owner")
    elif not args.cached:
        # problems() has already reported known no-op proofs; never execute them.
        commands = {tuple(p["run"]) for k, p in proofs.items() if k in rules and "run" in p and not no_op(p["run"])}
        for command in sorted(commands):
            print(f"$ {shlex.join(command)}", file=sys.stderr, flush=True)
            # With --json, stdout holds only the result.
            code, empty = run(command, sys.stderr if args.json else sys.stdout)
            if code or empty:
                failed.append(f"proof command {'failed' if code else 'ran no tests'}: {shlex.join(command)}")
    count = len(agreed(rules))
    planned = sum("@planned" in rule["tags"] for rule in agreed(rules).values())
    if planned:
        notes.append(f"{planned} planned rule{' has' if planned == 1 else 's have'} no proof yet")
    if args.json:
        print(json.dumps({"rules": len(rules), "agreed": count, "problems": failed, "notes": notes}))
    else:
        for line in notes + failed:
            print(line)
        print(f"{len(rules)} rules, {count} agreed, {len(failed)} problems")
        if not count:
            print("no agreed rule yet, so there is nothing to pass: remove @draft from a rule the person agreed")
    return 1 if failed or not count else 0


if __name__ == "__main__":
    sys.exit(main())
