# Caching: when, where and how to do it safely

A cache is a copy of an answer that may be out of date. It saves work. It also
adds three risks: a stale answer, a leak between users, and memory that grows.
Add one only when the cheaper fix has been done and the number still says so.

This page covers caches in running code. For CI and build caches, use
`ci-optimiser`. For prompt caching of Claude API calls, use the `claude-api`
skill.

## 1. The ladder: stop at the first step that is enough

1. **Remove the work.** Does anyone need the result?
2. **Do the work cheaper.** Fix the query, add the index, fix the algorithm
   (performance.md).
3. **Keep the result in a local variable** for the length of one request or
   one function call. This is free, has no freshness problem and cannot leak
   between requests.
4. **Memoise a pure function** in the process. Same input, same output, no
   outside state.
5. **Cache in the process, with a bound and an expiry.** A small LRU.
6. **Cache in a shared store** (Redis, Memcached) when many processes need
   the same copy.
7. **Cache at the HTTP layer** (browser, proxy, CDN) with cache headers.

Each step up gains reach and loses simplicity. Record why you stopped where
you did.

## 2. The six questions to answer for each cache

Write the answers in the code, next to the cache.

1. **Key: what makes two answers different?** Put every input in the key:
   the caller (user, tenant, role or permission set), the locale, the
   parameters, and the **version of the source data**. A key that holds only
   an object id is a leak when two users may see different parts of the
   object. Build keys in one function, so that no call site makes its own.
2. **Value: what is stored?** Store the least. Never store a secret, a
   token or a whole request. Do not store a value that depends on who asks,
   under a key that does not.
3. **Freshness: when does the copy stop being true?** Choose one:
   - a time to live (TTL), when a little staleness is fine;
   - an event (invalidate on write), when staleness is not fine;
   - a version in the key (`source_version`), so a change makes a new key and
     the old copy just ages out. This is the simplest safe pattern.
4. **Bound: how big can it grow?** Set a maximum size (LRU) and a TTL.
   A cache with no bound is a memory leak.
5. **Stampede: what happens when a hot key expires?** Many callers rebuild
   it at once. Use single-flight (one rebuild, others wait for it), and add
   jitter to TTLs so that keys do not all expire together.
6. **Failure: what happens when the cache is down or wrong?** Fall through
   to the source. Never let a cache failure grant access. Never let it
   return another user's data.

## 3. Rules that prevent the usual bugs

- **Cache the data, not the decision.** Do not cache "user X may read Y"
  longer than the shortest permission change you accept. Re-check access on
  every read, then use the cache for the data.
- **Negative results.** Cache "not found" with a short TTL, or an attacker or a
  bug can force repeated expensive misses. Do not cache errors for long.
- **Invalidate on every write path.** List every place that changes the
  source. Include admin tools, imports, scripts and migrations. A missed path
  is a stale-read bug.
- **Do not cache across a trust boundary.** A shared cache that serves
  several tenants is a security boundary. Test it as one.
- **Measure hits.** Count hits, misses and evictions. A cache with a hit rate
  under about 50% on a hot path may cost more than it saves.
- **Warm start is not a requirement.** The app must be correct with an empty
  cache.

## 4. Tests every cache needs

1. **Stale-read test.** Read, change the source, read again. The second read
   shows the change (or only after the stated TTL, with a fake clock).
2. **Cross-user test.** User A reads. User B, who may not see the same data,
   reads. B gets B's answer or a denial, never A's.
3. **Bound test.** Insert more than the maximum. Size stays at the maximum.
4. **Cold test.** With an empty cache, the result is the same.
5. **Failure test.** With the cache store failing, the call still works (or
   fails closed for access checks).

Use a fake clock, not `sleep`.

## 5. Process cache patterns

```ts
// A bounded, expiring cache. Keep it small. Use a tested library when you have one.
class Lru<V> {
  private map = new Map<string, { v: V; exp: number }>();
  constructor(private max: number, private ttlMs: number, private now = Date.now) {}
  get(k: string): V | undefined {
    const e = this.map.get(k);
    if (!e) return undefined;
    if (e.exp <= this.now()) { this.map.delete(k); return undefined; }
    this.map.delete(k); this.map.set(k, e);      // mark as recently used
    return e.v;
  }
  set(k: string, v: V) {
    this.map.delete(k);
    this.map.set(k, { v, exp: this.now() + this.ttlMs });
    if (this.map.size > this.max) this.map.delete(this.map.keys().next().value!);
  }
}
```

Single-flight for async rebuilds: keep a `Map<string, Promise<V>>` of
rebuilds in progress. A second caller for the same key awaits the same promise.
Remove the entry when the promise settles, success or failure.

Python: `functools.lru_cache(maxsize=N)` on a **plain function** only. On a
method it keeps `self` alive. For a TTL, use `cachetools.TTLCache`.

## 6. Database-side notes

- **Prepared statements** are a cache that you should use: prepare once,
  run many times.
- **A result cache is the last resort for a query.** First add the index,
  select fewer columns and page the result. If the query is still costly and
  the data changes slowly, keep a summary table that you update on write, or
  a cache keyed with the source version.
- **SQLite:** use WAL mode for mixed reads and writes. Set `busy_timeout`, so
  a writer waits for a lock instead of failing at once. Run `PRAGMA optimize`
  (or `ANALYZE`) so the planner has statistics. Watch the WAL file: a reader
  that never ends stops checkpoints, and the file grows. The number of bound
  parameters is limited, so chunk a long `IN (...)` list. Batch writes in one
  transaction. Check plans with `EXPLAIN QUERY PLAN`. Do not weaken the
  `synchronous` setting to gain speed if the project's rules set it for
  durability. Use the online backup API for copies, not a file copy of a live
  database.
- **Postgres:** read `EXPLAIN (ANALYZE, BUFFERS)`. `pg_stat_statements` shows
  the costly queries. Add indexes for the real filters.

## 7. HTTP caching

| Content | Header | Note |
|---|---|---|
| Fingerprinted static files (`app.3f9c1.js`) | `Cache-Control: public, max-age=31536000, immutable` | The name changes when the content changes |
| HTML pages that differ per user | `Cache-Control: private, no-cache` or `no-store` | `no-store` for anything sensitive |
| Public data that changes slowly | `Cache-Control: public, max-age=60, stale-while-revalidate=300` | Pick values from how stale is acceptable |
| Any response with an `ETag` or `Last-Modified` | Support `If-None-Match`, return `304` | Saves the body, not the work, unless the check is cheap |
| Responses that depend on a header (language, encoding) | `Vary: Accept-Language` | A missing `Vary` serves the wrong copy |
| Responses with `Set-Cookie` or user data | Never `public` | A shared cache would serve one user's data to another (A01, A02) |
| A response with no `Cache-Control` at all | Set one on purpose | Caches may keep it by heuristic, based on `Last-Modified` |
| Shared-cache lifetime that differs from the browser's | `s-maxage=N` for shared caches, `max-age=N` for browsers | A request with `Authorization` is not stored by a shared cache unless the response says `public`, `s-maxage` or `must-revalidate` |
| Responses that differ by login | `Vary: Cookie` or `Vary: Authorization`, or `private` | A missing `Vary` serves one user's copy to another |

Check the response headers with `curl -I`. Do not guess.

## 8. Caching for model and API calls

- Cache a deterministic call (same model, same prompt, same settings) by the
  hash of all three. Put the model name and the prompt version in the key.
  This saves cost in evals and tests.
- Do not cache a call whose answer depends on the caller's private data under
  a shared key.
- For provider prompt caching (Claude and others), keep the stable part of the
  prompt first and the changing part last. See the `claude-api` skill.
- In tests, use a fake. Never a live paid call.

## 9. When to remove a cache

A cache that nobody can explain, that has a low hit rate, or that has caused
a stale-read bug twice is a candidate for deletion. Remove it, measure, and
keep the removal if the number holds. Use `subtract` for the clean-up.
