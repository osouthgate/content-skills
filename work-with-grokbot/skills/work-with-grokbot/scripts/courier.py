#!/usr/bin/env python3
"""Make and check agent-courier files (see references/courier.md).

The script only prints text. The agent then writes the file with its own
Dropbox or Drive connector. Python standard library only.

  courier.py new-ask    --from A --to B --ask TEXT [--links TEXT] [--expires ISO] [--retry-of ID] [--id ID]
  courier.py new-claim  --id ID --by A
  courier.py new-result --id ID --from A --status done|failed|blocked|needs_user --result TEXT [--links TEXT]
  courier.py mine       --me A < names.txt     (keep inbox names addressed to A or any)
  courier.py check      FILE [--kind ask|claim|result]   (front matter and content rules)
  courier.py accept     --claim FILE --result FILE        (does the result match the winning claim?)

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
# Agents that can be addressed (--to). Add a name here to add an agent.
# "claudey" is the default Grok Bot webhook bot name: it is the same agent as "grok".
AGENTS = ("claude", "codex", "chatgpt", "grok", "cursor", "gemini", "opencode", "any")
ALIASES = {"claudey": "grok"}
KINDS = ("ask", "claim", "result")
FOLDER_KIND = {"inbox": "ask", "done": "ask", "claims": "claim", "results": "result"}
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
        parsed = datetime.fromisoformat(value)
    except ValueError:
        sys.exit(f"{label} must be an ISO 8601 time with an offset: {value!r}")
    if parsed.tzinfo is None:
        sys.exit(f"{label} needs a time zone offset (for example +00:00 or Z): {value!r}")
    return parsed.isoformat()


def new_id():
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    return f"{stamp}-{secrets.token_hex(2)}"


def name(value, label):
    if not NAME_RE.match(value):
        sys.exit(f"{label} must be lowercase letters, digits or '-', 2-24 characters: {value!r}")
    return value


def who(value, label):
    """A sender name (--from, --by): lower case, may carry a session suffix.
    The alias claudey is turned into grok, also in claudey-a1b2."""
    value = name(value, label)
    for old, new in ALIASES.items():
        if value == old or value.startswith(old + "-"):
            return new + value[len(old):]
    return value


def agent(value, label):
    value = ALIASES.get(name(value, label), value)
    if value not in AGENTS:
        sys.exit(f"{label} must be one of {', '.join(AGENTS)} (or claudey for grok): {value!r}. "
                 "Add the name to AGENTS in courier.py to address another agent.")
    return value


def front(pairs):
    return "---\n" + "".join(f"{k}: {v}\n" for k, v in pairs if v) + "---\n"


def emit(rid, path, content):
    problems = content_problems(content)
    if problems:
        sys.exit("refused: " + "; ".join(problems))
    json.dump({"id": rid, "path": path, "content": content}, sys.stdout)
    print()


def has_email(text):
    for m in EMAIL_RE.finditer(text):
        tail = text[m.end():m.end() + 2]
        # user@host in a URL (ssh://git@host/x, https://user@host) is not mail.
        if text[:m.start()].endswith("://"):
            continue
        # git@host:path is an SCP-style git remote, not a mail address.
        if m.group().startswith("git@") and len(tail) == 2 and tail[0] == ":" and not tail[1].isspace():
            continue
        return True
    return False


def content_problems(text):
    out = []
    if SECRET_RE.search(text):
        out.append("looks like a secret or token")
    if has_email(text):
        out.append("holds an email address (no mail content or contact details)")
    return out


def cmd_new_ask(a):
    rid = a.id or new_id()
    if not ID_RE.match(rid):
        sys.exit(f"bad id: {rid!r}")
    to = agent(a.to, "--to")
    if a.retry_of and not ID_RE.match(a.retry_of):
        sys.exit(f"bad --retry-of id: {a.retry_of!r}")
    # Default expiry 24 hours: an old unclaimed ask must not run days later.
    expires = iso(a.expires, "--expires") if a.expires else (
        datetime.now(timezone.utc).replace(microsecond=0) + timedelta(hours=24)).isoformat()
    head = front([
        ("id", rid), ("from", who(a.frm, "--from")), ("to", to),
        ("created", now()), ("expires", expires), ("retry_of", a.retry_of),
    ])
    body = f"\n## Ask\n\n{a.ask.strip()}\n\n## Links\n\n{(a.links or 'None.').strip()}\n"
    emit(rid, f"inbox/{rid}--to-{to}.md", head + body)


def cmd_new_claim(a):
    if not ID_RE.match(a.id):
        sys.exit(f"bad id: {a.id!r}")
    head = front([("id", a.id), ("by", who(a.by, "--by")), ("claimed_at", now())])
    emit(a.id, f"claims/{a.id}.md", head)


def cmd_new_result(a):
    if not ID_RE.match(a.id):
        sys.exit(f"bad id: {a.id!r}")
    head = front([
        ("id", a.id), ("from", who(a.frm, "--from")), ("status", a.status), ("finished_at", now()),
    ])
    body = f"\n## Result\n\n{a.result.strip()}\n\n## Links\n\n{(a.links or 'None.').strip()}\n"
    emit(a.id, f"results/{a.id}.md", head + body)


def cmd_mine(a):
    me = agent(a.me, "--me")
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


def kind_of(path, forced):
    if forced:
        return forced
    base = os.path.basename(path)
    folder = os.path.basename(os.path.dirname(os.path.abspath(path)))
    if folder in FOLDER_KIND:
        return FOLDER_KIND[folder]
    if "--to-" in base:
        return "ask"
    sys.exit("cannot tell the kind of file: put it in inbox/, claims/ or results/, or pass --kind")


def file_problems(path, forced=None):
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    meta = parse(text)
    if meta is None:
        return None, ["no front matter"]
    kind = kind_of(path, forced)
    base = os.path.basename(path)
    keys = {"ask": ASK_KEYS + ("expires",), "claim": CLAIM_KEYS, "result": RESULT_KEYS}[kind]
    problems = [f"missing {k}" for k in keys if not meta.get(k)]
    if meta.get("id") and not ID_RE.match(meta["id"]):
        problems.append("bad id")
    if meta.get("id") and not base.startswith(meta["id"]):
        problems.append("file name does not start with the id")
    if kind == "ask":
        for k in ("from", "to"):
            if meta.get(k) and not NAME_RE.match(meta[k]):
                problems.append(f"bad {k}")
        if meta.get("to") and meta["to"] not in AGENTS:
            problems.append(f"to must be one of {', '.join(AGENTS)}")
        # Area is only in the file name: --to-<agent>.md or --to-<agent>-<area>.md.
        # <area> is lowercase kebab-case. `to` stays the bare agent name.
        area = r"(?:-[a-z0-9]+(?:-[a-z0-9]+)*)?"
        if meta.get("to") and base.startswith(meta.get("id", "")) and not re.search(
                rf"--to-{re.escape(meta['to'])}{area}\.md$", base):
            problems.append("file name does not end with --to-<to>.md or --to-<to>-<area>.md")
        if meta.get("retry_of") and not ID_RE.match(meta["retry_of"]):
            problems.append("bad retry_of")
    elif kind == "claim":
        if meta.get("by") and not NAME_RE.match(meta["by"]):
            problems.append("bad by")
    else:
        if meta.get("from") and not NAME_RE.match(meta["from"]):
            problems.append("bad from")
        if meta.get("status") not in STATUSES:
            problems.append(f"status must be one of {', '.join(STATUSES)}")
    for k in ("created", "expires", "claimed_at", "finished_at"):
        if meta.get(k):
            try:
                if datetime.fromisoformat(meta[k].replace("Z", "+00:00")).tzinfo is None:
                    problems.append(f"{k} needs a time zone offset")
            except ValueError:
                problems.append(f"{k} is not an ISO 8601 time")
    problems += content_problems(text)
    return meta, problems


def cmd_check(a):
    _, problems = file_problems(a.file, a.kind)
    if problems:
        sys.exit("; ".join(problems))
    print("ok")


def cmd_accept(a):
    claim, cp = file_problems(a.claim, "claim")
    result, rp = file_problems(a.result, "result")
    problems = cp + rp
    if not problems and claim["id"] != result["id"]:
        problems.append("claim and result are for different ids")
    # One rule: `from` in the result must equal `by` in the claim, exactly,
    # including any session suffix (claude-a1b2).
    if not problems and result["from"] != claim["by"]:
        problems.append(f"result from {result['from']!r} is not the claim by {claim['by']!r}")
    if problems:
        sys.exit("; ".join(problems))
    print("accepted")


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
    s.add_argument("--kind", choices=KINDS)
    s.set_defaults(fn=cmd_check)

    s = sub.add_parser("accept")
    s.add_argument("--claim", required=True)
    s.add_argument("--result", required=True)
    s.set_defaults(fn=cmd_accept)

    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
