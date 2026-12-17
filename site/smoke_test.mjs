// Smoke test for the built site: run the in-browser backend under Node.
//   node site/smoke_test.mjs _site examples/drone_health.xml
// Uses the same Python glue as studio/browser.js (extracted from that file).
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

const [site, dialectXml] = process.argv.slice(2);
const studio = resolve(site, "studio");
const { loadPyodide } = await import(pathToFileURL(resolve(studio, "pyodide/pyodide.mjs")).href);
const py = await loadPyodide({ indexURL: resolve(studio, "pyodide") + "/" });
py.unpackArchive(new Uint8Array(readFileSync(resolve(studio, "mavforge-py.zip"))), "zip", { extractDir: "/mf" });
const glue = readFileSync(resolve(studio, "browser.js"), "utf8").match(/const PY = `([\s\S]*?)`;/)[1];
py.runPython(glue);
const call = py.globals.get("mavforge_call");

function api(method, name, body, query = {}) {
  const proxy = call(method, name, JSON.stringify(query), body === undefined ? "" : JSON.stringify(body));
  const [status, type, data] = proxy.toJs();
  proxy.destroy();
  return { status, type, data: Buffer.from(data) };
}
const json = (r) => JSON.parse(r.data.toString());
function check(cond, msg) { if (!cond) { console.error("FAIL:", msg); process.exit(1); } console.log("ok:", msg); }

const meta = json(api("GET", "meta"));
check(meta.definitions_available && meta.definition_files.includes("common.xml"), "upstream definitions bundled");
check(meta.languages.includes("C") && meta.units.length > 10, "languages and units available");

const dialect = json(api("POST", "import", { xml: readFileSync(dialectXml, "utf8"), name: "drone_health" })).dialect;
const v = json(api("POST", "validate", { dialect }));
check(v.summary.error === 0, `validates (${JSON.stringify(v.summary)})`);

const clash = structuredClone(dialect); clash.messages[0].id = 0;
check(json(api("POST", "validate", { dialect: clash })).diagnostics.some((d) => d.code === "MSG_ID_CONFLICT"),
  "detects an id conflict with common.xml");

const sim = json(api("POST", "simulate", { dialect, message: dialect.messages[0].name, values: {} }));
check(sim.hex.startsWith("FD") && sim.decoded.crc_ok !== false, "encodes a MAVLink 2 frame");

const gen = api("POST", "generate", { dialect, languages: ["C", "Python"] });
check(gen.status === 200 && gen.type === "application/zip", `generates a bundle (${gen.data.length} bytes)`);
const names = gen.data.toString("latin1");
for (const f of ["generated/python/drone_health.py", "integrations/ardupilot/setup_ardupilot.sh",
  "integrations/missionplanner/MavforgeDroneHealthPlugin.cs", "generated/c/drone_health/mavlink.h",
  "integrations/wireshark/drone_health.lua", "integrations/mavsdk/drone_health_client.hpp"]) {
  check(names.includes(f), `bundle contains ${f}`);
}
check(api("POST", "simulate", { dialect, message: "NOPE" }).status === 404, "errors map to HTTP status codes");

// Inspect a log in the browser: a .tlog of the simulated frame, then one sent with another CRC_EXTRA.
function tlog(hex, n) {
  const fr = Buffer.from(hex.replace(/\s+/g, ""), "hex");
  const parts = [];
  for (let i = 0; i < n; i++) {
    const ts = Buffer.alloc(8); ts.writeBigUInt64BE(1_700_000_000_000_000n + BigInt(i) * 100_000n);
    parts.push(ts, fr);
  }
  return Buffer.concat(parts).toString("base64");
}
const ins = json(api("POST", "inspect", { dialect, filename: "t.tlog", log: tlog(sim.hex, 10) }));
check(ins.kind === "tlog" && ins.frames === 10 && ins.findings.length === 0, "inspects a .tlog with no problems");
const bad = Buffer.from(sim.hex.replace(/\s+/g, ""), "hex"); bad[bad.length - 1] ^= 0xff;
const insBad = json(api("POST", "inspect", { dialect, filename: "t.tlog", log: tlog(bad.toString("hex"), 10) }));
check(insBad.messages[0].status !== "ok" && insBad.findings.length > 0, "explains frames that would be dropped");
const demo = json(api("POST", "inspect_demo", {}));
check(demo.messages.some((m) => m.name === "DRONE_HEALTH" && m.status === "crc-mismatch"), "demo log shows a definition mismatch");
