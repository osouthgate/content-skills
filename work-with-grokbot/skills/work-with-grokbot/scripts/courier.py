#!/usr/bin/env python3
"""Make and check agent-courier files (see references/courier.md).

The script only prints text. The agent then writes the file with its own
Dropbox or Drive connector. Python standard library only.

  courier.py new-ask    --from A --to B --ask TEXT [--links TEXT] [--expires ISO] [--retry-of ID] [--id ID]
  courier.py new-claim  --id ID --by A
  courier.py new-result --id ID --from A --status done|failed|blocked|needs_user --result TEXT [--links TEXT]
  courier.py mine       --me A < names.txt     (keep inbox names addressed to A or any)
  courier.py check      FILE                   (front matter and content rules)

Output of new-* is JSON: {"id", "path", "content"}; path is relative to the
agent-courier folder.
"""
import argparse
import json
import os
import re
import secrets
import sys
from datetime import datetime, timedelta, timezone

ID_RE = re.compile(r"^\d{8}T\d{6}-[0-9a-f]{4}$")
NAME_RE = re.compile(r"^[a-z][a-z0-9-]{1,23}$")
STATUSES = ("done", "failed", "blocked", "needs_user")
ASK_KEYS = ("id", "from", "to", "created")
RESULT_KEYS = ("id", "from", "status", "finished_at")
CLAIM_KEYS = ("id", "by", "claimed_at")
# Content the folder must never hold (protocol rule: no secrets, no mail text).
SECRET_RE = re.compile(
    r"(sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|xox[abp]-[A-Za-z0-9-]{10,}"
    r"|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----|(?i:bearer\s+[A-Za-z0-9._-]{20,}))"
)
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def iso(value, label):
    try:
        return datetime.fromisoformat(value).isoformat()
    except ValueError:
        sys.exit(f"{label} must be an ISO 8601 time: {value!r}")


def new_id():
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    return f"{stamp}-{secrets.token_hex(2)}"


def name(value, label):
    if not NAME_RE.match(value):
        sys.exit(f"{label} must be lowercase letters, digits or '-', 2-24 characters: {value!r}")
    return value


def front(pairs):
    return "---\n" + "".join(f"{k}: {v}\n" for k, v in pairs if v) + "---\n"


def emit(rid, path, content):
    problems = content_problems(content)
    if problems:
        sys.exit("refused: " + "; ".join(problems))
    json.dump({"id": rid, "path": path, "content": content}, sys.stdout)
    print()


def content_problems(text):
    out = []
    if SECRET_RE.search(text):
        out.append("looks like a secret or token")
    if EMAIL_RE.search(text):
        out.append("holds an email address (no mail content or contact details)")
    return out


def cmd_new_ask(a):
    rid = a.id or new_id()
    if not ID_RE.match(rid):
        sys.exit(f"bad id: {rid!r}")
    to = name(a.to, "--to")
    if a.retry_of and not ID_RE.match(a.retry_of):
        sys.exit(f"bad --retry-of id: {a.retry_of!r}")
    # Default expiry 24 hours: an old unclaimed ask must not run days later.
    expires = iso(a.expires, "--expires") if a.expires else (
        datetime.now(timezone.utc).replace(microsecond=0) + timedelta(hours=24)).isoformat()
    head = front([
        ("id", rid), ("from", name(a.frm, "--from")), ("to", to),
        ("created", now()), ("expires", expires), ("retry_of", a.retry_of),
    ])
    body = f"\n## Ask\n\n{a.ask.strip()}\n\n## Links\n\n{(a.links or 'None.').strip()}\n"
    emit(rid, f"inbox/{rid}--to-{to}.md", head + body)


def cmd_new_claim(a):
    if not ID_RE.match(a.id):
        sys.exit(f"bad id: {a.id!r}")
    head = front([("id", a.id), ("by", name(a.by, "--by")), ("claimed_at", now())])
    emit(a.id, f"claims/{a.id}.md", head)


def cmd_new_result(a):
    if not ID_RE.match(a.id):
        sys.exit(f"bad id: {a.id!r}")
    head = front([
        ("id", a.id), ("from", name(a.frm, "--from")), ("status", a.status), ("finished_at", now()),
    ])
    body = f"\n## Result\n\n{a.result.strip()}\n\n## Links\n\n{(a.links or 'None.').strip()}\n"
    emit(a.id, f"results/{a.id}.md", head + body)


def cmd_mine(a):
    me = name(a.me, "--me")
    for line in sys.stdin.read().split():
        m = re.match(r"^(\d{8}T\d{6}-[0-9a-f]{4})--to-([a-z0-9-]+)\.md$", os.path.basename(line))
        if m and m.group(2) in (me, "any"):
            print(line)


def parse(text):
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    if not m:
        return None
    pairs = {}
    for ln in m.group(1).splitlines():
        k, _, v = ln.partition(":")
        pairs[k.strip()] = v.strip()
    return pairs


def cmd_check(a):
    with open(a.file, encoding="utf-8") as fh:
        text = fh.read()
    meta = parse(text)
    if meta is None:
        sys.exit("no front matter")
    base = os.path.basename(a.file)
    if "to" in meta:
        keys = ASK_KEYS
    elif "status" in meta:
        keys = RESULT_KEYS
    else:
        keys = CLAIM_KEYS
    problems = [f"missing {k}" for k in keys if not meta.get(k)]
    if meta.get("id") and not ID_RE.match(meta["id"]):
        problems.append("bad id")
    if meta.get("id") and not base.startswith(meta["id"]):
        problems.append("file name does not start with the id")
    if keys is ASK_KEYS and meta.get("to") and not base.endswith(f"--to-{meta['to']}.md"):
        problems.append("file name does not end with --to-<to>.md")
    if keys is RESULT_KEYS and meta.get("status") not in STATUSES:
        problems.append(f"status must be one of {', '.join(STATUSES)}")
    problems += content_problems(text)
    if problems:
        sys.exit("; ".join(problems))
    print("ok")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("new-ask")
    s.add_argument("--from", dest="frm", required=True)
    s.add_argument("--to", required=True)
    s.add_argument("--ask", required=True)
    s.add_argument("--links")
    s.add_argument("--expires")
    s.add_argument("--retry-of", dest="retry_of")
    s.add_argument("--id")
    s.set_defaults(fn=cmd_new_ask)

    s = sub.add_parser("new-claim")
    s.add_argument("--id", required=True)
    s.add_argument("--by", required=True)
    s.set_defaults(fn=cmd_new_claim)

    s = sub.add_parser("new-result")
    s.add_argument("--id", required=True)
    s.add_argument("--from", dest="frm", required=True)
    s.add_argument("--status", required=True, choices=STATUSES)
    s.add_argument("--result", required=True)
    s.add_argument("--links")
    s.set_defaults(fn=cmd_new_result)

    s = sub.add_parser("mine")
    s.add_argument("--me", required=True)
    s.set_defaults(fn=cmd_mine)

    s = sub.add_parser("check")
    s.add_argument("file")
    s.set_defaults(fn=cmd_check)

    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
