# Performance: how to find it, prove it, fix it

Use this for the baseline and to investigate hot paths after the scan.

## 0. Measure before you touch anything

| Stack | Time | Where the time goes | Memory |
|---|---|---|---|
| Node | `console.time`, `performance.now()`, `hyperfine` for a CLI | `node --cpu-prof`, `node --inspect` with the Chrome profiler | `node --heap-prof`, `process.memoryUsage()` |
| Python | `time.perf_counter()`, `timeit`, `hyperfine` | `cProfile` with `snakeviz`, `py-spy top` for a live process | `tracemalloc` |
| Go | `testing.B` benchmarks | `pprof` (cpu), `go tool trace` | `pprof` (heap) |
| Browser | Lighthouse, the Performance panel | the Performance panel | the Memory panel |
| Database | `EXPLAIN` (`EXPLAIN QUERY PLAN` in SQLite) | the slow query log, `pg_stat_statements` | - |

Rules for a fair number:

- Run the measure at least five times. Report the median and the worst run.
- Use data of a realistic size. An index that helps on 100 000 rows does
  nothing on 20 rows.
- Warm up first. The first run pays for caches and JIT.
- Change one thing between two measures.
- Count work, not only time. **Query count** and **bytes read** are steady
  where wall time is noisy. A test that asserts "this endpoint runs at most 3
  queries" stays useful for ever.

### Check whether reads grow with a page

1. Call the same entry point with a small page and a representative large
   page. Use the same fixture, caller, filters and options. Include a mix of
   rows that takes the important branches, such as metadata from multiple
   accounts. Confirm how many rows each call returned.
2. Scope the counter to one request in a test. Inject it at the database or
   store boundary so reads from helpers, serializers and lazy relations
   count too. Use isolated fixture data, reset or take the difference for
   each request, and keep only counts or fixed operation names. Label the
   numbers as store calls if the counter wraps a store facade. One store call
   can issue several SQL statements.
3. Compare the two counts before and after the change. Account for deliberate
   batch chunks. If reads grow with every row, follow the render or mapping
   loop through each helper to find the repeated work. A text scan can miss
   the call when the loop contains only a helper name.
4. Fetch the shared data once per request or batch the needed keys. Check
   that rows, order and values still match. Repeat the request after a data or
   setting change. For user-scoped data, also make requests as two callers
   with overlapping item IDs and verify each sees its own values.

The [offline example](../tests/test_page_reads.py) compares 1 and 200 rows
with the same in-memory database. The helper hides two reads per row. The
fix takes three reads at either size and reads fresh data on the next request.

## 1. Database access (usually the biggest cost)

| Signal | Why it is slow | Fix |
|---|---|---|
| A query inside a loop (N+1) | One round trip, one parse and, for writes, one disk sync per turn | Read with one `WHERE id IN (...)` or a join. Write inside one transaction |
| Many single writes with no transaction | Each write is its own commit. With a full sync setting, each commit waits for the disk | Wrap the batch in a transaction. Measure with `synchronous` left as it is: do not weaken durability to win time |
| `SELECT *` | Reads and sends columns that no one uses | Name the columns |
| `WHERE` or `ORDER BY` on a column with no index | Full table scan | Add an index that matches the filter and the sort. Check the plan shows `SEARCH ... USING INDEX` |
| A function or cast on the indexed column (`WHERE lower(name) = ?`) | The index cannot be used | Store the lower-case value, or index the expression |
| `LIKE '%text'` | A leading wildcard cannot use a B-tree index | A full-text index. For a prefix search, read the plan: in SQLite, `LIKE 'ab%'` uses an index only with `COLLATE NOCASE` on the column. `GLOB 'ab*'` or a range (`>= ? AND < ?`) uses a normal index |
| Lazy-loaded relations in an ORM (`order.customer` in a loop) | A hidden query per row, with no `for` and no `await` in sight | Load the relation up front: `select_related` or `prefetch_related` (Django), `selectinload` or `joinedload` (SQLAlchemy), `include` (Prisma, Sequelize) |
| A very long `IN (...)` list | Engines cap the number of bound parameters | Chunk the list, or join on a temporary table |
| No `LIMIT` on a list that can grow | Memory and time grow with the table | Page with a keyset (`WHERE id > ? ORDER BY id LIMIT n`). Offset paging gets slower on later pages |
| A statement compiled on each call | Parse cost on a hot path | Prepare once, reuse the statement |
| Counting rows with `SELECT *` then `.length` | Reads every row | `SELECT COUNT(*)`, or keep a counter if it is hot |
| A new connection per request | Set-up cost | Reuse one connection, or a pool |

Always read the plan after you add an index. An index that the planner does
not use is only a cost on every write.

## 2. Algorithms and data structures

| Signal | Fix |
|---|---|
| `find`, `includes`, `indexOf` or `filter` inside a loop over another list | Build a `Map` or `Set` once, outside the loop. O(n x m) becomes O(n + m) |
| `reduce` that copies the accumulator (`{ ...acc, x }`) | Mutate the accumulator, or push to one array. Copying makes it O(n squared) |
| Sorting inside a loop, or sorting to find a minimum | Sort once. For one extreme value, use one pass |
| `JSON.parse(JSON.stringify(x))` to copy | Do not copy, or copy only the part that changes. `structuredClone` keeps types (dates, Map) but is not always faster: measure |
| String building with `+=` in a long loop (some runtimes) | Collect in an array, join once |
| The same pure computation repeated with the same input | Compute once and keep it in a local variable. Cache only if it crosses calls (see caching.md) |
| Regex that can back-track without limit | Anchor it, remove nested quantifiers, cap input length |

Only act when the list can be large. A loop over 5 items is fine.

## 3. I/O and concurrency

| Signal | Fix |
|---|---|
| A sync file or process call on a request path (`readFileSync`, `execSync`) | Use the async form. Sync calls are fine at start-up and in a script |
| `await` in a loop for independent calls | Run them together with `Promise.all`, with a **limit** on how many run at once (for example 5 to 10). An unlimited fan-out can overload the target or the process |
| A blocking call inside `async def` (`requests.get`, `time.sleep`) | It stops the whole event loop | Use an async client, or `asyncio.to_thread` |
| Sync hash or compress on a Node request path (`pbkdf2Sync`, `bcrypt.hashSync`, `gzipSync`) | It blocks every other request for the length of the call | Use the async form |
| A network call with no timeout | Always set one. A call that hangs holds a request, a socket and memory. Also an A10 issue (owasp.md) |
| Reading a whole large file or response to use a part | Stream it. Read a range |
| Many small requests to the same host | Batch them, or reuse the connection (keep-alive) |
| No compression on large text responses | Turn on gzip or brotli at the server or proxy |
| Work done in the request that the caller does not wait for | Move it to a background job. Keep the job idempotent |

## 4. Memory

| Signal | Fix |
|---|---|
| A module-level `Map`, `Set`, array or object that only grows | Add a bound and an expiry (LRU). See caching.md |
| `setInterval` with no `clearInterval` | Keep the handle. Clear it on shutdown. Call `unref()` so the timer does not keep the process alive |
| An event listener added on each call and never removed | Add once, or remove in a cleanup step |
| A large array copied with spread (`[...a, ...b]`) in a hot loop | `push`, or `concat` once |
| Whole result sets held in memory | Iterate with a cursor or a stream |
| A cache on a method (`@lru_cache` on `self`) | It keeps the object alive. Cache a plain function |

Prove a leak with two heap snapshots, or the memory after N runs of the same
work. If memory grows with N, it is a leak. If it stays flat, it is not.

## 5. Front end and bundles

| Signal | Fix |
|---|---|
| A large dependency for one small function | Use a native function, or a smaller package |
| One big bundle | Split by route. Load heavy code on demand (`import()`) |
| Unoptimised images | Modern formats, right size, `loading="lazy"` below the fold |
| A long list that renders all rows | Virtualise it |
| Work on every render that does not depend on the changed state | Memoise it, or move it out of the render path |
| Scripts or fonts that block the first paint | `defer` scripts. Preload only the fonts that the first view needs |
| A chain of requests where each waits for the last (a waterfall) | Start independent requests together. Fetch on the server, or in a loader, before render |
| Third-party scripts (tags, chat, analytics) | Load late, or remove. Each one costs main-thread time you do not control |
| Poor Core Web Vitals | Measure LCP (largest paint), INP (input delay) and CLS (layout shift) in Lighthouse or field data. Fix the worst one first |

Measure with the bundle analyser of the build tool and with Lighthouse. Report
size in kilobytes after gzip.

## 6. Start-up time

A tool that people start often (a CLI, a desktop app) pays for start-up
every time.

- Time the start with `hyperfine`.
- Load heavy modules on first use, not at import.
- Do no network call and no full-table read before the first screen.
- A split of one file into many must not make start-up slower. Measure it.

## 7. When not to optimise

- The code is not on a hot path, and no one has measured a problem.
- The fix makes the code much harder to read for a gain under about 10%.
- The gain is real but not noticed by any user or any bill.
- The area is about to be replaced.

Say so in the report, under "Dropped".
