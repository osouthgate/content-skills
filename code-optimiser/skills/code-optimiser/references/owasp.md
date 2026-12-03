# OWASP Top 10:2025 checklist

Source of the category names and order: the OWASP Top 10:2025 at
<https://top10.owasp.org/2025/>. The check lists below are written for this
skill. They are not copied from OWASP.

How to use this page: for each category, read "Look for", run the
scanner rules that name it, answer the "Ask" questions about the real system,
and apply the fix pattern. The scanner covers only what a text match can see.
The questions cover the rest. Record any "I could not check" in the report.

If you know the 2021 list: SSRF is now part of A01. Security misconfiguration
rises from A05 to A02. Cryptographic failures move from A02 to A04. Injection
moves from A03 to A05. A03 widens the old "vulnerable components" item to the
whole supply chain. A10 is new.

The scanner tags each rule with the category that OWASP lists for the matching
weakness (CWE). Hard-coded credentials and secret compares sit in A07.
Mass assignment and unsafe deserialisation sit in A08. Path traversal, CSRF
and open redirect sit in A01.

## A01 Broken access control

A caller reads or changes something that they must not.

- **Look for:** an object read by id with no owner or tenant check (IDOR);
  an admin route with no role check; a path built from caller input; a URL
  fetched from caller input (SSRF); a redirect to a caller-supplied address;
  a state-changing route with no CSRF defence (token, or `SameSite` cookies
  plus an origin check); an archive unpacked with no path check (zip slip); a
  file upload with no type, size and name check; a cache key with no user
  part.
- **Scanner:** `sec-ssrf`, `sec-path-traversal`, `sec-open-redirect`,
  `sec-archive-extract`, `cache-key-no-scope`.
- **Ask:** is the check on the server for every route, not only hidden in the
  UI? Is the default "deny"? Does each query that reads a record by id also
  filter by the caller's owner or tenant? Is access checked again on every
  read, not only when a page loads?
- **Fix pattern:** one function decides access, and every route calls it. Fetch
  by `(id, owner)`, not by `id`. Pick fields by name. For URLs, allow-list
  hosts, resolve the name, refuse private and link-local ranges, **connect to
  the address you checked** (so that a second DNS answer cannot change the
  target), refuse redirects, and set a timeout. For files, resolve symlinks
  (`realpath`), then check that the path equals the allowed root or starts
  with the root plus a path separator (`/srv/app-evil` must not pass for
  `/srv/app`).
- **Test:** user B asks for user A's record and gets a denial. A route with no
  login gets a 401.

## A02 Security misconfiguration

The code is right but the set-up is open.

- **Look for:** debug mode on; default accounts or keys; open CORS; certificate
  checks off; a service bound to all interfaces; missing security headers
  (`Content-Security-Policy`, `X-Content-Type-Options`,
  `Strict-Transport-Security`, `Referrer-Policy`, and `frame-ancestors` or
  `X-Frame-Options` against clickjacking); secrets in the browser bundle
  (`NEXT_PUBLIC_*`, `VITE_*`, `REACT_APP_*` names, published source maps);
  verbose errors that show
  stack traces; cookies with no `HttpOnly`, `Secure` or `SameSite`; public
  cloud storage; unneeded features and ports.
- **Scanner:** `sec-cors-any`, `sec-tls-off`, `sec-debug-on`,
  `sec-cookie-flags`, `sec-bind-all`, `sec-client-secret-env`,
  `cache-public-header`.
- **Ask:** does production differ from development in config only? Is the
  config checked in a test or a start-up check? Are errors shown to the
  caller short and free of internals?
- **Fix pattern:** safe defaults in code. Turn on a feature on purpose. Fail
  at start-up on an unsafe production config. Send the security headers from
  one place.
- **Test:** a test reads the response headers and the cookie flags.

## A03 Software supply chain failures

A dependency, a build step or a distribution path is compromised or unchecked.

- **Look for:** no lock file; versions of `*`, `latest` or a URL; install
  scripts; a workflow step that follows a branch; `curl | sh`; a workflow that
  runs pull-request code with secrets (`pull_request_target`); dependencies
  that nobody maintains; no audit of known vulnerabilities; a build that
  pulls unpinned images.
- **Scanner:** `sec-no-lockfile`, `sec-pkg-loose-version`,
  `sec-pkg-install-script`, `sec-action-branch-ref`, `sec-pr-target`,
  `sec-pipe-to-shell`.
- **Run, if the tools and the network are there:** `npm audit --omit=dev`,
  `pnpm audit --prod`, `pip-audit`, `osv-scanner`, and
  `gitleaks detect --redact --no-banner` (`--redact` keeps secrets out of the
  output). Never run `audit fix`: upgrade one package per commit and run the
  checks. Say what you could not run.
- **Fix pattern:** commit the lock file. Pin CI actions to a full commit SHA.
  Install with the frozen lock file in CI. Give a workflow the least
  permissions (`permissions:` block). Keep secrets out of jobs that run
  untrusted code. Review each new dependency: who maintains it, what does it
  pull in, can a few lines replace it?
- **Link:** for CI speed, use `ci-optimiser`. Never drop a scan to save time.

## A04 Cryptographic failures

Data is not protected as well as it needs to be.

- **Look for:** MD5 or SHA-1 for security; fast hashes for passwords; ECB or
  a home-made cipher; keys, tokens or passwords in source; random numbers
  from a non-crypto source for tokens or ids; plain `http`; a normal `==` on
  a secret; no encryption for data at rest that needs it; keys with no
  rotation path.
- **Scanner:** `sec-weak-hash`, `sec-weak-random`, `sec-ecb-cipher`,
  `sec-plain-http`. Secret compares and hard-coded credentials are tagged A07
  (see A07).
- **Ask:** which data is sensitive? Where is it stored, sent and logged? Where
  does each key live, and who can read it? Can a key be rotated without a
  release?
- **Fix pattern:** SHA-256 or better for integrity. argon2id, scrypt or bcrypt
  for passwords. AES-GCM or ChaCha20-Poly1305 for encryption. `crypto`
  random functions for secrets. `timingSafeEqual` for compares. Keys from the
  environment or a key store. TLS everywhere.
- **If you find a real secret:** do not print it. Name the file and line.
  The secret must be rotated. In a repository that may go public, tell the
  owner, because history rewrite is their decision.

## A05 Injection

Caller input is run as code or as a query.

- **Look for:** SQL built with string joins, templates or f-strings; shell
  lines built from variables; `eval`, `new Function`; HTML built from data
  and put in the page (XSS); `postMessage` handlers that do not check the
  sender's origin; LDAP, XPath, NoSQL and template queries built from input; a pattern from a caller in a regex (ReDoS); text from a pull
  request used in a workflow `run:` line; a caller's text put in a model
  prompt that holds tools or secrets (see the LLM note below).
- **Scanner:** `sec-sql-built-from-text`, `sec-shell-exec`, `sec-eval`,
  `sec-xss-sink`, `sec-workflow-injection`, `perf-regexp-from-input`.
- **Fix pattern:** bound parameters for every value. An allow-list for table
  and column names. `execFile` or `spawn` with an argument array and no
  shell. `textContent`, or a vetted sanitiser. A framework that escapes
  output by default. Pass workflow text through `env:`, not into the script.
- **Test:** send a quote-and-comment string, a shell substitution such as
  `$(id)`, and `<img onerror=...>` through the real entry point. Use a
  temporary folder and a throwaway database. The payload must have no
  destructive effect even if the fix fails. Nothing runs, and the text comes
  back as text.

## A06 Insecure design

The design lacks a control that no line of code can add later.

- **Look for (needs reading and thinking, not scanning):** no rate limit on
  login, reset or costly endpoints; no limit on size, count or depth of
  input; a business flow that can be abused (free trial loops, bulk
  actions); no threat model; trust placed in the client; a "temporary" bypass.
- **Ask:** what is the worst thing a signed-in user can do with each
  action? What stops them doing it a million times? Is there a written list of
  threats, and does a test cover each?
- **Fix pattern:** limits on rate, size and count at the edge. A written
  threat model that lists each threat and the control that stops it. Tests
  that act as the attacker. The design needs approval from the owner, so
  report it. Do not invent a new control quietly.

## A07 Authentication failures

The system cannot be sure who is calling.

- **Look for:** a token that is decoded and not verified; an allowed algorithm
  of `none`; no expiry; weak or no limits on login attempts; passwords
  stored weak; session ids in URLs; a session that survives logout or password
  change; a default or shared account; a reset flow that leaks whether an
  account exists.
- **Scanner:** `sec-jwt-decode`, `sec-jwt-unverified`, `sec-jwt-no-alg`,
  `sec-timing-compare`, `sec-hardcoded-secret`, `sec-secret-token-shape`,
  `sec-cookie-flags`.
- **Ask:** is the login a standard, tested library? Is there a second factor
  for high-risk actions? Is a session killed on logout and on password change?
- **Fix pattern:** use the framework's auth. Verify signature, issuer,
  audience and expiry. Fix the algorithm list. Rotate the session id on
  login. Limit attempts per account and per address. Give the same reply for
  "no such user" and "wrong password".

## A08 Software or data integrity failures

Code or data is trusted without a check.

- **Look for:** loading data in a code-carrying format (`pickle`, `marshal`,
  unsafe YAML, Java serialisation); merging caller objects into existing
  ones (prototype pollution: `__proto__`, `constructor`, deep merge helpers);
  a whole request body copied into a record (mass assignment); a script or style from another host with
  no `integrity` attribute; an auto-update with no signature check; a CI step
  that runs a downloaded script; a plugin loaded from a path that a caller
  controls; a webhook with no signature check.
- **Scanner:** `sec-unsafe-deserialise`, `sec-mass-assign`,
  `sec-script-no-sri`, `sec-pipe-to-shell`.
- **Fix pattern:** JSON and a schema check at the boundary. Safe loaders.
  Verify a signature or a pinned checksum before you run or load anything
  that came from outside. Check webhook signatures with a constant-time
  compare.

## A09 Security logging and alerting failures

An attack happens and nobody can see it or act on it.

- **Look for:** no log of logins, denials, changes to access and failed
  validation; a log line that writes a password, token, cookie or a whole
  request; logs that a caller can forge by sending a new line; no alert on
  repeated failures; logs kept where an attacker can delete them.
- **Scanner:** `sec-log-secret`.
- **Ask:** can we answer "who did what, when" for a sensitive action? Does
  a person get a message when something odd happens?
- **Fix pattern:** one audit log for security events, with the actor, the
  action, the target and the time. No secrets in logs. Strip new lines from
  logged input. Add an alert on a burst of denials or failures.

## A10 Mishandling of exceptional conditions

Errors and odd states are handled badly, or not at all.

- **Look for:** an empty `catch`; `catch` that returns "allowed"; `except:
  pass`; an error that shows internals to the caller; a network call with no
  timeout; no handling of a full disk, a missing file or a closed socket; a
  half-done change after an error (no transaction); a resource that is not
  released on an error path.
- **Scanner:** `sec-empty-catch`, `sec-fail-open`, `sec-no-timeout`. A query
  with no limit (`perf-unbounded-query`) is also a resource-limit risk, but the
  scanner does not tag it.
- **Ask:** when this check cannot finish, does the code allow or deny? After an
  error in the middle, is the data still consistent?
- **Fix pattern:** fail closed. Handle each error at the place that can do
  something useful, or let it rise to one handler. Use a transaction for
  multi-step changes. Return a short, plain message to the caller and the
  detail to the log. Set a timeout on every outside call. Test the error
  paths on purpose.

## Add-on: apps that use language models

If the code calls a model, tools or agents, also check the current OWASP Top
10 for LLM Applications (<https://genai.owasp.org/llm-top-10/>):

- **Prompt injection:** text from an email, page or file can try to give the
  model orders. Treat all of it as data. Never give such a model a tool that
  can send, pay, delete or read secrets without a human approval or a fixed
  rule.
- **Insecure output handling:** treat model output as untrusted input. Do not
  run it, put it in a query, or put it in the page raw.
- **Excessive agency:** give each tool the smallest scope. Log each call.
- **Sensitive data in prompts and logs:** send the least. Keep keys out of
  prompts.
- **Unbounded consumption:** set limits on tokens, calls and cost.

## Add-on: HTTP APIs

The OWASP API Security Top 10 adds ideas that the web list names less
sharply: broken object-level authorisation (the IDOR in A01), broken
property-level authorisation (mass assignment), unrestricted resource
consumption (limits, A06) and unsafe use of other APIs (A05, A08).

## Reporting a security finding

One row each: id, OWASP id, place (`file:line`), who can reach it, evidence
(test that fails today, code read, scanner only), fix, status. Rank by
reach times damage. Mark any guess as a guess. Do not put a working
exploit, or a real secret, in the report.
