/* MAVForge studio: the browser holds the project; the server validates and generates. */
"use strict";

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const PALETTE = ["#2f6fde", "#1d9a6c", "#d9822b", "#b5446e", "#7a5cd6", "#2a9bb5", "#c0392b", "#6b8e23", "#8e6c3a", "#d4559a", "#3d7a99", "#9a7d0a"];
const STORE_KEY = "mavforge.project.v1";

const EXAMPLE = {
  name: "drone_health", includes: ["common.xml"], version: 3, dialect: 0,
  enums: [{
    name: "HEALTH_STATE", description: "Overall health classification.", bitmask: false,
    entries: [
      { name: "HEALTH_STATE_OK", value: 0, description: "All subsystems nominal." },
      { name: "HEALTH_STATE_DEGRADED", value: 1, description: "One or more subsystems degraded." },
      { name: "HEALTH_STATE_CRITICAL", value: 2, description: "Land as soon as possible." },
    ],
  }],
  messages: [{
    id: 43100, name: "DRONE_HEALTH", description: "Onboard health summary from the companion computer.",
    fields: [
      { name: "cpu_load", type: "uint8_t", units: "%", description: "Companion CPU load." },
      { name: "battery_health", type: "float", units: "%", description: "Estimated battery state of health." },
      { name: "motor_temp", type: "float", units: "degC", description: "Hottest motor temperature." },
      { name: "vibration", type: "float", units: "m/s/s", description: "Vibration level (RMS acceleration)." },
      { name: "state", type: "uint8_t", enum: "HEALTH_STATE", description: "Overall health state." },
      { name: "note", type: "char[16]", description: "Free-text status note." },
      { name: "flight_count", type: "uint16_t", extension: true, description: "Number of flights on this airframe." },
    ],
  }],
};

const state = {
  project: null,
  sel: { kind: "message", index: 0 },
  meta: { types: [], units: [], languages: [], definition_files: [] },
  includedEnums: [],
  validation: null,
  seq: 0,
  simValues: {},
  mergeFiles: [],
};

/* ---------- helpers ---------- */

async function api(path, body, raw = false) {
  // The hosted studio runs the Python backend in the page (Pyodide); locally it is `mavforge serve`.
  const res = window.mavforgeBackend
    ? await window.mavforgeBackend.fetch(path, body)
    : await fetch(path, body === undefined ? {} : {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
  if (!res.ok) {
    let msg = res.statusText;
    try { const j = await res.json(); msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail); } catch (_) { /* not json */ }
    throw new Error(msg);
  }
  return raw ? res : res.json();
}

function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className = v;
    else if (k === "value") el.value = v;
    else if (k === "checked") el.checked = !!v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat()) if (c !== null && c !== undefined && c !== false) el.append(c.nodeType ? c : document.createTextNode(String(c)));
  return el;
}

function download(name, data, type) {
  const blob = data instanceof Blob ? data : new Blob([data], { type });
  const a = h("a", { href: URL.createObjectURL(blob), download: name });
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}

function debounce(fn, ms) { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; }

function splitType(t) {
  const m = /^\s*([A-Za-z0-9_]+)\s*(?:\[\s*(\d+)\s*\])?\s*$/.exec(t || "");
  return m ? { base: m[1], len: m[2] ? parseInt(m[2], 10) : "" } : { base: t, len: "" };
}
const joinType = (base, len) => (len ? `${base}[${len}]` : base);

function save() { localStorage.setItem(STORE_KEY, JSON.stringify(state.project)); }

function normalizeExtensions(msg) {
  let ext = false;
  for (const f of msg.fields) { ext = ext || !!f.extension; f.extension = ext; }
}

function changed({ sidebar = false, editor = false } = {}) {
  save();
  if (sidebar) renderSidebar();
  if (editor) renderEditor();
  validateSoon();
}

/* ---------- top bar ---------- */

function renderTop() {
  const p = state.project;
  $("#dialect-name").value = p.name;
  $("#dialect-version").value = p.version ?? "";
  const sel = $("#dialect-include");
  sel.replaceChildren(h("option", { value: "" }, "(none)"),
    ...state.meta.definition_files.map((f) => h("option", { value: f }, f)));
  const cur = p.includes[0] || "";
  if (cur && !state.meta.definition_files.includes(cur)) sel.append(h("option", { value: cur }, cur));
  sel.value = cur;
}

async function loadIncludedEnums() {
  try { state.includedEnums = await api(`/api/enums?includes=${encodeURIComponent(state.project.includes.join(","))}`); }
  catch (_) { state.includedEnums = []; }
  renderDatalists();
}

function renderDatalists() {
  let dl = $("#dl-units");
  if (!dl) { dl = h("datalist", { id: "dl-units" }); document.body.append(dl); }
  dl.replaceChildren(...state.meta.units.map((u) => h("option", { value: u })));
  let de = $("#dl-enums");
  if (!de) { de = h("datalist", { id: "dl-enums" }); document.body.append(de); }
  const names = [...new Set([...state.project.enums.map((e) => e.name), ...state.includedEnums])];
  de.replaceChildren(...names.map((n) => h("option", { value: n })));
}

/* ---------- sidebar ---------- */

function diagFor(path) {
  const v = state.validation;
  if (!v) return null;
  const hits = v.diagnostics.filter((d) => d.path === path || d.path.startsWith(path + "."));
  if (hits.some((d) => d.severity === "error")) return "error";
  if (hits.some((d) => d.severity === "warning")) return "warning";
  return null;
}

function renderSidebar() {
  const p = state.project;
  $("#message-list").replaceChildren(...p.messages.map((m, i) => {
    const sev = diagFor(`messages[${i}]`);
    return h("li", {
      class: state.sel.kind === "message" && state.sel.index === i ? "active" : "",
      onclick: () => select("message", i),
    }, h("span", { class: "name" }, m.name || "(unnamed)"),
    h("span", { class: "meta" }, sev ? h("span", { class: `dot ${sev}` }) : null, String(m.id)));
  }));
  $("#enum-list").replaceChildren(...p.enums.map((e, i) => {
    const sev = diagFor(`enums[${i}]`);
    return h("li", {
      class: state.sel.kind === "enum" && state.sel.index === i ? "active" : "",
      onclick: () => select("enum", i),
    }, h("span", { class: "name" }, e.name || "(unnamed)"),
    h("span", { class: "meta" }, sev ? h("span", { class: `dot ${sev}` }) : null, String(e.entries.length)));
  }));
  if (!p.messages.length) $("#message-list").append(h("li", { class: "muted" }, "No messages yet"));
}

function select(kind, index) {
  state.sel = { kind, index };
  renderSidebar();
  renderEditor();
  if (kind === "message") { $("#sim-message").value = state.project.messages[index]?.name || ""; renderSimForm(); }
}

/* ---------- editors ---------- */

function renderEditor() {
  const ed = $("#editor");
  const { kind, index } = state.sel;
  const p = state.project;
  if (kind === "message" && p.messages[index]) ed.replaceChildren(...messageEditor(p.messages[index], index));
  else if (kind === "enum" && p.enums[index]) ed.replaceChildren(...enumEditor(p.enums[index], index));
  else ed.replaceChildren(h("div", { class: "empty" }, "Create a message to get started."));
  applyRowMarks();
  renderWire();
}

function messageEditor(m, mi) {
  const head = h("div", { class: "card" },
    h("div", { class: "grid2" },
      h("label", { class: "field-label" }, "Message name",
        h("input", { class: "mono", value: m.name, spellcheck: "false", "data-focus": "msg-name",
          oninput: (e) => { m.name = e.target.value.toUpperCase().replace(/\s+/g, "_"); e.target.value = m.name; changed({ sidebar: true }); refreshSimList(); } })),
      h("label", { class: "field-label" }, "Message ID",
        h("div", { class: "id-row" },
          h("input", { type: "number", min: 0, max: 16777215, value: m.id, id: "msg-id",
            oninput: (e) => { m.id = parseInt(e.target.value || "0", 10); changed({ sidebar: true }); } }),
          h("button", { class: "small ghost", title: "Pick an unused id", onclick: () => {
            const s = state.validation?.suggested_ids?.[0];
            if (s !== undefined) { m.id = s; $("#msg-id").value = s; changed({ sidebar: true }); }
          } }, "Suggest")))),
    h("label", { class: "field-label", style: "margin-top:.7rem" }, "Description",
      h("textarea", { rows: 2, value: m.description || "", oninput: (e) => { m.description = e.target.value; changed(); } })),
    h("div", { class: "row" },
      h("button", { class: "small ghost danger", onclick: () => {
        if (!confirm(`Delete ${m.name}?`)) return;
        state.project.messages.splice(mi, 1);
        state.sel = { kind: "message", index: Math.max(0, mi - 1) };
        changed({ sidebar: true, editor: true }); refreshSimList();
      } }, "Delete message"),
      h("button", { class: "small ghost", onclick: () => {
        const copy = JSON.parse(JSON.stringify(m));
        copy.name = m.name + "_COPY"; copy.id = state.validation?.suggested_ids?.[0] ?? m.id + 1;
        state.project.messages.push(copy);
        select("message", state.project.messages.length - 1); changed({ sidebar: true }); refreshSimList();
      } }, "Duplicate")));

  const rows = [];
  m.fields.forEach((f, fi) => {
    if (f.extension && (fi === 0 || !m.fields[fi - 1].extension)) {
      rows.push(h("tr", { class: "ext-divider" }, h("td", { colspan: 7 },
        "Extensions: sent only over MAVLink 2 and excluded from CRC_EXTRA, so adding them keeps old peers compatible")));
    }
    rows.push(fieldRow(m, f, fi, mi));
  });

  const fieldsCard = h("div", { class: "card" },
    h("h3", {}, "Fields"),
    h("table", { class: "fields" },
      h("colgroup", {}, ...["19%", "100px", "54px", "76px", "15%", "auto", "100px"].map((w) => h("col", { style: `width:${w}` }))),
      h("thead", {}, h("tr", {}, ...["Name", "Type", "Array", "Units", "Enum", "Description", ""].map((t) => h("th", {}, t)))),
      h("tbody", {}, rows)),
    h("div", { class: "row" },
      h("button", { class: "small", onclick: () => addField(m, false) }, "+ Field"),
      h("button", { class: "small ghost", onclick: () => addField(m, true) }, "+ Extension field")));

  const wire = h("div", { class: "card" }, h("h3", {}, "Wire format"), h("div", { id: "wire" }));
  return [head, fieldsCard, wire];
}

function addField(m, ext) {
  let n = m.fields.length + 1, name = `field_${n}`;
  while (m.fields.some((f) => f.name === name)) name = `field_${++n}`;
  const f = { name, type: "float", description: "", extension: ext };
  if (ext) m.fields.push(f);
  else {
    const firstExt = m.fields.findIndex((x) => x.extension);
    m.fields.splice(firstExt === -1 ? m.fields.length : firstExt, 0, f);
  }
  changed({ editor: true });
  const idx = m.fields.indexOf(f);
  const input = $(`tr[data-field="${idx}"] input`);
  if (input) { input.focus(); input.select(); }
}

function fieldRow(m, f, fi, mi) {
  const t = splitType(f.type);
  const set = (key) => (e) => { f[key] = e.target.value || null; changed(); };
  const updateType = (row) => {
    const base = $("select", row).value, len = $(".arr", row).value;
    f.type = joinType(base, len ? parseInt(len, 10) : "");
    changed();
  };
  const typeSel = h("select", { "aria-label": "type" },
    ...state.meta.types.map((ty) => h("option", { value: ty }, ty)));
  if (!state.meta.types.includes(t.base)) typeSel.append(h("option", { value: t.base }, t.base));
  typeSel.value = t.base;
  const row = h("tr", { "data-field": fi, "data-path": `messages[${mi}].fields[${fi}]` },
    h("td", {}, h("input", { class: "mono", value: f.name, spellcheck: "false", "aria-label": "field name",
      oninput: (e) => { f.name = e.target.value; changed(); } })),
    h("td", {}, typeSel),
    h("td", {}, h("input", { class: "arr", type: "number", min: 1, max: 255, value: t.len, placeholder: "–", "aria-label": "array length" })),
    h("td", {}, h("input", { value: f.units || "", list: "dl-units", "aria-label": "units", oninput: set("units") })),
    h("td", {}, h("input", { class: "mono", value: f.enum || "", list: "dl-enums", "aria-label": "enum", oninput: set("enum") })),
    h("td", {}, h("input", { value: f.description || "", "aria-label": "description", oninput: (e) => { f.description = e.target.value; changed(); } })),
    h("td", { style: "white-space:nowrap" },
      h("button", { class: "icon", title: "Move up", onclick: () => moveField(m, fi, -1) }, "↑"),
      h("button", { class: "icon", title: "Move down", onclick: () => moveField(m, fi, 1) }, "↓"),
      h("button", { class: "icon", title: f.extension ? "Make a base field" : "Make an extension field", onclick: () => toggleExt(m, fi) }, f.extension ? "base" : "ext"),
      h("button", { class: "icon danger", title: "Remove field", onclick: () => { m.fields.splice(fi, 1); changed({ editor: true }); } }, "✕")));
  typeSel.addEventListener("change", () => updateType(row));
  $(".arr", row).addEventListener("input", () => updateType(row));
  return row;
}

function moveField(m, fi, d) {
  const j = fi + d;
  if (j < 0 || j >= m.fields.length || m.fields[j].extension !== m.fields[fi].extension) return;
  [m.fields[fi], m.fields[j]] = [m.fields[j], m.fields[fi]];
  changed({ editor: true });
}

function toggleExt(m, fi) {
  const [f] = m.fields.splice(fi, 1);
  if (f.extension) {
    f.extension = false;
    const firstExt = m.fields.findIndex((x) => x.extension);
    m.fields.splice(firstExt === -1 ? m.fields.length : firstExt, 0, f);
  } else {
    f.extension = true;
    m.fields.push(f);
  }
  normalizeExtensions(m);
  changed({ editor: true });
}

/* ---------- MAV_CMD designer ---------- */

const CMD_FLAGS = [
  ["hasLocation", "Has a location (params 5, 6, 7)"],
  ["isDestination", "Is a destination"],
  ["mission", "Usable in a mission"],
  ["command", "Usable as a command"],
];
const PARAM_KEYS = [["label", "Label"], ["units", "Units"], ["enum", "Enum"], ["minValue", "Min"],
  ["maxValue", "Max"], ["default", "Default"], ["description", "Description"]];

function commandDesigner(en, ei, i) {
  en.params = en.params || [];
  en.extra = en.extra || {};
  const param = (idx) => en.params.find((p) => String(p.index) === String(idx));
  const setParam = (idx, key, value) => {
    let p = param(idx);
    if (!p) { p = { index: String(idx), description: "" }; en.params.push(p); }
    if (value === "" && key !== "description") delete p[key]; else p[key] = value;
    const used = Object.entries(p).some(([k, v]) => k !== "index" && v !== "");
    if (!used) en.params.splice(en.params.indexOf(p), 1);
    en.params.sort((a, b) => parseInt(a.index, 10) - parseInt(b.index, 10));
    changed();
  };
  const rows = [1, 2, 3, 4, 5, 6, 7].map((idx) => h("tr", {},
    h("td", { class: "mono muted" }, `param${idx}`),
    ...PARAM_KEYS.map(([k, label]) => h("td", {}, h("input", {
      value: param(idx)?.[k] ?? "", "aria-label": `param${idx} ${label}`,
      class: ["units", "enum", "label"].includes(k) ? "mono" : "", list: k === "units" ? "dl-units" : k === "enum" ? "dl-enums" : null,
      oninput: (ev) => setParam(idx, k, ev.target.value),
    })))));
  const out = h("pre", { class: "code small-code", hidden: true });
  const err = h("div", { class: "error-box", hidden: true });
  return h("tr", { class: "cmd-designer" }, h("td", { colspan: 4 },
    h("div", { class: "cmd-flags" }, ...CMD_FLAGS.map(([k, label]) => h("label", {},
      h("input", { type: "checkbox", checked: en.extra[k] === "true", onchange: (ev) => {
        if (ev.target.checked) en.extra[k] = "true"; else delete en.extra[k];
        changed();
      } }), label))),
    h("table", { class: "fields params" },
      h("colgroup", {}, h("col", { style: "width:3.6rem" }), ...PARAM_KEYS.map(([k]) => h("col", { style: k === "description" ? "width:26%" : k === "label" ? "width:15%" : "" }))),
      h("thead", {}, h("tr", {}, h("th", {}, ""), ...PARAM_KEYS.map(([, label]) => h("th", {}, label)))),
      h("tbody", {}, rows)),
    h("div", { class: "row" },
      h("button", { class: "small ghost", onclick: async () => {
        err.hidden = true;
        try {
          const r = await api("/api/command", { dialect: state.project, command: en.name, params: {} });
          out.textContent = `${r.message} ${r.command} (${r.value}), parameters at their defaults:\n${r.hex}`;
          out.hidden = false;
        } catch (e) { err.textContent = e.message; err.hidden = false; out.hidden = true; }
      } }, "Encode as COMMAND_LONG"),
      h("span", { class: "muted" }, "Leave a parameter empty if the command does not use it.")),
    err, out));
}

function enumEditor(e, ei) {
  const isCmd = e.name === "MAV_CMD";
  state.cmdOpen = state.cmdOpen || new Set();
  const rows = e.entries.flatMap((en, i) => [h("tr", { "data-path": `enums[${ei}].entries[${i}]` },
    h("td", {}, h("input", { type: "number", min: 0, value: en.value ?? "", placeholder: "auto",
      oninput: (ev) => { en.value = ev.target.value === "" ? null : parseInt(ev.target.value, 10); changed(); } })),
    h("td", {}, h("input", { class: "mono", value: en.name, spellcheck: "false",
      oninput: (ev) => { en.name = ev.target.value.toUpperCase(); ev.target.value = en.name; changed(); } })),
    h("td", {}, h("input", { value: en.description || "", oninput: (ev) => { en.description = ev.target.value; changed(); } })),
    h("td", {}, isCmd ? h("button", { class: "icon", title: "Parameters", "aria-expanded": String(state.cmdOpen.has(`${ei}:${i}`)),
      onclick: () => { const k = `${ei}:${i}`; state.cmdOpen.has(k) ? state.cmdOpen.delete(k) : state.cmdOpen.add(k); renderEditor(); } },
    state.cmdOpen.has(`${ei}:${i}`) ? "▾" : "▸") : null,
    h("button", { class: "icon danger", onclick: () => { e.entries.splice(i, 1); changed({ editor: true }); } }, "✕"))),
  isCmd && state.cmdOpen.has(`${ei}:${i}`) ? commandDesigner(en, ei, i) : null]);
  return [
    h("div", { class: "card" },
      h("div", { class: "grid2" },
        h("label", { class: "field-label" }, "Enum name",
          h("input", { class: "mono", value: e.name, spellcheck: "false",
            oninput: (ev) => { e.name = ev.target.value.toUpperCase().replace(/\s+/g, "_"); ev.target.value = e.name; changed({ sidebar: true }); renderDatalists(); } })),
        h("label", { class: "field-label" }, "Kind",
          h("label", { class: "inline", style: "margin-top:.4rem" }, h("input", { type: "checkbox", checked: e.bitmask,
            onchange: (ev) => { e.bitmask = ev.target.checked; changed(); } }), "Bitmask"))),
      h("label", { class: "field-label", style: "margin-top:.7rem" }, "Description",
        h("textarea", { rows: 2, value: e.description || "", oninput: (ev) => { e.description = ev.target.value; changed(); } })),
      h("div", { class: "row" }, h("button", { class: "small ghost danger", onclick: () => {
        if (!confirm(`Delete ${e.name}?`)) return;
        state.project.enums.splice(ei, 1);
        state.sel = state.project.enums.length ? { kind: "enum", index: Math.max(0, ei - 1) } : { kind: "message", index: 0 };
        changed({ sidebar: true, editor: true }); renderDatalists();
      } }, "Delete enum"))),
    h("div", { class: "card" }, h("h3", {}, "Entries"),
      h("table", { class: "fields" },
        h("colgroup", {}, ...["90px", "40%", "auto", isCmd ? "72px" : "40px"].map((w) => h("col", { style: `width:${w}` }))),
      h("thead", {}, h("tr", {}, ...["Value", "Name", "Description", ""].map((t) => h("th", {}, t)))),
        h("tbody", {}, rows)),
      isCmd ? h("p", { class: "muted" }, "Commands: open ▸ on an entry to define its parameters (param1 to param7) and flags.") : null,
      h("div", { class: "row" }, h("button", { class: "small", onclick: () => {
        const vals = e.entries.map((x) => x.value ?? 0);
        const max = vals.length ? Math.max(...vals) : -1;
        const value = e.bitmask ? (max <= 0 ? 1 : 2 ** Math.ceil(Math.log2(max + 1))) : max + 1;
        e.entries.push({ name: `${e.name}_`, value, description: "" });
        changed({ editor: true, sidebar: true });
      } }, "+ Entry"))),
  ];
}

/* ---------- wire view ---------- */

function renderWire() {
  const box = $("#wire");
  if (!box) return;
  const m = state.project.messages[state.sel.index];
  const info = state.validation?.messages?.[m?.name];
  if (!m || !info || !info.layout) { box.replaceChildren(h("p", { class: "muted" }, "Fix field types to see the wire layout.")); return; }
  const total = Math.max(1, info.payload_length);
  const color = (name) => PALETTE[m.fields.findIndex((f) => f.name === name) % PALETTE.length];
  box.replaceChildren(
    h("div", { class: "facts" },
      h("span", {}, "CRC_EXTRA ", h("b", {}, info.crc_extra)),
      h("span", {}, "Payload ", h("b", {}, `${info.base_payload_length}${info.payload_length !== info.base_payload_length ? "–" + info.payload_length : ""} B`), " / 255"),
      h("span", {}, "Frame (v2, unsigned) ", h("b", {}, `≤ ${info.payload_length + 12} B`)),
      m.id > 255 ? h("span", {}, h("b", {}, "MAVLink 2 only")) : h("span", {}, "v1 and v2")),
    h("div", { class: "wirebar" }, ...info.layout.map((s) => h("div", {
      class: s.extension ? "ext" : "", style: `flex:${s.size};background:${color(s.name)}`,
      title: `${s.name} (${s.type}) offset ${s.offset}, ${s.size} B${s.extension ? ", extension" : ""}`,
    }, s.size / total > 0.08 ? s.name : ""))),
    h("div", { class: "wire-scale" }, h("span", {}, "0"), h("span", {}, `${total} bytes`)),
    info.reordered ? h("p", { class: "muted" }, "Fields are reordered on the wire (largest types first). Generated pack()/send() functions keep your declaration order.") : null);
}

function applyRowMarks() {
  if (!state.validation) return;
  for (const row of $$("tr[data-path]")) {
    const sev = diagFor(row.dataset.path);
    row.classList.toggle("has-error", sev === "error");
    row.classList.toggle("has-warning", sev === "warning");
    const hits = state.validation.diagnostics.filter((d) => d.path === row.dataset.path && d.severity !== "info");
    row.title = hits.map((d) => d.message).join("\n");
  }
}

/* ---------- validation ---------- */

const validateSoon = debounce(runValidation, 250);

async function runValidation() {
  const my = ++state.seq;
  const body = { dialect: state.project };
  try {
    const [v, x] = await Promise.all([api("/api/validate", body), api("/api/xml", body)]);
    if (my !== state.seq) return;
    state.validation = v;
    renderStatus(); renderProblems(); renderSidebar(); applyRowMarks(); renderWire();
    $("#xml").innerHTML = highlightXml(x.xml);
  } catch (err) {
    if (my !== state.seq) return;
    $("#status").textContent = "server error"; $("#status").className = "status err";
    console.error(err);
  }
}

function renderStatus() {
  const s = state.validation.summary;
  const st = $("#status");
  if (s.error) { st.textContent = `${s.error} error${s.error > 1 ? "s" : ""}`; st.className = "status err"; }
  else if (s.warning) { st.textContent = `${s.warning} warning${s.warning > 1 ? "s" : ""}`; st.className = "status warn"; }
  else { st.textContent = "Valid"; st.className = "status ok"; }
  $("#tab-count").textContent = s.error + s.warning || "";
}

function renderProblems() {
  const list = $("#problems");
  const items = state.validation.diagnostics;
  if (!items.length) { list.replaceChildren(h("li", { class: "info" }, "No problems found.")); return; }
  list.replaceChildren(...items.map((d) => h("li", { class: d.severity, onclick: () => goTo(d.path) },
    h("div", {}, h("span", { class: "sev" }, d.severity), d.message),
    d.hint ? h("div", { class: "hint" }, d.hint) : null,
    h("div", { class: "code" }, d.code))));
}

function goTo(path) {
  const m = /^(messages|enums)\[(\d+)\](?:\.(fields|entries)\[(\d+)\])?/.exec(path || "");
  if (!m) return;
  select(m[1] === "messages" ? "message" : "enum", parseInt(m[2], 10));
  if (m[4] !== undefined) {
    const row = $(`tr[data-path="${path.split(" ")[0]}"]`) || $$("tr[data-path]")[parseInt(m[4], 10)];
    row?.querySelector("input")?.focus();
    row?.scrollIntoView({ block: "center" });
  }
}

function highlightXml(xml) {
  const esc = xml.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  return esc.replace(/(&lt;\/?)([\w:-]+)((?:\s+[\w:-]+="[^"]*")*)(\s*\/?&gt;)/g, (_, open, tag, attrs, close) =>
    `${open}<span class="xml-tag">${tag}</span>${attrs.replace(/([\w:-]+)=("[^"]*")/g, '<span class="xml-attr">$1</span>=<span class="xml-val">$2</span>')}${close}`);
}

/* ---------- link budget ---------- */

function budgetRows() {
  if (!state.budget) {
    state.budget = [...state.project.messages.slice(0, 3).map((m) => ({ message: m.name, rate_hz: 5 })),
      { message: "ATTITUDE", rate_hz: 10 }, { message: "GLOBAL_POSITION_INT", rate_hz: 5 }, { message: "HEARTBEAT", rate_hz: 1 }];
  }
  return state.budget;
}

function renderBudget() {
  let dl = $("#dl-messages");
  if (!dl) { dl = h("datalist", { id: "dl-messages" }); document.body.append(dl); }
  dl.replaceChildren(...state.project.messages.map((m) => h("option", { value: m.name })));
  const rows = budgetRows();
  $("#bud-rows").replaceChildren(...rows.map((r, i) => h("tr", {},
    h("td", {}, h("input", { class: "mono", value: r.message, list: "dl-messages", "aria-label": "message",
      oninput: (ev) => { r.message = ev.target.value.toUpperCase(); ev.target.value = r.message; } })),
    h("td", {}, h("input", { type: "number", min: 0, step: "any", value: r.rate_hz, class: "narrow", "aria-label": "rate in Hz",
      oninput: (ev) => { r.rate_hz = ev.target.value; } })),
    h("td", {}, h("button", { class: "icon danger", onclick: () => { rows.splice(i, 1); renderBudget(); } }, "✕")))));
}

async function runBudget() {
  const err = $("#bud-error"); err.hidden = true;
  const baud = $("#bud-baud").value;
  const body = { dialect: state.project, rates: budgetRows().filter((r) => r.message),
    efficiency: $("#bud-eff").value, headroom: $("#bud-head").value, signed: $("#bud-signed").checked };
  if (baud === "bps") body.bytes_per_sec = $("#bud-bps").value; else body.baud = baud;
  let r;
  try { r = await api("/api/budget", body); } catch (e) {
    err.textContent = e.message; err.hidden = false; $("#bud-out").replaceChildren(); return;
  }
  const pct = (100 * r.utilisation).toFixed(1);
  const keep = Math.round(100 * (1 - r.headroom));
  const verdict = r.verdict === "over"
    ? h("p", { class: "error-text" }, `Does not fit: ${pct}% of the link. Scale every rate by ${r.scale_to_fit.toFixed(2)} (or cut the largest streams) to use ${keep}%.`)
    : r.verdict === "tight"
      ? h("p", { class: "warn-text" }, `Fits, but uses ${pct}% of the link: little room for parameters, missions or retries.`)
      : h("p", { class: "ok-text" }, `Fits: ${pct}% of the link used.`);
  $("#bud-out").replaceChildren(
    h("p", { class: "muted" }, `${r.link}. Needed: ${r.total_bytes_per_s.toFixed(1)} of ${r.capacity_bytes_per_s.toFixed(0)} B/s.`),
    verdict,
    h("table", { class: "fields" },
      h("thead", {}, h("tr", {}, ...["Message", "Hz", "Frame", "B/s", "Share", "Max Hz"].map((t) => h("th", {}, t)))),
      h("tbody", {}, ...r.messages.map((m) => h("tr", {},
        h("td", { class: "mono" }, m.name), h("td", {}, String(m.rate_hz)), h("td", {}, `${m.frame_bytes} B`),
        h("td", {}, m.bytes_per_s.toFixed(1)), h("td", {}, `${(100 * m.share).toFixed(1)}%`),
        h("td", {}, m.max_rate_hz > 0 ? m.max_rate_hz.toFixed(1) : "-"))))),
    h("p", { class: "muted" }, `Max Hz: the fastest each message could go with the others unchanged, keeping ${Math.round(100 * r.headroom)}% headroom.`));
}

/* ---------- simulator ---------- */

function refreshSimList() {
  const sel = $("#sim-message");
  const cur = sel.value;
  sel.replaceChildren(...state.project.messages.map((m) => h("option", { value: m.name }, m.name)));
  if (state.project.messages.some((m) => m.name === cur)) sel.value = cur;
  renderSimForm();
}

function simMessage() { return state.project.messages.find((m) => m.name === $("#sim-message").value); }

function renderSimForm() {
  const m = simMessage();
  const box = $("#sim-fields");
  if (!m) { box.replaceChildren(h("span", { class: "muted" }, "No message selected.")); return; }
  const vals = state.simValues[m.name] || (state.simValues[m.name] = {});
  box.replaceChildren(...m.fields.flatMap((f) => {
    const t = splitType(f.type);
    const v = vals[f.name];
    const shown = Array.isArray(v) ? v.join(", ") : v ?? "";
    const ph = t.base === "char" ? "text" : t.len ? `${t.len} comma-separated values` : "0";
    return [
      h("label", { for: `sim-${f.name}` }, f.name, h("span", { class: "t" }, f.type + (f.extension ? " ext" : ""))),
      h("input", { id: `sim-${f.name}`, value: shown, placeholder: ph, oninput: (e) => {
        const s = e.target.value;
        vals[f.name] = t.len && t.base !== "char" ? s.split(",").map((x) => x.trim()).filter(Boolean).map(Number) : s;
      } }),
    ];
  }));
}

async function fillSample() {
  const m = simMessage(); if (!m) return;
  try {
    const r = await api("/api/sample", { dialect: state.project, message: m.name });
    state.simValues[m.name] = r.values; renderSimForm();
  } catch (e) { showSimError(e.message); }
}

function showSimError(msg) { const b = $("#sim-error"); b.hidden = !msg; b.textContent = msg || ""; }

async function encodeSim() {
  const m = simMessage(); if (!m) return;
  showSimError("");
  try {
    const r = await api("/api/simulate", {
      dialect: state.project, message: m.name, values: state.simValues[m.name] || {},
      version: parseInt($("#sim-version").value, 10), sysid: parseInt($("#sim-sysid").value || "0", 10),
      compid: parseInt($("#sim-compid").value || "0", 10), seq: parseInt($("#sim-seq").value || "0", 10),
    });
    renderFrame(m, r);
    $("#dec-hex").value = r.hex;
  } catch (e) { showSimError(e.message); $("#sim-out").replaceChildren(); }
}

function renderFrame(m, r) {
  const owner = new Array(r.bytes.length);
  for (const s of r.segments) for (let i = s.start; i < s.end; i++) owner[i] = s;
  const color = (s) => s.kind === "field" ? PALETTE[m.fields.findIndex((f) => f.name === s.label) % PALETTE.length] : null;
  const bytes = r.bytes.map((b, i) => {
    const s = owner[i];
    return h("span", { class: `byte ${s?.kind || ""}`, style: color(s) ? `background:${color(s)}` : null,
      title: `[${i}] ${s ? s.label : "?"} = 0x${b.toString(16).padStart(2, "0").toUpperCase()} (${b})` },
    b.toString(16).padStart(2, "0").toUpperCase());
  });
  const used = [...new Set(r.segments.filter((s) => s.kind === "field").map((s) => s.label))];
  const truncated = r.payload_full - r.payload_sent;
  const dec = r.decoded;
  $("#sim-out").replaceChildren(
    h("div", { class: "row" }, h("b", {}, `${r.bytes.length} bytes`), h("button", { class: "small ghost", onclick: () => navigator.clipboard.writeText(r.hex) }, "Copy hex")),
    h("div", { class: "bytes" }, bytes),
    h("div", { class: "legend" },
      h("span", {}, h("i", { style: "background:#5b6778" }), "header"),
      ...used.map((n) => h("span", {}, h("i", { style: `background:${PALETTE[m.fields.findIndex((f) => f.name === n) % PALETTE.length]}` }), n)),
      h("span", {}, h("i", { style: "background:#7b3fb4" }), "checksum")),
    h("dl", { class: "kv" },
      h("dt", {}, "CRC_EXTRA"), h("dd", {}, r.crc_extra),
      h("dt", {}, "Checksum"), h("dd", {}, `0x${r.crc.toString(16).toUpperCase().padStart(4, "0")}`),
      h("dt", {}, "Payload"), h("dd", {}, `${r.payload_sent} of ${r.payload_full} bytes` + (truncated > 0 ? ` (${truncated} trailing zero byte${truncated > 1 ? "s" : ""} truncated by MAVLink 2)` : "")),
      h("dt", {}, "Round trip"), h("dd", {}, dec.crc_ok ? h("span", { class: "okmark" }, "decoded, CRC OK") : h("span", { class: "badmark" }, "CRC mismatch"))),
    h("h3", {}, "Decoded"),
    h("pre", { class: "code small-code" }, JSON.stringify(dec.fields, null, 2)));
}

async function decodeHex() {
  const out = $("#dec-out");
  out.hidden = false;
  try { out.textContent = JSON.stringify(await api("/api/decode", { dialect: state.project, hex: $("#dec-hex").value }), null, 2); }
  catch (e) { out.textContent = "Error: " + e.message; }
}

/* ---------- docs / diff / merge / generate ---------- */

async function refreshDocs() {
  try {
    const res = await api("/api/docs?format=html", { dialect: state.project }, true);
    $("#docs-frame").srcdoc = await res.text();
  } catch (e) { $("#docs-frame").srcdoc = `<p style="font-family:sans-serif;color:#c62f2f">${e.message.replace(/</g, "&lt;")}</p>`; }
}

async function downloadDocs(fmt) {
  try {
    const res = await api(`/api/docs?format=${fmt}`, { dialect: state.project }, true);
    download(`${state.project.name}.${fmt}`, await res.blob());
  } catch (e) { alert(e.message); }
}

async function runDiff() {
  const out = $("#diff-out");
  const old = $("#diff-old").value.trim();
  if (!old) { out.replaceChildren(h("p", { class: "muted" }, "Paste or load the old XML first, or click “Use current as baseline”, edit, and compare.")); return; }
  try {
    const r = await api("/api/diff", { old_xml: old, new: state.project });
    const label = { breaking: "Breaking: old and new peers cannot talk", source: "Wire-compatible, but code using the generated API must change", compatible: "Compatible", docs: "Documentation-only changes", identical: "No changes" }[r.verdict];
    out.replaceChildren(h("div", { class: "verdict" }, label),
      ...r.changes.map((c) => h("div", { class: `change ${c.level}` }, h("b", {}, c.level), h("span", { class: "mono" }, c.subject), " ", c.detail)));
  } catch (e) { out.replaceChildren(h("div", { class: "error-box" }, e.message)); }
}

function renderMergeList() {
  $("#merge-list").replaceChildren(...state.mergeFiles.map((f, i) => h("li", {}, h("span", { class: "mono" }, f.name),
    h("button", { class: "icon danger", onclick: () => { state.mergeFiles.splice(i, 1); renderMergeList(); } }, "✕"))));
}

async function runMerge() {
  const out = $("#merge-out");
  if (state.mergeFiles.length < 1) { out.replaceChildren(h("p", { class: "muted" }, "Add at least one file.")); return; }
  try {
    const r = await api("/api/merge", { files: state.mergeFiles, name: "merged", expand_includes: $("#merge-expand").checked });
    out.replaceChildren(
      h("h3", {}, "Sources"),
      h("ul", { class: "plain" }, ...r.stats.map((s) => h("li", {}, h("span", { class: "mono" }, s.name), `${s.messages} messages, ${s.enums} enums`))),
      h("h3", {}, r.conflicts.length ? `${r.conflicts.length} conflict${r.conflicts.length > 1 ? "s" : ""}` : "No conflicts"),
      ...r.conflicts.map((c) => h("div", { class: `change ${c.severity === "error" ? "breaking" : "source"}` }, h("b", {}, c.kind.replace(/_/g, " ")), c.detail)),
      h("div", { class: "row" },
        h("button", { class: "small", onclick: () => { if (confirm("Replace the current project with the merged dialect?")) loadProject(r.dialect); } }, "Open merged in editor"),
        h("button", { class: "small ghost", onclick: () => download("merged.xml", r.xml, "application/xml") }, "Download merged XML")),
      h("p", { class: "muted" }, `Merged: ${r.dialect.messages.length} messages, ${r.dialect.enums.length} enums.`));
  } catch (e) { out.replaceChildren(h("div", { class: "error-box" }, e.message)); }
}

/* ---------- inspect a log ---------- */

const INS_LABELS = { ok: "ok", "crc-mismatch": "dropped: checksum (definition differs)",
  "not-included": "dropped: not in your includes", unknown: "dropped: unknown ID",
  corrupted: "damaged", trimmed: "dropped: trimmed after checksum" };

function b64(buf) {
  const bytes = new Uint8Array(buf);
  let s = "";
  for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(s);
}

async function runInspect(file) {
  await showInspect(file.name, async () =>
    api("/api/inspect", { dialect: state.project, filename: file.name, log: b64(await file.arrayBuffer()) }));
}

async function runInspectDemo() {
  await showInspect("demo.tlog", () => api("/api/inspect_demo", {}),
    "A made-up 20 s log, inspected with the example dialect (not this project): a companion computer "
    + "sends DRONE_HEALTH built from an older definition, in which the field 'vibration' was called 'vibe'.");
}

async function showInspect(name, call, note) {
  const err = $("#ins-error"); err.hidden = true;
  $("#ins-name").textContent = `${name}: reading…`;
  $("#ins-out").replaceChildren();
  let r;
  try {
    r = await call();
  } catch (e) {
    err.textContent = e.message; err.hidden = false; $("#ins-name").textContent = name; return;
  }
  state.inspectReport = r.report;
  const dur = r.duration_s ? `, ${r.duration_s.toFixed(1)} s` : "";
  $("#ins-name").textContent = `${name} (${r.kind}): ${r.frames} frames${dur}`;
  const sev = { drop: "error", warn: "warning", info: "info" };
  const dropped = r.messages.filter((m) => m.status !== "ok").length;
  $("#ins-out").replaceChildren(
    ...(note ? [h("p", { class: "muted" }, note)] : []),
    r.findings.length
      ? h("ul", { class: "problems" }, ...r.findings.map((f) => h("li", { class: sev[f.severity] || "info" },
        h("div", { class: "code" }, f.code), h("div", {}, f.message))))
      : h("p", { class: "ok-text" }, "No problems: every frame decodes with this dialect."),
    h("p", { class: "muted" }, `${r.messages.length} message types, ${dropped} with problems (listed first).`),
    h("table", { class: "fields" },
      h("thead", {}, h("tr", {}, ...["ID", "Message", "Frames", "Rate", "Status"].map((t) => h("th", {}, t)))),
      h("tbody", {}, ...[...r.messages].sort((a, b) => (a.status === "ok") - (b.status === "ok")).map((m) => h("tr", {},
        h("td", {}, String(m.msgid)), h("td", { class: "mono" }, m.name || "?"), h("td", {}, String(m.frames)),
        h("td", { class: "nowrap" }, m.rate_hz != null ? `${m.rate_hz.toFixed(1)} Hz` : "-"),
        h("td", { class: m.status === "ok" ? "" : m.status === "corrupted" ? "warn-text" : "error-text" },
          m.source === "dialect" && m.status === "ok" ? "ok (yours)" : INS_LABELS[m.status] || m.status))))),
    h("div", { class: "row" }, h("button", { class: "small ghost",
      onclick: () => navigator.clipboard.writeText(state.inspectReport) }, "Copy report as text")));
}

async function runGenerate() {
  const box = $("#gen-error"); box.hidden = true;
  const languages = $$("#gen-langs input:checked").map((i) => i.value);
  const btn = $("#gen-run"); btn.disabled = true; btn.textContent = "Generating…";
  try {
    const res = await api("/api/generate", { dialect: state.project, languages, px4: $("#gen-px4").checked, mavsdk: $("#gen-mavsdk").checked, qgc: $("#gen-qgc").checked, wireshark: $("#gen-wireshark").checked, ardupilot: $("#gen-ardupilot").checked, missionplanner: $("#gen-missionplanner").checked }, true);
    download(`${state.project.name}.zip`, await res.blob());
  } catch (e) { box.hidden = false; box.textContent = e.message; }
  finally { btn.disabled = false; btn.textContent = "Download project bundle"; }
}

/* ---------- project load / import / export ---------- */

function loadProject(p) {
  p.includes = p.includes || [];
  p.enums = p.enums || [];
  p.messages = p.messages || [];
  p.messages.forEach(normalizeExtensions);
  state.project = p;
  state.sel = { kind: "message", index: 0 };
  state.simValues = {};
  save();
  renderTop(); renderSidebar(); renderEditor(); refreshSimList();
  loadIncludedEnums();
  validateSoon();
}

async function importXml(file) {
  const text = await file.text();
  try {
    const r = await api("/api/import", { xml: text, name: file.name.replace(/\.xml$/i, "") });
    loadProject(r.dialect);
  } catch (e) { alert("Import failed: " + e.message); }
}

async function exportXml() {
  const r = await api("/api/xml", { dialect: state.project });
  download(`${state.project.name}.xml`, r.xml, "application/xml");
}

/* ---------- wiring ---------- */

function bind() {
  $("#dialect-name").addEventListener("input", (e) => { state.project.name = e.target.value.trim(); changed(); });
  $("#dialect-version").addEventListener("input", (e) => { state.project.version = e.target.value === "" ? null : parseInt(e.target.value, 10); changed(); });
  $("#dialect-include").addEventListener("change", (e) => {
    const rest = state.project.includes.slice(1);
    state.project.includes = e.target.value ? [e.target.value, ...rest] : rest;
    changed(); loadIncludedEnums();
  });
  $("#add-message").addEventListener("click", () => {
    const p = state.project;
    let n = p.messages.length + 1, name = `NEW_MESSAGE_${n}`;
    while (p.messages.some((m) => m.name === name)) name = `NEW_MESSAGE_${++n}`;
    const id = state.validation?.suggested_ids?.find((x) => !p.messages.some((m) => m.id === x)) ?? 43000 + n;
    p.messages.push({ id, name, description: "", fields: [{ name: "time_usec", type: "uint64_t", units: "us", description: "Timestamp (time since system boot)." }] });
    select("message", p.messages.length - 1); refreshSimList(); changed({ sidebar: true });
  });
  $("#add-enum").addEventListener("click", () => {
    const p = state.project;
    let n = p.enums.length + 1, name = `NEW_ENUM_${n}`;
    while (p.enums.some((x) => x.name === name)) name = `NEW_ENUM_${++n}`;
    p.enums.push({ name, description: "", bitmask: false, entries: [{ name: `${name}_FIRST`, value: 0, description: "" }] });
    select("enum", p.enums.length - 1); changed({ sidebar: true }); renderDatalists();
  });
  $("#btn-import").addEventListener("click", () => $("#file-import").click());
  $("#file-import").addEventListener("change", (e) => { if (e.target.files[0]) importXml(e.target.files[0]); e.target.value = ""; });
  $("#btn-export").addEventListener("click", exportXml);
  $("#btn-new-project").addEventListener("click", () => { if (confirm("Discard the current project and load the example?")) loadProject(JSON.parse(JSON.stringify(EXAMPLE))); });

  for (const b of $$(".tabs button")) b.addEventListener("click", () => {
    $$(".tabs button").forEach((x) => x.classList.toggle("active", x === b));
    $$(".tab-body").forEach((x) => { x.hidden = x.id !== `tab-${b.dataset.tab}`; });
    if (b.dataset.tab === "docs") refreshDocs();
    if (b.dataset.tab === "sim") renderSimForm();
    if (b.dataset.tab === "budget") renderBudget();
  });
  $("#copy-xml").addEventListener("click", () => navigator.clipboard.writeText($("#xml").textContent));
  $("#sim-message").addEventListener("change", renderSimForm);
  $("#sim-sample").addEventListener("click", fillSample);
  $("#sim-encode").addEventListener("click", encodeSim);
  $("#dec-run").addEventListener("click", decodeHex);
  $("#docs-refresh").addEventListener("click", refreshDocs);
  $("#docs-md").addEventListener("click", () => downloadDocs("md"));
  $("#docs-html").addEventListener("click", () => downloadDocs("html"));
  $("#diff-load").addEventListener("click", () => $("#diff-file").click());
  $("#diff-file").addEventListener("change", async (e) => { if (e.target.files[0]) $("#diff-old").value = await e.target.files[0].text(); e.target.value = ""; });
  $("#diff-run").addEventListener("click", runDiff);
  const snap = h("button", { class: "small ghost", onclick: async () => {
    $("#diff-old").value = (await api("/api/xml", { dialect: state.project })).xml;
    $("#diff-out").replaceChildren(h("p", { class: "muted" }, "Baseline saved. Edit the project, then click Compare."));
  } }, "Use current as baseline");
  $("#diff-run").before(snap);
  $("#merge-pick").addEventListener("click", () => $("#merge-files").click());
  $("#merge-files").addEventListener("change", async (e) => {
    for (const f of e.target.files) state.mergeFiles.push({ name: f.name.replace(/\.xml$/i, ""), xml: await f.text() });
    e.target.value = ""; renderMergeList();
  });
  $("#merge-current").addEventListener("click", async () => {
    state.mergeFiles.push({ name: state.project.name, xml: (await api("/api/xml", { dialect: state.project })).xml });
    renderMergeList();
  });
  $("#merge-run").addEventListener("click", runMerge);
  $("#gen-run").addEventListener("click", runGenerate);
  $("#ins-pick").addEventListener("click", () => $("#ins-file").click());
  $("#ins-demo").addEventListener("click", runInspectDemo);
  $("#ins-file").addEventListener("change", (e) => { if (e.target.files[0]) runInspect(e.target.files[0]); e.target.value = ""; });
  $("#bud-add").addEventListener("click", () => { budgetRows().push({ message: "", rate_hz: 1 }); renderBudget(); });
  $("#bud-run").addEventListener("click", runBudget);
  $("#bud-baud").addEventListener("change", (e) => { $("#bud-bps-wrap").hidden = e.target.value !== "bps"; });
}

async function init() {
  bind();
  if (window.mavforgeBackend) $("#status").textContent = "Starting Python in your browser…";
  try { state.meta = await api("/api/meta"); } catch (e) {
    $("#status").textContent = window.mavforgeBackend ? `could not start: ${e.message}` : "server unreachable";
    return;
  }
  $("#defs-banner").hidden = state.meta.definitions_available;
  $("#gen-langs").classList.add("cols");
  $("#gen-langs").replaceChildren(...state.meta.languages.map((l) => h("label", {},
    h("input", { type: "checkbox", value: l, checked: l === "C" || l === "Python" }), " ", l)));
  let p;
  try { p = JSON.parse(localStorage.getItem(STORE_KEY)); } catch (_) { p = null; }
  loadProject(p && p.messages ? p : JSON.parse(JSON.stringify(EXAMPLE)));
}

init();
