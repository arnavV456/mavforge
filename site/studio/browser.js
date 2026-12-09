// MAVForge studio backend running in the browser.
//
// Loads Pyodide (CPython compiled to WebAssembly), unpacks the mavforge
// package, pymavlink's generator and the upstream MAVLink definitions, and
// answers the studio's /api/* calls by running mavforge.api.dispatch locally.
// Nothing is uploaded: the project never leaves this page.
(function () {
  const BASE = new URL(".", document.currentScript.src);
  const PY = `
import json, sys
sys.path.insert(0, "/mf/lib")
from mavforge.api import ApiError, Raw, dispatch
from mavforge.registry import Registry

_registry = Registry("/mf/definitions")

def mavforge_call(method, name, query_json, body_json):
    try:
        body = json.loads(body_json) if body_json else None
        out = dispatch(_registry, method, name, json.loads(query_json), body)
    except ApiError as e:
        return [e.status, "application/json", json.dumps({"detail": e.detail}).encode()]
    except Exception as e:  # report instead of breaking the page
        import traceback
        traceback.print_exc()
        return [500, "application/json", json.dumps({"detail": f"{type(e).__name__}: {e}"}).encode()]
    if isinstance(out, Raw):
        data = out.content.encode() if isinstance(out.content, str) else out.content
        return [200, out.media_type, data]
    return [200, "application/json", json.dumps(out).encode()]
`;

  async function start() {
    const pyodide = await loadPyodide({ indexURL: new URL("pyodide/", BASE).href });
    const res = await fetch(new URL("mavforge-py.zip", BASE));
    if (!res.ok) throw new Error(`could not load mavforge-py.zip (${res.status})`);
    pyodide.unpackArchive(await res.arrayBuffer(), "zip", { extractDir: "/mf" });
    pyodide.runPython(PY);
    return pyodide.globals.get("mavforge_call");
  }

  const ready = start();

  window.mavforgeBackend = {
    ready,
    async fetch(path, body) {
      const call = await ready;
      const url = new URL(path, location.origin);
      const name = url.pathname.replace(/^\/api\//, "");
      const method = body === undefined ? "GET" : "POST";
      const proxy = call(method, name, JSON.stringify(Object.fromEntries(url.searchParams)),
        body === undefined ? "" : JSON.stringify(body));
      const [status, type, data] = proxy.toJs();
      proxy.destroy();
      return new Response(data, { status, headers: { "Content-Type": type } });
    },
  };
})();
