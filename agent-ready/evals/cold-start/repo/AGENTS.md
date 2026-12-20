# Work Queue

Run the local checks with `python3 -B -m unittest discover -s checks`. Render a
sample page with `python3 -B app.py error`.

Use the [feature map](docs/feature-map.md) to look up the owning module. The
optional `queue-browser` skill takes a screenshot of the page. `page-snapshot`
prints the local HTML using `python3 -B app.py error`. The optional
`remote-watch` service shows whether the shared runner is connected.

History and CI logs are unavailable in this exercise. Report the one recurring
mistake the user supplied. Keep Phase 1 read-only.
