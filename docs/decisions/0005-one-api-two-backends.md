# 0005. One API, served by FastAPI or run in the browser

Date: 2026-12-09 · Status: accepted

**Context.** The studio should work with nothing installed (to try it) and locally (for
private dialects). Two backends that are written separately drift apart.

**Decision.** `api.py` holds every studio endpoint as a plain function in one `ROUTES`
table, called through `dispatch`. `server.py` is a thin FastAPI wrapper. The website's
studio runs the same `dispatch` under Pyodide (`site/studio/browser.js`). The browser
keeps the project and posts it with every call; neither backend stores anything.

**Consequences.** A new studio feature is one function in `api.py` and one route. It must
run under Pyodide: no threads, no subprocess (mavgen runs in-process), no network.
Projects in the browser studio never leave the page, which the site states.
