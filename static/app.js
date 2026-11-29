/* CapitalCAD - browser client. No external dependencies. All text is inserted via textContent (no innerHTML). */
"use strict";

const S = {
  me: null, ref: null, board: { calls: [], units: [] }, seq: null, view: "board",
  callId: null, detail: null, pollTimer: null, lastActivity: Date.now(), connOk: true,
};

// ---------------------------------------------------------------- helpers
function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className = v;
    else if (k === "style") el.style.cssText = v; // CSSOM is allowed under the strict CSP
    else if (k === "value") el.value = v;
    else if (k === "checked") el.checked = !!v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat(Infinity)) {
    if (kid === null || kid === undefined || kid === false) continue;
    el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
  return el;
}
const $ = (sel, root = document) => root.querySelector(sel);
const DEMO = window.CAD_DEMO || null; // set only by the browser-only demo build
function store(key, value) {
  try {
    if (value === undefined) return localStorage.getItem(key);
    localStorage.setItem(key, value);
  } catch (_) { /* storage blocked: fine */ }
  return null;
}
// In-page dialogs (browser prompt()/confirm() are blocked in some kiosk and embedded browsers).
function ask(title, { input = null, okLabel = "OK", danger = false } = {}) {
  return new Promise((resolve) => {
    const field_ = input ? h("input", { type: input.type || "text", value: "", autocomplete: "off", required: !input.optional }) : null;
    const done = (v) => { closeModal(); resolve(v); };
    const f = h("form", { onsubmit: (e) => { e.preventDefault(); done(input ? (field_.value.trim() || (input.optional ? "" : null)) : true); } },
      h("h2", {}, title),
      input ? h("label", {}, input.label, field_) : null,
      h("div", { class: "row", style: "margin-top:12px" },
        h("button", { class: danger ? "danger" : "primary" }, okLabel),
        h("button", { type: "button", onclick: () => done(input ? null : false) }, "Cancel")));
    openModal(f);
  });
}
const pad = (n) => String(n).padStart(2, "0");
function fmt(iso, withDate = true) {
  if (!iso) return "";
  const d = new Date(iso);
  const t = `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
  return withDate ? `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${t}` : t;
}
function fmtShort(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  const today = new Date();
  return d.toDateString() === today.toDateString() ? fmt(iso, false) : `${pad(d.getMonth() + 1)}/${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}
function elapsed(iso) {
  const m = Math.floor((Date.now() - new Date(iso)) / 60000);
  return m < 60 ? `${m}m` : `${Math.floor(m / 60)}h${pad(m % 60)}`;
}
function toLocalInput(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}
function fromLocalInput(v) { return v ? new Date(v).toISOString() : null; }
const can = (p) => S.me && S.me.permissions.includes(p);
const label = (s) => String(s || "").replace(/_/g, " ");
function toast(msg, err = false) {
  const m = h("div", { class: "msg" + (err ? " err" : "") }, msg);
  $("#toast").append(m);
  setTimeout(() => m.remove(), err ? 6000 : 3000);
}
function formData(form) {
  const out = {};
  for (const el of form.elements) {
    if (!el.name) continue;
    if (el.type === "checkbox") out[el.name] = el.checked;
    else if (el.type === "datetime-local") out[el.name] = fromLocalInput(el.value);
    else out[el.name] = el.value;
  }
  return out;
}
function field(lbl, name, value, opts = {}) {
  let input;
  const mkOpt = (o) => {
    const [v, t] = Array.isArray(o) ? o : [o, label(o)];
    return h("option", { value: v, selected: String(v) === String(value ?? "") }, t);
  };
  if (opts.groups) {
    input = h("select", { name, required: opts.required },
      opts.blank !== false ? h("option", { value: "" }, opts.blank || "") : null,
      opts.groups.filter(([, items]) => items.length).map(([g, items]) => h("optgroup", { label: g }, items.map(mkOpt))));
  } else if (opts.options) {
    input = h("select", { name, required: opts.required },
      opts.blank !== false ? h("option", { value: "" }, opts.blank || "") : null,
      opts.options.map(mkOpt));
  } else if (opts.textarea) {
    input = h("textarea", { name, rows: opts.rows || 3, maxlength: opts.max }, value ?? "");
  } else {
    input = h("input", {
      name, type: opts.type || "text", value: opts.type === "datetime-local" ? toLocalInput(value) : (value ?? ""),
      required: opts.required, maxlength: opts.max, placeholder: opts.placeholder, autocomplete: opts.autocomplete || "off",
      step: opts.step, inputmode: opts.inputmode,
    });
  }
  return h("label", { class: opts.cls }, lbl, input);
}

// ---------------------------------------------------------------- API
async function api(method, path, body, opts = {}) {
  const headers = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (S.me && S.me.csrf) headers["X-CSRF-Token"] = S.me.csrf;
  if (opts.background) headers["X-Background"] = "1";
  let res;
  try {
    res = await fetch(path, { method, headers, body: body !== undefined ? JSON.stringify(body) : undefined, credentials: "same-origin" });
  } catch (e) {
    setConn(false);
    throw new Error("Cannot reach the CAD server. Check the network. Use paper logs until it is back.");
  }
  setConn(true);
  let data = {};
  try { data = await res.json(); } catch (_) { /* ignore */ }
  if (res.status === 401 && path !== "/api/login") {
    stopPolling();
    S.me = null;
    renderLogin("Your session ended (signed out or inactive). Please sign in again.");
    throw new Error("Not signed in");
  }
  if (!res.ok) { const err = new Error(data.error || `Error ${res.status}`); err.data = data; throw err; }
  return data;
}
function setConn(ok) {
  S.connOk = ok;
  const dot = $("#conn");
  if (dot) { dot.classList.toggle("bad", !ok); dot.title = ok ? "Connected" : "Connection lost"; }
}
async function act(fn, okMsg) {
  try { const r = await fn(); if (okMsg) toast(okMsg); await refreshAll(); return r; }
  catch (e) { if (e.message !== "Not signed in") toast(e.message, true); return null; }
}

// ---------------------------------------------------------------- auth screens
function renderLogin(message) {
  closeDrawer();
  const app = $("#app");
  let needCode = false;
  const err = h("div", { class: "error" }, message || "");
  const codeField = h("label", { style: "display:none" }, "Authenticator code",
    h("input", { name: "totp", inputmode: "numeric", autocomplete: "one-time-code", maxlength: 6 }));
  const form = h("form", {
    onsubmit: async (e) => {
      e.preventDefault();
      err.textContent = "";
      const d = formData(form);
      try {
        const r = await api("POST", "/api/login", { username: d.username, password: d.password, totp: needCode ? d.totp : undefined });
        if (r.mfa_required) {
          needCode = true; codeField.style.display = ""; codeField.querySelector("input").focus();
          return;
        }
        await boot();
      } catch (ex) { err.textContent = ex.message; }
    },
  },
    field("Username", "username", "", { required: true, autocomplete: "username" }),
    h("label", {}, "Password", h("input", { name: "password", type: "password", required: true, autocomplete: "current-password" })),
    codeField,
    h("button", { class: "primary", type: "submit" }, "Sign in"),
    err);
  app.replaceChildren(h("div", { class: "login" },
    h("h1", {}, "CapitalCAD"),
    h("div", { class: "muted" }, "Authorized users only"),
    form,
    DEMO && DEMO.loginHint ? h("div", { class: "sub" }, DEMO.loginHint.map((line) => h("div", {}, line))) : null,
    h("div", { class: "banner" },
      "This system contains law enforcement and criminal justice information. Access is restricted to authorized personnel " +
      "for official purposes. All activity is logged and monitored. Unauthorized access or use is prohibited and may be prosecuted.")));
  setTimeout(() => form.username.focus(), 0);
}

function renderSetup() {
  const app = $("#app");
  const parts = [];
  if (S.me.must_change_pw) {
    const err = h("div", { class: "error" });
    const f = h("form", {
      onsubmit: async (e) => {
        e.preventDefault();
        const d = formData(f);
        if (d.new_password !== d.confirm) { err.textContent = "Passwords do not match."; return; }
        try { await api("POST", "/api/me/password", { current_password: d.current_password, new_password: d.new_password }); toast("Password changed"); await boot(); }
        catch (ex) { err.textContent = ex.message; }
      },
    },
      h("p", { class: "muted" }, `Choose a new password (at least ${S.me.password_min_length} characters, mixing upper/lowercase, digits, symbols — or a long passphrase).`),
      h("label", {}, "Current (temporary) password", h("input", { type: "password", name: "current_password", required: true, autocomplete: "current-password" })),
      h("label", {}, "New password", h("input", { type: "password", name: "new_password", required: true, autocomplete: "new-password" })),
      h("label", {}, "Confirm new password", h("input", { type: "password", name: "confirm", required: true, autocomplete: "new-password" })),
      h("button", { class: "primary" }, "Change password"), err);
    parts.push(h("h1", {}, "Change your password"), f);
  } else if (S.me.mfa_setup_required) {
    parts.push(h("h1", {}, "Set up two-factor sign-in"), mfaSetupBlock(async () => { await boot(); }));
  }
  parts.push(h("div", { class: "banner" }, h("button", { onclick: logout }, "Sign out")));
  app.replaceChildren(h("div", { class: "login" }, parts));
}

function mfaSetupBlock(done) {
  const box = h("div", {});
  const start = h("button", {
    class: "primary", onclick: async () => {
      try {
        const r = await api("POST", "/api/me/mfa/begin");
        const err = h("div", { class: "error" });
        const f = h("form", {
          onsubmit: async (e) => {
            e.preventDefault();
            try { await api("POST", "/api/me/mfa/confirm", { code: f.code.value }); toast("Two-factor sign-in enabled"); await done(); }
            catch (ex) { err.textContent = ex.message; }
          },
        },
          h("p", {}, "1. Open an authenticator app (Microsoft Authenticator, Google Authenticator, Authy, etc.) and add an account manually using this key:"),
          h("div", { class: "code" }, r.secret.replace(/(.{4})/g, "$1 ").trim()),
          h("p", { class: "muted" }, "Type: time-based, 6 digits, 30 seconds. (Setup link: ", h("span", { class: "code" }, r.uri), ")"),
          h("p", {}, "2. Enter the 6-digit code the app shows:"),
          h("input", { name: "code", inputmode: "numeric", maxlength: 6, required: true, autocomplete: "one-time-code" }),
          h("button", { class: "primary", style: "margin-top:8px" }, "Verify and enable"), err);
        box.replaceChildren(f);
        f.code.focus();
      } catch (ex) { toast(ex.message, true); }
    },
  }, "Begin setup");
  box.append(h("p", { class: "muted" }, "Your agency requires a second factor. You'll need an authenticator app on your phone."), start);
  return box;
}

async function logout() {
  try { await api("POST", "/api/logout"); } catch (_) { /* ignore */ }
  stopPolling(); S.me = null; S.shownLogon = false; renderLogin("Signed out.");
}

// ---------------------------------------------------------------- boot & polling
async function boot() {
  try {
    S.me = await api("GET", "/api/me");
  } catch (e) {
    if (e.message !== "Not signed in") renderLogin(e.message);
    return;
  }
  if (S.me.must_change_pw || S.me.mfa_setup_required) { renderSetup(); return; }
  S.ref = await api("GET", "/api/reference");
  S.seq = null;
  renderShell();
  const pl = S.me.previous_logon;
  if (pl && !S.shownLogon) {
    S.shownLogon = true;
    toast(pl.at ? `Last sign-in: ${fmt(pl.at)} from ${pl.ip || "unknown"}.` : "This is your first sign-in.");
    if (pl.failed_since) toast(`${pl.failed_since} failed sign-in attempt(s) on your account since then. If that wasn't you, tell a supervisor.`, true);
  }
  await refreshBoard();
  startPolling();
}
function startPolling() {
  stopPolling();
  S.pollTimer = setInterval(async () => {
    try {
      await refreshBoard(true);
      if (S.callId && S.detailSeq !== S.seq) await loadDetail(true);
    } catch (_) { /* conn state shown */ }
  }, 3000);
}
function stopPolling() { if (S.pollTimer) clearInterval(S.pollTimer); S.pollTimer = null; }
async function refreshBoard(background = false) {
  const r = await api("GET", "/api/board" + (S.seq !== null ? `?since=${S.seq}` : ""), undefined, { background });
  if (r.changed === false) return;
  S.seq = r.seq;
  const queueChanged = S.board && S.board.my_queue !== r.my_queue;
  S.board = r;
  if (S.view === "board") renderBoard();
  if (S.view === "queue" && queueChanged) renderView();
  renderOfficerBar();
  updateQueueCount();
}
function updateQueueCount() {
  const el = $("#queue-count");
  if (!el) return;
  const n = (S.board && S.board.my_queue) || 0;
  el.textContent = n ? String(n) : "";
  el.title = n ? `${n} closed call${n === 1 ? "" : "s"} waiting for your case notes` : "";
}
async function refreshAll() {
  S.seq = null;
  await refreshBoard();
  if (S.callId) await loadDetail();
}
// Activity tracking: background polls do not extend the session; real input does.
["keydown", "mousedown", "touchstart"].forEach((ev) => document.addEventListener(ev, () => {
  const now = Date.now();
  if (S.me && now - S.lastActivity > 60000) { S.lastActivity = now; api("GET", "/api/me").catch(() => {}); }
  S.lastActivity = now;
}, { passive: true }));

// ---------------------------------------------------------------- shell
function renderShell() {
  const views = [["board", "Board"], ["inactive", "Inactive"]];
  views.push(["queue", "Work queue"]);
  views.push(["search", "Search"]);
  if (can("rms.view")) views.push(["records", "Records"]);
  if (can("admin") || can("unit.manage")) views.push(["admin", "Admin"]);
  if (can("audit")) views.push(["audit", "Audit"]);
  if (can("export")) views.push(["export", "Export"]);
  if (can("import") && !DEMO) views.push(["import", "Import"]);
  const nav = h("nav", {}, views.map(([v, t]) => h("button", { class: S.view === v ? "active" : "", onclick: () => setView(v) }, t,
    v === "queue" ? h("span", { id: "queue-count", class: "count-badge" }) : null)));
  const clock = h("span", { class: "clock", id: "clock" });
  const theme = store("cad-theme") || (DEMO ? null : "dark");
  if (theme) document.documentElement.dataset.theme = theme;
  const header = h("header", { class: "top" },
    h("span", { class: "brand" }, "CapitalCAD"),
    h("span", { class: "muted hide-sm" }, S.me.agency.name),
    can("call.create") ? h("button", { class: "primary", onclick: newCallModal, title: "F2" }, "+ New Call (F2)") : null,
    nav,
    h("span", { class: "grow" }),
    h("span", { id: "conn", class: "conn", title: "Connected" }),
    clock,
    h("span", { class: "muted hide-sm" }, `${S.me.user.full_name} (${S.me.user.role})`),
    h("button", { class: "small", onclick: accountModal }, "Account"),
    h("button", { class: "small", title: "Toggle light/dark", onclick: () => {
      const cur = document.documentElement.dataset.theme || (matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark");
      const t = cur === "light" ? "dark" : "light";
      document.documentElement.dataset.theme = t; store("cad-theme", t);
    } }, "◐"),
    h("button", { class: "small", onclick: logout }, "Sign out"));
  const officerBar = h("div", { id: "officerbar" });
  const main = h("main", { id: "main" });
  $("#app").replaceChildren(h("div", { class: "shell" }, header, officerBar, main));
  tickClock();
  renderView();
  updateQueueCount();
}
function tickClock() {
  const c = $("#clock");
  if (c) c.textContent = fmt(new Date().toISOString());
}
setInterval(() => {
  tickClock();
  document.querySelectorAll("[data-elapsed]").forEach((el) => {
    el.textContent = elapsed(el.dataset.elapsed);
  });
}, 1000);
function setView(v) {
  if (v !== S.view && S.callId) { S.callId = null; S.detail = null; const dr = $("#drawer"); if (dr) dr.remove(); }
  S.view = v; renderShell(); if (S.detail) renderDrawer();
}
function renderView() {
  const main = $("#main");
  if (!main) return;
  if (S.view === "board") renderBoard();
  else if (S.view === "search") main.replaceChildren(searchView());
  else if (S.view === "inactive") main.replaceChildren(inactiveView());
  else if (S.view === "queue") main.replaceChildren(queueView());
  else if (S.view === "records") main.replaceChildren(recordsView());
  else if (S.view === "admin") main.replaceChildren(adminView());
  else if (S.view === "audit") main.replaceChildren(auditView());
  else if (S.view === "export") main.replaceChildren(exportView());
  else if (S.view === "import") main.replaceChildren(importView());
}

// ---------------------------------------------------------------- officer bar
function renderOfficerBar() {
  const bar = $("#officerbar");
  if (!bar || S.me.user.role !== "officer") return;
  const mine = S.board.units.find((u) => u.officer_user_id === S.me.user.id);
  if (!mine) {
    const sel = h("select", {}, h("option", { value: "" }, "Select your unit…"),
      S.board.units.map((u) => h("option", { value: u.id }, `${u.unit_code}${u.officer_name ? " (" + u.officer_name + ")" : ""}`)));
    bar.replaceChildren(h("div", { class: "officerbar" }, h("strong", {}, "Not signed on to a unit."), sel,
      h("button", { class: "primary", onclick: () => sel.value && act(() => api("POST", `/api/units/${sel.value}/signon`, {}), "Signed on") }, "Sign on")));
    return;
  }
  bar.replaceChildren(h("div", { class: "officerbar" },
    h("strong", {}, `My unit: ${mine.unit_code}`),
    h("span", { class: `st t-${mine.status}` }, label(mine.status)),
    mine.current_call_number ? h("a", { href: "#", onclick: (e) => { e.preventDefault(); openCall(mine.current_call_id); } }, `${mine.current_call_number} ${mine.current_call_type || ""}`) : null,
    unitButtons(mine),
    h("span", { class: "grow" }),
    h("button", { class: "small", onclick: () => act(() => api("POST", `/api/units/${mine.id}/signoff`, {}), "Signed off") }, "Sign off unit")));
}

// ---------------------------------------------------------------- board
const DISC_LABEL = { POLICE: "Police", FIRE: "Fire", EMS: "EMS" };
const discOf = (x) => (x && x.discipline) || "POLICE";
const discTag = (x) => h("span", { class: `disc d-${discOf(x)}`, title: DISC_LABEL[discOf(x)] }, discOf(x) === "POLICE" ? "PD" : discOf(x) === "FIRE" ? "FD" : "EMS");
function discFilterBar() {
  const cur = S.disc || "ALL";
  return h("div", { class: "row discbar", role: "group", "aria-label": "Show" },
    [["ALL", "All"], ["POLICE", "Police"], ["FIRE", "Fire"], ["EMS", "EMS"]].map(([v, t]) =>
      h("button", { class: "small" + (cur === v ? " primary" : ""), "aria-pressed": cur === v ? "true" : "false",
        onclick: () => { S.disc = v; store("cad-disc", v); renderBoard(); } }, t)));
}

function renderBoard() {
  const main = $("#main");
  if (!main || S.view !== "board") return;
  if (S.disc === undefined) S.disc = store("cad-disc") || "ALL";
  const shown = (x) => S.disc === "ALL" || discOf(x) === S.disc;
  const calls = (S.board.calls || []).filter(shown);
  const open = calls.filter((c) => c.status !== "CLOSED");
  const callRow = (c) => h("tr", { class: `click st-${c.status}` + (c.id === S.callId ? " selected" : ""), onclick: () => openCall(c.id) },
    h("td", {}, h("span", { class: `prio prio-${c.priority}` }, c.priority)),
    h("td", { class: "mono" }, c.call_number),
    h("td", {}, h("span", { class: `badge b-${c.status}` }, c.status)),
    h("td", {}, discTag(c), " ", c.caution ? h("span", { class: "caution-mark", title: "Caution on file" }, "⚠ ") : null, c.call_type),
    h("td", {}, [c.location_address || c.location_common || "", c.location_city ? `, ${c.location_city}` : ""]),
    h("td", { class: "mono" }, c.units || (c.status === "PENDING" ? h("span", { class: "error" }, "—") : "")),
    h("td", { class: "mono hide-sm" }, fmtShort(c.received_at)),
    h("td", { class: "hide-sm" }, c.status === "CLOSED" ? (c.disposition || "") :
      h("span", { class: "elapsed" + (c.status === "PENDING" && (Date.now() - new Date(c.received_at)) > 5 * 60000 ? " late" : ""), "data-elapsed": c.received_at }, elapsed(c.received_at))));
  const head = h("tr", {}, ["P", "Call #", "Status", "Type", "Location", "Units", "Received", "Age/Disp"].map((t, i) => h("th", { class: i >= 6 ? "hide-sm" : "" }, t)));
  const pending = open.filter((c) => c.status === "PENDING").length;
  const callsPanel = h("section", { class: "panel" },
    h("div", { class: "head" }, h("h2", {}, "Calls"),
      h("span", { class: "muted" }, `${open.length} open`, pending ? h("span", { class: "error" }, ` · ${pending} pending`) : ""),
      h("span", { class: "grow" }), discFilterBar()),
    h("div", { class: "body" },
      h("table", {}, h("thead", {}, head), h("tbody", {}, open.length ? open.map(callRow) : h("tr", {}, h("td", { colspan: 8, class: "muted" }, "No open calls.")))),
      h("div", { class: "muted", style: "padding: 8px" }, "Closed calls: ",
        h("a", { href: "#", onclick: (e) => { e.preventDefault(); setView("inactive"); } }, "Inactive tab"), ".")));
  const units = (S.board.units || []).filter(shown);
  const unitsPanel = h("section", { class: "panel" },
    h("div", { class: "head" }, h("h2", {}, "Units"),
      h("span", { class: "muted" }, `${units.filter((u) => u.status === "AVAILABLE" || u.status === "IN_QUARTERS").length} available`)),
    h("div", { class: "body" }, h("div", { class: "units" }, units.length ? units.map(unitCard) :
      h("div", { class: "muted" }, can("unit.manage") ? "No units yet. Add them under Admin → Units." : "No units configured."))));
  main.replaceChildren(h("div", { class: "board" }, callsPanel, unitsPanel));
}

function unitCard(u) {
  return h("div", { class: `unit us-${u.status}` },
    h("div", { class: "top" },
      h("span", { class: "ucode" }, u.unit_code),
      discTag(u),
      h("span", { class: `st t-${u.status}` }, label(u.status)),
      h("span", { class: "grow" }),
      h("span", { class: "muted mono", style: "font-size:11px" }, u.status_at ? fmtShort(u.status_at) : "")),
    h("div", { class: "who" }, u.officer_name || h("i", {}, "no crew"),
      can("unit.crew") ? h("button", { class: "small", style: "margin-left:6px", onclick: () => crewModal(u) }, "crew") : null),
    u.current_call_id ? h("div", {}, h("a", { href: "#", onclick: (e) => { e.preventDefault(); openCall(u.current_call_id); } },
      `${u.current_call_number} ${u.current_call_type || ""} ${u.current_call_address || ""}`)) : null,
    can("unit.status.any") ? unitButtons(u) : null);
}

const STATUS_BTNS = [["DISPATCHED", "DISP"], ["ENROUTE", "ENR"], ["ONSCENE", "ONS"], ["TRANSPORT", "TRN"], ["AT_HOSPITAL", "HOSP", ["EMS"]],
  ["AVAILABLE", "AVL"], ["IN_QUARTERS", "QTRS", ["FIRE", "EMS"]], ["BUSY", "BUSY"], ["OUT_OF_SERVICE", "OOS"], ["OFF_DUTY", "OFF"]];
function unitButtons(u) {
  const selectedOpen = S.callId && S.detail && S.detail.call.status !== "CLOSED" ? S.detail.call : null;
  return h("div", { class: "btns" }, STATUS_BTNS.map(([st, t, only]) => {
    if (st === "DISPATCHED" && !can("unit.status.any")) return null;
    if (only && !only.includes(discOf(u))) return null;
    const needsCall = ["DISPATCHED", "ENROUTE", "ONSCENE", "TRANSPORT", "AT_HOSPITAL"].includes(st);
    let callId = null;
    let title = label(st);
    if (needsCall) {
      if (st === "DISPATCHED" || !u.current_call_id) {
        if (!selectedOpen) return h("button", { disabled: true, title: "Open a call first" }, t);
        callId = selectedOpen.id; title = `${label(st)} to ${selectedOpen.call_number}`;
      }
    }
    return h("button", { title, class: u.status === st ? "primary" : "",
      onclick: () => act(() => api("POST", `/api/units/${u.id}/status`, { status: st, call_id: callId })) }, t);
  }));
}

function crewModal(u) {
  const f = h("form", {
    onsubmit: async (e) => {
      e.preventDefault();
      const r = await act(() => api("POST", `/api/units/${u.id}/signon`, { officer_name: f.officer_name.value }), "Crew updated");
      if (r) closeModal();
    },
  },
    h("h2", {}, `Crew for ${u.unit_code}`),
    field("Officer name(s) / badge", "officer_name", u.officer_name, { max: 100 }),
    h("div", { class: "row", style: "margin-top:10px" }, h("button", { class: "primary" }, "Save"),
      h("button", { type: "button", onclick: closeModal }, "Cancel"),
      h("span", { class: "grow" }),
      h("button", { type: "button", class: "danger", onclick: async () => { await act(() => api("POST", `/api/units/${u.id}/signoff`, {}), "Unit off duty"); closeModal(); } }, "Sign off / off duty")));
  openModal(f);
}

// ---------------------------------------------------------------- modal
function openModal(content, wide = false) {
  closeModal();
  const bg = h("div", { class: "modal-bg", id: "modal", onmousedown: (e) => { if (e.target === bg) closeModal(); } }, h("div", { class: "modal" + (wide ? " wide" : "") }, content));
  document.body.append(bg);
  const first = bg.querySelector("input, select, textarea");
  if (first) first.focus();
}
function closeModal() { const m = $("#modal"); if (m) m.remove(); }

// ---------------------------------------------------------------- new call
function callTypeGroups(includeInactive = false) {
  return ["POLICE", "FIRE", "EMS"].map((d) => [DISC_LABEL[d],
    S.ref.call_types.filter((t) => (includeInactive || t.active) && discOf(t) === d).map((t) => [t.code, `${t.code} — ${t.description}`])]);
}
const typeDisc = (code) => discOf(S.ref.call_types.find((t) => t.code === code));
function emsFields(c, show) {
  const box = h("div", { class: "grid full ems-fields" },
    field("Patients", "patient_count", c.patient_count ?? "", { type: "number", inputmode: "numeric" }),
    field("Chief complaint", "chief_complaint", c.chief_complaint, { max: 200, cls: "wide" }),
    field("Destination hospital", "destination", c.destination, { max: 100 }));
  box.hidden = !show;
  return box;
}
function newCallModal() {
  if (!can("call.create")) return;
  const lastCity = store("cad-city") || "";
  const avail = S.board.units.filter((u) => u.status === "AVAILABLE" || u.status === "IN_QUARTERS");
  const err = h("div", { class: "error" });
  const emsBox = emsFields({}, false);
  const backEntry = h("details", {}, h("summary", { class: "muted" }, "Back-enter a call from a paper log (set original received time)"),
    h("div", { class: "grid", style: "margin-top:6px" }, field("Received at (local time)", "received_at", "", { type: "datetime-local", cls: "wide" })));
  const f = h("form", {
    onsubmit: async (e) => {
      e.preventDefault();
      const d = formData(f);
      d.assign_units = avail.filter((u) => d["u_" + u.id]).map((u) => u.id);
      if (emsBox.hidden) { delete d.patient_count; delete d.chief_complaint; delete d.destination; }
      for (const u of avail) delete d["u_" + u.id];
      if (!d.priority) delete d.priority;
      try {
        const r = await api("POST", "/api/calls", d);
        store("cad-city", d.location_city || "");
        closeModal(); toast(`Call ${r.call_number} created`);
        await refreshAll(); openCall(r.id);
      } catch (ex) { err.textContent = ex.message; }
    },
  },
    h("h2", {}, "New Call for Service"),
    h("div", { class: "grid" },
      field("Call type *", "call_type", "", { groups: callTypeGroups(), required: true, cls: "wide" }),
      field("Priority (blank = default)", "priority", "", { options: S.ref.priorities.map((p) => [p, `P${p}`]) }),
      field("Source", "source", S.me.user.role === "officer" ? "OFFICER" : "PHONE", { options: S.ref.sources, blank: false }),
      field("Address / location", "location_address", "", { max: 200, cls: "wide" }),
      field("City / town", "location_city", lastCity, { max: 80 }),
      field("Cross street", "location_cross", "", { max: 200 }),
      field("Common place / business", "location_common", "", { max: 200, cls: "wide" }),
      field("Location notes", "location_notes", "", { max: 1000, cls: "wide" }),
      field("Caller name", "caller_name", "", { max: 150 }),
      field("Caller phone", "caller_phone", "", { max: 40, type: "tel" }),
      field("Caller address", "caller_address", "", { max: 200, cls: "wide" }),
      emsBox,
      field("Initial narrative", "narrative", "", { textarea: true, rows: 4, max: 8000, cls: "full" })),
    avail.length && can("unit.status.any") ? h("div", {}, h("h3", {}, "Dispatch available units now"),
      ["POLICE", "FIRE", "EMS"].map((d) => {
        const list = avail.filter((u) => discOf(u) === d);
        return list.length ? h("div", { class: "row" }, h("span", { class: "muted", style: "min-width:52px" }, DISC_LABEL[d]),
          list.map((u) => h("label", { class: "check" }, h("input", { type: "checkbox", name: "u_" + u.id }), u.unit_code))) : null;
      }),
      S.ref.active911 && S.ref.active911.enabled ? h("div", { class: "muted" }, `Dispatching ${S.ref.active911.disciplines.map((d) => DISC_LABEL[d]).join("/")} units also pages them through Active911.`) : null) : null,
    h("div", { style: "margin-top:10px" }, backEntry),
    h("div", { class: "row", style: "margin-top:12px" }, h("button", { class: "primary" }, "Create call"),
      h("button", { type: "button", onclick: closeModal }, "Cancel"), err));
  // Typing a type code: auto-set priority hint
  f.call_type.addEventListener("change", () => {
    const t = S.ref.call_types.find((x) => x.code === f.call_type.value);
    if (t && !f.priority.value) f.priority.querySelector("option").textContent = `Default (P${t.default_priority})`;
    emsBox.hidden = typeDisc(f.call_type.value) !== "EMS";
  });
  openModal(f);
}

// ---------------------------------------------------------------- call detail drawer
async function openCall(id) {
  S.callId = id;
  await loadDetail();
  if (S.view === "board") renderBoard();
}
function closeDrawer() {
  S.callId = null; S.detail = null;
  const d = $("#drawer"); if (d) d.remove();
  if (S.me && S.view === "board") renderBoard();
}
async function loadDetail(background = false) {
  const id = S.callId;
  if (!id) return;
  // Avoid clobbering a form the user is typing in during background refresh.
  if (background) {
    const dr = $("#drawer");
    if (dr && dr.contains(document.activeElement) && ["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName)) return;
  }
  try {
    const d = await api("GET", `/api/calls/${id}`, undefined, { background });
    if (S.callId !== id) return;
    S.detail = d; S.detailSeq = S.seq;
    renderDrawer();
  } catch (e) { if (e.message !== "Not signed in") toast(e.message, true); }
}

function renderDrawer() {
  const d = S.detail;
  const c = d.call;
  const old = $("#drawer");
  const scroll = old ? old.querySelector(".body").scrollTop : 0;
  const closed = c.status === "CLOSED";
  const editable = can("call.edit") && (!closed || can("call.reopen"));
  const head = h("div", { class: "head" },
    h("span", { class: "num" }, c.call_number),
    h("span", { class: `badge b-${c.status}` }, c.status),
    h("span", { class: `prio prio-${c.priority}` }, `P${c.priority}`),
    discTag(c),
    h("strong", {}, c.call_type),
    c.case_number ? h("span", {}, "Case ", h("strong", { class: "mono" }, c.case_number)) :
      can("narrative") ? h("button", { class: "small", onclick: () => act(() => api("POST", `/api/calls/${c.id}/case-number`), "Case number assigned") }, "Get case #") : null,
    h("span", { class: "grow" }),
    DEMO ? null : h("button", { class: "small", onclick: () => window.print() }, "Print"),
    h("button", { class: "small", onclick: closeDrawer, title: "Esc" }, "✕ Close"));

  // --- details form
  const err = h("div", { class: "error" });
  const df = h("form", {
    onsubmit: async (e) => {
      e.preventDefault();
      const body = formData(df);
      body.version = c.version;
      if (!body.received_at) delete body.received_at;
      try { await api("PUT", `/api/calls/${c.id}`, body); toast("Call updated"); await refreshAll(); }
      catch (ex) { err.textContent = ex.message; }
    },
  },
    h("fieldset", { disabled: !editable, style: "border:0;padding:0;margin:0" },
      h("div", { class: "grid" },
        field("Call type", "call_type", c.call_type, { groups: callTypeGroups(true), blank: false, cls: "wide" }),
        field("Discipline", "discipline", discOf(c), { options: [["POLICE", "Police"], ["FIRE", "Fire"], ["EMS", "EMS"]], blank: false }),
        field("Priority", "priority", c.priority, { options: S.ref.priorities.map((p) => [p, `P${p}`]), blank: false }),
        field("Source", "source", c.source, { options: S.ref.sources, blank: false }),
        field("Address / location", "location_address", c.location_address, { max: 200, cls: "wide" }),
        field("City / town", "location_city", c.location_city, { max: 80 }),
        field("Cross street", "location_cross", c.location_cross, { max: 200 }),
        field("Common place", "location_common", c.location_common, { max: 200, cls: "wide" }),
        field("Location notes", "location_notes", c.location_notes, { max: 1000, cls: "wide" }),
        field("Caller name", "caller_name", c.caller_name, { max: 150 }),
        field("Caller phone", "caller_phone", c.caller_phone, { max: 40 }),
        field("Caller address", "caller_address", c.caller_address, { max: 200, cls: "wide" }),
        can("time.edit") ? field("Received at", "received_at", c.received_at, { type: "datetime-local" }) : null,
        emsFields(c, discOf(c) === "EMS" || c.patient_count != null || !!c.chief_complaint),
        field("Summary", "summary", c.summary, { textarea: true, rows: 2, max: 4000, cls: "full" })),
      editable ? h("div", { class: "row no-print", style: "margin-top:8px" }, h("button", { class: "primary" }, "Save changes"), err) : null));

  const meta = h("dl", { class: "kv" },
    h("dt", {}, "Received"), h("dd", { class: "mono" }, fmt(c.received_at)),
    closed ? [h("dt", {}, "Closed"), h("dd", { class: "mono" }, `${fmt(c.closed_at)} — ${c.disposition}`)] : null);

  // --- units
  const assignable = S.board.units.filter((u) => u.status !== "OFF_DUTY" && u.current_call_id !== c.id);
  const unitSel = h("select", {}, h("option", { value: "" }, "Dispatch unit…"),
    assignable.map((u) => h("option", { value: u.id }, `${u.unit_code} — ${label(u.status)}${u.current_call_number ? " on " + u.current_call_number : ""}`)));
  const timeCell = (cu, k) => h("td", { class: "mono" }, fmt(cu[k], false));
  const unitsTbl = h("table", {},
    h("thead", {}, h("tr", {}, ["Unit", "Crew", "Disp", "Enr", "OnS", "Trn", "Hosp", "Clr", ""].map((t) => h("th", {}, t)))),
    h("tbody", {}, d.units.length ? d.units.map((cu) => h("tr", {},
      h("td", {}, h("strong", {}, cu.unit_code), cu.is_primary ? h("span", { class: "muted" }, " (pri)") : null),
      h("td", {}, cu.officer_name || ""),
      timeCell(cu, "dispatched_at"), timeCell(cu, "enroute_at"), timeCell(cu, "onscene_at"), timeCell(cu, "transport_at"), timeCell(cu, "at_hospital_at"), timeCell(cu, "cleared_at"),
      h("td", { class: "no-print" }, can("time.edit") ? h("button", { class: "small", onclick: () => unitTimesModal(cu) }, "times") : null))) :
      h("tr", {}, h("td", { colspan: 9, class: "muted" }, "No units assigned."))));
  const unitsBlock = h("div", {}, unitsTbl,
    can("unit.status.any") && !closed ? h("div", { class: "row no-print", style: "margin-top:6px" }, unitSel,
      h("button", { onclick: () => unitSel.value && act(() => api("POST", `/api/units/${unitSel.value}/status`, { status: "DISPATCHED", call_id: c.id }), "Unit dispatched") }, "Dispatch"),
      h("span", { class: "muted" }, "Status changes for assigned units: use the unit buttons on the board.")) : null,
    !closed ? h("div", { class: "row no-print", style: "margin-top:6px" },
      S.board.units.filter((u) => u.current_call_id === c.id && (can("unit.status.any") || u.officer_user_id === S.me.user.id)).map((u) =>
        h("div", { class: "row" }, h("strong", {}, u.unit_code), unitButtons(u)))) : null);

  // --- narrative
  const nText = h("textarea", { rows: 3, maxlength: 8000, placeholder: "Add narrative entry… (Ctrl+Enter to save)" });
  const addNote = async () => {
    if (!nText.value.trim()) return;
    const r = await act(() => api("POST", `/api/calls/${c.id}/narrative`, { text: nText.value }));
    if (r) nText.value = "";
  };
  nText.addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); addNote(); } });
  const narr = h("div", { class: "narr" }, d.narrative.map((n) => h("div", { class: `e ${n.entry_type}` },
    h("span", { class: "t" }, fmt(n.at)), h("span", { class: "muted" }, n.username || "system"), h("span", { class: "x" }, n.text))));
  const narrBlock = h("div", {}, narr, can("narrative") ? h("div", { class: "no-print", style: "margin-top:6px" }, nText,
    h("button", { class: "primary", style: "margin-top:4px", onclick: addNote }, "Add entry")) : null);

  // --- persons / vehicles
  const personsBlock = entityBlock(c, "persons", d.persons,
    (p) => [p.role, [p.last_name, p.first_name].filter(Boolean).join(", ") + (p.middle_name ? " " + p.middle_name : "") + (p.suffix ? " " + p.suffix : ""),
      p.dob || "", [p.sex, p.race].filter(Boolean).join("/"), [p.address, p.city, p.state].filter(Boolean).join(", "), p.phone || "",
      p.dl_number ? `${p.dl_number} ${p.dl_state || ""}` : ""],
    ["Role", "Name", "DOB", "Sex/Race", "Address", "Phone", "OLN"]);
  const vehiclesBlock = entityBlock(c, "vehicles", d.vehicles,
    (v) => [v.role, `${v.plate || ""} ${v.plate_state || ""}`, [v.year, v.color, v.make, v.model, v.style].filter(Boolean).join(" "), v.vin || "", v.notes || ""],
    ["Role", "Plate", "Vehicle", "VIN", "Notes"]);

  // --- close / reopen
  let closeBlock = null;
  if (!closed && can("call.close")) {
    const cf = h("form", {
      class: "row",
      onsubmit: async (e) => {
        e.preventDefault();
        const r = await act(() => api("POST", `/api/calls/${c.id}/close`, formData(cf)), `Call ${c.call_number} closed`);
        if (r) closeDrawer();
      },
    },
      h("select", { name: "disposition", required: true }, h("option", { value: "" }, "Disposition…"),
        S.ref.dispositions.filter((x) => x.active).map((x) => h("option", { value: x.code }, `${x.code} — ${x.description}`))),
      h("input", { name: "note", placeholder: "Closing note (optional)", maxlength: 4000, class: "grow", style: "width:auto" }),
      h("button", { class: "danger" }, "Close call"));
    closeBlock = h("div", { class: "sub no-print" }, h("h3", { style: "margin-top:0" }, "Close call"), cf,
      d.units.some((u) => !u.cleared_at) ? h("div", { class: "muted" }, "Assigned units will be cleared to AVAILABLE.") : null);
  } else if (closed && can("call.reopen")) {
    closeBlock = h("div", { class: "sub no-print" }, h("button", {
      onclick: () => {
        ask(`Reopen call ${c.call_number}`, { input: { label: "Reason for reopening" }, okLabel: "Reopen call" })
          .then((reason) => reason && act(() => api("POST", `/api/calls/${c.id}/reopen`, { reason }), "Call reopened"));
      },
    }, "Reopen call"));
  }

  const a911 = S.ref.active911 || { enabled: false, disciplines: [] };
  const alerts = d.alerts || [];
  const alertBlock = a911.enabled || alerts.length ? h("div", {},
    h("h3", {}, "Active911 alerts"),
    alerts.length ? h("table", {}, h("tbody", {}, alerts.map((a) => h("tr", {},
      h("td", { class: "mono" }, fmt(a.sent_at || a.created_at, false)), h("td", {}, DISC_LABEL[a.discipline] || a.discipline),
      h("td", {}, a.kind === "MANUAL" ? "manual" : "automatic"),
      h("td", { class: a.status === "SENT" ? "" : "error" }, a.status === "SENT" ? "sent" : a.status === "FAILED" ? "FAILED" : (a.attempts ? "retrying" : "sending…")),
      h("td", { class: "muted" }, a.note || a.last_error || ""))))) : h("div", { class: "muted" }, "No alerts sent for this call."),
    a911.enabled && can("alert.send") && !closed ? h("div", { class: "row no-print", style: "margin-top:6px" },
      a911.disciplines.map((disc) => h("button", { class: "small", onclick: () =>
        ask(`Send a ${DISC_LABEL[disc]} page through Active911 for ${c.call_number}?`, { input: { label: "Extra information (optional, e.g. 'Second alarm')", optional: true }, okLabel: "Send page" })
          .then((v) => v !== null && act(() => api("POST", `/api/calls/${c.id}/alert`, { discipline: disc, note: v || undefined }), "Page queued")) },
      `Page ${DISC_LABEL[disc]}`))) : null) : null;
  const sheets = DEMO ? [] : (d.callsheets || []);
  const sheetBlock = sheets.length ? h("div", { class: "no-print" },
    h("h3", {}, "Call sheets"),
    h("div", { class: "row" }, sheets.map((k) => h("a", { class: "button small", href: `/api/calls/${c.id}/callsheet/${k.toLowerCase()}`, download: "" },
      `${DISC_LABEL[k]} call sheet (PDF)`)),
      h("span", { class: "muted" }, closed ? "Filled in from this call, ready to send." : "Fills in what's recorded so far; download again after closing."))) : null;
  const prior = d.prior_at_address.length ? h("div", {}, h("h3", {}, `Prior calls at this address (${d.prior_at_address.length})`),
    h("table", {}, h("tbody", {}, d.prior_at_address.map((p) => h("tr", { class: "click", onclick: () => openCall(p.id) },
      h("td", { class: "mono" }, p.call_number), h("td", { class: "mono" }, fmtShort(p.received_at)), h("td", {}, p.call_type), h("td", {}, p.disposition || "open")))))) : null;

  const cautions = d.cautions || [];
  const cautionBanner = cautions.length ? h("div", { class: "caution-banner", role: "alert" },
    h("strong", {}, "⚠ CAUTION ON FILE"),
    cautions.map((k) => h("div", {},
      h("a", { href: "#", onclick: (e) => { e.preventDefault(); recordModal(k.kind, k.id); } }, k.ref), " ", k.description, ": ",
      h("strong", {}, k.flags.map(label).join(", ")), k.flag_note ? ` — ${k.flag_note}` : "")),
    h("div", { class: "small-note" }, "Local records only. Confirm stolen/wanted status through NCIC/VCIC.")) : null;
  const pl = d.place;
  const placeBlock = can("rms.view") && c.location_address ? h("div", { class: "row", style: "margin-top:6px" },
    h("span", { class: "muted" }, "Place record:"),
    pl ? [h("a", { href: "#", onclick: (e) => { e.preventDefault(); recordModal("places", pl.id); } }, `${pl.ref} ${pl.description}`),
      flagChips(pl.flags), pl.contact ? h("span", { class: "muted" }, `Contact: ${pl.contact}`) : null] :
      h("span", { class: "muted" }, "none"),
    can("rms.edit") && !pl ? h("button", { class: "small no-print", onclick: () => act(() => api("POST", `/api/calls/${c.id}/place-link`, { create: true }), "Place record created") }, "Create place record") : null,
    can("rms.edit") && pl ? h("button", { class: "small no-print", onclick: () => act(() => api("POST", `/api/calls/${c.id}/place-link`, { unlink: true }), "Link removed") }, "remove link") : null) : null;
  const body = h("div", { class: "body" },
    h("div", { class: "print-only" }, h("h2", {}, `${S.me.agency.name} — Call ${c.call_number}`), h("div", {}, `Printed ${fmt(new Date().toISOString())} by ${S.me.user.username}`)),
    cautionBanner,
    meta,
    h("h3", {}, "Narrative / chronology"), narrBlock,
    h("h3", {}, "Units"), unitsBlock,
    h("h3", {}, "Call details"), df, placeBlock,
    caseNotesBlock(c, d),
    alertBlock,
    sheetBlock,
    callReportsBlock(c, d),
    h("h3", {}, "Persons"), personsBlock,
    h("h3", {}, "Vehicles"), vehiclesBlock,
    prior, closeBlock);
  const drawer = h("aside", { class: "drawer" + (S.view === "board" ? " beside" : ""), id: "drawer" }, head, body);
  const top = $("header.top");
  document.documentElement.style.setProperty("--drawer-top", top ? `${top.getBoundingClientRect().bottom}px` : "0px");
  if (old) old.replaceWith(drawer); else $("#app").append(drawer);
  body.scrollTop = scroll;
}

function recordCell(kind, it) {
  if (!can("rms.view")) return null;
  if (it.record) {
    return h("td", {}, h("a", { href: "#", onclick: (e) => { e.preventDefault(); recordModal(kind, it.record.id); } }, it.record.ref), " ",
      flagChips(it.record.flags));
  }
  return h("td", { class: "no-print" }, can("rms.edit") ? h("button", { class: "small" + ((it.suggest || []).length ? " primary" : ""), onclick: () => linkModal(kind, it) },
    (it.suggest || []).length ? `Match? (${it.suggest.length})` : "Link") : "");
}
function entityBlock(c, kind, items, cells, headers) {
  const withRec = can("rms.view");
  const tbl = h("table", {},
    h("thead", {}, h("tr", {}, headers.map((t) => h("th", {}, t)), withRec ? h("th", {}, "Record") : null, h("th", { class: "no-print" }))),
    h("tbody", {}, items.length ? items.map((it) => h("tr", {}, cells(it).map((v) => h("td", {}, v)), recordCell(kind, it),
      h("td", { class: "no-print" }, can("entity.edit") ? [
        h("button", { class: "small", onclick: () => entityModal(c, kind, it) }, "edit"), " ",
        h("button", { class: "small danger", onclick: () => ask("Remove this record from the call? It stays in the audit history.", { okLabel: "Remove", danger: true })
          .then((ok) => ok && act(() => api("DELETE", `/api/${kind}/${it.id}`), "Removed")) }, "remove")] : null))) :
      h("tr", {}, h("td", { colspan: headers.length + 2, class: "muted" }, "None."))));
  return h("div", {}, tbl, can("entity.edit") ? h("button", { class: "small no-print", style: "margin-top:6px", onclick: () => entityModal(c, kind, null) },
    kind === "persons" ? "+ Add person" : "+ Add vehicle") : null);
}

function entityModal(c, kind, it) {
  const v = it || {};
  const err = h("div", { class: "error" });
  const fields = kind === "persons" ? [
    field("Role *", "role", v.role, { options: S.ref.person_roles, required: true }),
    field("Last name", "last_name", v.last_name, { max: 80 }), field("First name", "first_name", v.first_name, { max: 80 }),
    field("Middle", "middle_name", v.middle_name, { max: 80 }), field("Suffix", "suffix", v.suffix, { max: 10 }),
    field("DOB", "dob", v.dob, { type: "date" }), field("Sex", "sex", v.sex, { options: ["M", "F", "X", "U"] }),
    field("Race", "race", v.race, { max: 20 }), field("Height", "height", v.height, { max: 10 }), field("Weight", "weight", v.weight, { max: 10 }),
    field("Address", "address", v.address, { max: 200, cls: "wide" }), field("City", "city", v.city, { max: 80 }),
    field("State", "state", v.state, { max: 2 }), field("ZIP", "zip", v.zip, { max: 10 }), field("Phone", "phone", v.phone, { max: 40 }),
    field("Operator license #", "dl_number", v.dl_number, { max: 40 }), field("OLN state", "dl_state", v.dl_state, { max: 2 }),
    field("Notes", "notes", v.notes, { textarea: true, max: 2000, cls: "full" }),
  ] : [
    field("Role *", "role", v.role, { options: S.ref.vehicle_roles, required: true }),
    field("Plate", "plate", v.plate, { max: 15 }), field("Plate state", "plate_state", v.plate_state, { max: 2 }),
    field("Year", "year", v.year, { max: 4, inputmode: "numeric" }), field("Make", "make", v.make, { max: 30 }), field("Model", "model", v.model, { max: 40 }),
    field("Style", "style", v.style, { max: 20 }), field("Color", "color", v.color, { max: 30 }), field("VIN", "vin", v.vin, { max: 17, cls: "wide" }),
    field("Notes", "notes", v.notes, { textarea: true, max: 2000, cls: "full" }),
  ];
  const f = h("form", {
    onsubmit: async (e) => {
      e.preventDefault();
      try {
        if (it) await api("PUT", `/api/${kind}/${it.id}`, formData(f));
        else await api("POST", `/api/calls/${c.id}/${kind}`, formData(f));
        closeModal(); toast("Saved"); await refreshAll();
      } catch (ex) { err.textContent = ex.message; }
    },
  }, h("h2", {}, `${it ? "Edit" : "Add"} ${kind === "persons" ? "person" : "vehicle"} — ${c.call_number}`),
    h("div", { class: "grid" }, fields),
    h("div", { class: "row", style: "margin-top:12px" }, h("button", { class: "primary" }, "Save"), h("button", { type: "button", onclick: closeModal }, "Cancel"), err));
  openModal(f);
}

function unitTimesModal(cu) {
  const err = h("div", { class: "error" });
  const f = h("form", {
    onsubmit: async (e) => {
      e.preventDefault();
      try { await api("PUT", `/api/call-units/${cu.id}`, formData(f)); closeModal(); toast("Times updated"); await refreshAll(); }
      catch (ex) { err.textContent = ex.message; }
    },
  }, h("h2", {}, `Correct times — ${cu.unit_code}`),
    h("p", { class: "muted" }, "Use to enter times from paper logs or fix errors. Every change is recorded in the narrative and audit log."),
    h("div", { class: "grid" }, [["Dispatched", "dispatched_at"], ["En route", "enroute_at"], ["On scene", "onscene_at"], ["Transport", "transport_at"], ["Cleared", "cleared_at"]]
      .map(([l, k]) => field(l, k, cu[k], { type: "datetime-local" }))),
    h("div", { class: "row", style: "margin-top:12px" }, h("button", { class: "primary" }, "Save"), h("button", { type: "button", onclick: closeModal }, "Cancel"), err));
  openModal(f);
}

// ---------------------------------------------------------------- search
function searchView() {
  const results = h("div", {});
  const f = h("form", {
    onsubmit: async (e) => {
      e.preventDefault();
      const d = formData(f);
      const qs = new URLSearchParams(Object.entries(d).filter(([, v]) => v)).toString();
      try {
        const r = await api("GET", "/api/calls/search?" + qs);
        results.replaceChildren(h("div", { class: "muted", style: "margin:8px 0" }, `${r.results.length} result(s)${r.more ? " — limit reached, narrow your search" : ""}`),
          h("table", {}, h("thead", {}, h("tr", {}, ["Call #", "Case #", "Received", "Type", "P", "Location", "Caller", "Units", "Status/Disp"].map((t) => h("th", {}, t)))),
            h("tbody", {}, r.results.map((c) => h("tr", { class: "click", onclick: () => openCall(c.id) },
              h("td", { class: "mono" }, c.call_number), h("td", { class: "mono" }, c.case_number || ""), h("td", { class: "mono" }, fmt(c.received_at)),
              h("td", {}, c.call_type), h("td", {}, c.priority), h("td", {}, [c.location_address, c.location_city].filter(Boolean).join(", ")),
              h("td", {}, c.caller_name || ""), h("td", { class: "mono" }, c.units || ""), h("td", {}, c.status === "CLOSED" ? c.disposition : c.status))))));
      } catch (ex) { toast(ex.message, true); }
    },
  },
    h("div", { class: "grid" },
      field("Any text (call #, case #, address, narrative…)", "q", "", { cls: "wide" }),
      field("Address / place", "address", ""), field("Person name", "name", ""), field("Plate", "plate", ""), field("Unit", "unit", ""),
      field("Call type", "call_type", "", { groups: callTypeGroups(true) }),
      field("Status", "status", "", { options: ["PENDING", "ACTIVE", "CLOSED"] }),
      field("Discipline", "discipline", "", { options: [["POLICE", "Police"], ["FIRE", "Fire"], ["EMS", "EMS"]] }),
      field("Received from", "from", "", { type: "datetime-local" }), field("Received to", "to", "", { type: "datetime-local" })),
    h("div", { class: "row", style: "margin-top:8px" }, h("button", { class: "primary" }, "Search"), h("button", { type: "reset" }, "Clear")));
  return h("div", { class: "view" }, h("h2", {}, "Search calls"), f, results);
}

// ---------------------------------------------------------------- primary officer, case notes, work queue
async function officerList() {
  if (!S.officers) S.officers = (await api("GET", "/api/officers")).officers;
  return S.officers;
}
function caseNotesBlock(c, d) {
  const closed = c.status === "CLOSED";
  const po = d.primary_officer;
  const mine = po && po.id === S.me.user.id;
  const canSet = (can("call.edit") && !closed) || can("report.approve");
  const canTake = !mine && (!closed || !po || can("report.approve"));
  const poRow = h("div", { class: "row" }, h("span", { class: "muted" }, "Assigned to:"),
    po ? h("strong", {}, po.name) : h("span", { class: "muted" }, "nobody yet"),
    canTake ? h("button", { class: "small primary no-print", onclick: () =>
      act(() => api("POST", `/api/calls/${c.id}/primary-officer`, { user_id: S.me.user.id }), "Assigned to you") }, "Assign to me") : null);
  if (canSet) {
    const sel = h("select", { style: "width:auto" }, h("option", { value: "" }, po ? "Reassign to…" : "Assign to…"));
    officerList().then((list) => sel.append(...list.map((o) => h("option", { value: o.id }, o.name)))).catch(() => {});
    poRow.append(sel, h("button", { class: "small no-print", onclick: () => sel.value &&
      act(() => api("POST", `/api/calls/${c.id}/primary-officer`, { user_id: Number(sel.value) }), "Assigned") }, "Set"));
    if (po) poRow.append(h("button", { class: "small no-print", onclick: () =>
      act(() => api("POST", `/api/calls/${c.id}/primary-officer`, { user_id: null }), "Assignment cleared") }, "clear"));
  }
  let status = null;
  if (po && c.casework_done_at) {
    status = h("div", { class: "row" }, h("span", {}, `✓ Case notes complete ${fmt(c.casework_done_at)}${d.casework_done_name ? " — " + d.casework_done_name : ""}`),
      mine || can("report.approve") ? h("button", { class: "small no-print", onclick: () =>
        act(() => api("POST", `/api/calls/${c.id}/casework`, { done: false }), "Back in the work queue") }, "Reopen case notes") : null);
  } else if (po && closed) {
    status = h("div", { class: "row" }, h("span", { class: "error" }, `In ${mine ? "your" : po.name + "'s"} work queue: case notes not complete.`),
      mine || can("report.approve") ? h("button", { class: "small primary no-print", onclick: () =>
        ask("Mark the case notes complete? The call leaves the work queue. You can still add notes later.", { okLabel: "Mark complete" })
          .then((ok) => ok && act(() => api("POST", `/api/calls/${c.id}/casework`, { done: true }), "Case notes complete")) }, "Mark case notes complete") : null);
  } else if (po) {
    status = h("div", { class: "muted" }, `When this call is closed it goes to ${mine ? "your" : po.name + "'s"} work queue for case notes.`);
  } else {
    status = h("div", { class: "muted" }, "Writing a report or field note on this call assigns it to you.");
  }
  const notes = d.case_notes || [];
  const noteEl = (n) => {
    const body = h("div", { class: "pre" }, n.text);
    const versions = n.versions || [];
    const hist = h("div", { class: "note-history", style: "display:none" }, versions.map((v) => h("div", {},
      h("div", { class: "muted mono" }, `Version written ${fmt(v.written_at)}, replaced ${fmt(v.replaced_at)}`),
      h("div", { class: "pre" }, v.text))));
    const editBtn = n.user_id === S.me.user.id ? h("button", { class: "small no-print", onclick: () => {
      const ta = h("textarea", { rows: 4, maxlength: 20000 });
      ta.value = n.text;
      const ed = h("div", {}, ta, h("div", { class: "row", style: "margin-top:4px" },
        h("button", { class: "small primary", onclick: () => act(() => api("PUT", `/api/case-notes/${n.id}`, { text: ta.value }), "Case note updated") }, "Save"),
        h("button", { class: "small", onclick: () => ed.replaceWith(body) }, "Cancel"),
        h("span", { class: "muted" }, "The earlier version is kept in the note's history.")));
      body.replaceWith(ed);
      ta.focus();
    } }, "Edit") : null;
    return h("div", { class: "case-note" },
      h("div", { class: "row" }, h("span", { class: "muted mono" }, `${fmt(n.at)}  ${n.full_name}${n.badge ? " #" + n.badge : ""}`),
        n.edited_at ? h("span", { class: "muted" }, `· edited ${fmt(n.edited_at)}`) : null,
        versions.length ? h("a", { href: "#", class: "no-print", onclick: (e) => { e.preventDefault(); hist.style.display = hist.style.display ? "" : "none"; } },
          `history (${versions.length})`) : null,
        h("span", { class: "grow" }), editBtn),
      body, hist);
  };
  const list = notes.length ? h("div", { class: "case-notes" }, notes.map(noteEl)) : h("div", { class: "muted" }, "No case notes yet.");
  let form = null;
  if (can("view")) {
    const ta = h("textarea", { rows: 4, maxlength: 20000, placeholder: "Field note: what you did, who you spoke to, follow-up… (Ctrl+Enter to save)" });
    const save = () => {
      if (!ta.value.trim()) return;
      act(() => api("POST", `/api/calls/${c.id}/case-notes`, { text: ta.value }), "Field note saved");
    };
    ta.addEventListener("keydown", (e) => { if (e.key === "Enter" && e.ctrlKey) { e.preventDefault(); save(); } });
    form = h("div", { class: "no-print", style: "margin-top:6px" }, ta,
      h("div", { class: "row", style: "margin-top:4px" }, h("button", { class: "primary", onclick: save }, "Add field note"),
        h("span", { class: "muted" }, "You can edit only your own notes; earlier versions are kept.")));
  }
  return h("div", {}, h("h3", {}, "Assigned to & field notes"), poRow, status, list, form);
}

function queueView() {
  const st = S.queue || (S.queue = { officer: String(S.me.user.id), show: "open" });
  const supervisor = can("report.approve");
  const tbody = h("tbody", {});
  const info = h("span", { class: "muted" });
  const offSel = h("select", { style: "width:auto", onchange: (e) => { st.officer = e.target.value; load(); } },
    h("option", { value: String(S.me.user.id) }, "My work queue"),
    supervisor ? h("option", { value: "all", selected: st.officer === "all" }, "Everyone") : null);
  if (supervisor) officerList().then((list) => offSel.append(...list.filter((o) => o.id !== S.me.user.id)
    .map((o) => h("option", { value: o.id, selected: st.officer === String(o.id) }, o.name)))).catch(() => {});
  const showSel = h("select", { style: "width:auto", onchange: (e) => { st.show = e.target.value; load(); } },
    h("option", { value: "open", selected: st.show === "open" }, "Waiting for case notes"),
    h("option", { value: "done", selected: st.show === "done" }, "Completed (recent)"));
  const cols = () => ["Call #", "Closed", "Type", "Location", "Disposition", "Case #", "Notes", "Last note"]
    .concat(st.officer === "all" ? ["Assigned to"] : []).concat(st.show === "done" ? ["Completed"] : []);
  const thead = h("thead", {});
  async function load() {
    thead.replaceChildren(h("tr", {}, cols().map((t) => h("th", {}, t))));
    try {
      const r = await api("GET", `/api/workqueue?officer=${encodeURIComponent(st.officer)}&show=${st.show}`);
      tbody.replaceChildren(...(r.items.length ? r.items.map((k) => h("tr", { class: "click", onclick: () => openCall(k.id) },
        h("td", { class: "mono" }, k.call_number),
        h("td", { class: "mono" }, fmt(k.closed_at).slice(0, 16)),
        h("td", {}, discTag(k), " ", k.call_type),
        h("td", {}, [k.location_address || k.location_common || "", k.location_city ? `, ${k.location_city}` : ""]),
        h("td", {}, k.disposition || ""),
        h("td", { class: "mono" }, k.case_number || ""),
        h("td", {}, k.notes ? String(k.notes) : h("span", { class: "error" }, "none")),
        h("td", { class: "mono" }, k.last_note_at ? fmt(k.last_note_at).slice(0, 16) : ""),
        st.officer === "all" ? h("td", {}, k.officer_name) : null,
        st.show === "done" ? h("td", { class: "mono" }, fmt(k.casework_done_at).slice(0, 16)) : null)) :
        [h("tr", {}, h("td", { colspan: cols().length, class: "muted" }, st.show === "open" ? "Nothing waiting. 👍" : "None."))]));
      info.textContent = st.show === "open" ? `${r.items.length} call${r.items.length === 1 ? "" : "s"} waiting for case notes, oldest first` : `${r.items.length} completed`;
    } catch (e) { toast(e.message, true); }
  }
  load();
  return h("div", { class: "view" },
    h("div", { class: "row" }, h("h2", { style: "margin:0" }, "Work queue"), info),
    h("p", { class: "muted" }, "Closed calls assigned to you stay here until you write your notes and click " +
      "“Mark case notes complete” on the call. Use “Assign to me” on a call, or write a report or field note on an unassigned call, to take it."),
    h("div", { class: "row", style: "margin:8px 0" }, offSel, showSel),
    h("table", {}, thead, tbody));
}

// ---------------------------------------------------------------- inactive (closed) calls
const INACTIVE_RANGES = [["24", "Last 24 hours"], ["72", "Last 3 days"], ["168", "Last 7 days"], ["720", "Last 30 days"], ["all", "All closed calls"], ["custom", "Pick dates…"]];
function inactiveView() {
  const st = S.inactive || (S.inactive = { range: "24", disc: S.disc && S.disc !== "ALL" ? S.disc : "", type: "", q: "", from: "", to: "" });
  const PAGE = 100;
  const tbody = h("tbody", {});
  const info = h("span", { class: "muted" });
  const more = h("button", { style: "display:none", onclick: () => load(true) }, "Show more");
  let offset = 0;
  let count = 0;
  const custom = h("span", { class: "row", style: st.range === "custom" ? "" : "display:none" },
    h("input", { type: "datetime-local", value: st.from, style: "width:auto", "aria-label": "From", onchange: (e) => { st.from = e.target.value; load(); } }),
    h("span", { class: "muted" }, "to"),
    h("input", { type: "datetime-local", value: st.to, style: "width:auto", "aria-label": "To", onchange: (e) => { st.to = e.target.value; load(); } }));
  const sel = (key, options, onchange) => h("select", { style: "width:auto", onchange: (e) => { st[key] = e.target.value; if (onchange) onchange(); load(); } },
    options.map(([v, t]) => h("option", { value: v, selected: st[key] === v }, t)));
  const typeSel = h("select", { style: "width:auto", onchange: (e) => { st.type = e.target.value; load(); } },
    h("option", { value: "" }, "All call types"),
    S.ref.call_types.map((t) => h("option", { value: t.code, selected: st.type === t.code }, `${t.code} — ${t.description}`)));
  let timer = null;
  const text = h("input", { type: "search", placeholder: "Filter: call #, address, name, narrative…", value: st.q, style: "width:260px",
    oninput: (e) => { st.q = e.target.value; clearTimeout(timer); timer = setTimeout(load, 400); } });
  const row = (c) => h("tr", { class: "click", onclick: () => openCall(c.id) },
    h("td", { class: "mono" }, c.call_number),
    h("td", { class: "mono hide-sm" }, fmt(c.received_at).slice(0, 16)),
    h("td", {}, discTag(c), " ", c.call_type),
    h("td", {}, [c.location_address || c.location_common || "", c.location_city ? `, ${c.location_city}` : ""]),
    h("td", { class: "mono" }, c.units || ""),
    h("td", { class: "mono hide-sm" }, c.closed_at ? fmt(c.closed_at).slice(0, 16) : ""),
    h("td", {}, c.disposition || ""),
    h("td", { class: "hide-sm" }, c.primary_officer || ""),
    h("td", { class: "mono hide-sm" }, c.case_number || ""));
  async function load(append = false) {
    custom.style.display = st.range === "custom" ? "" : "none";
    if (!append) { offset = 0; count = 0; }
    const qs = new URLSearchParams({ status: "CLOSED", limit: PAGE, offset });
    if (st.range === "custom") {
      if (st.from) qs.set("from", new Date(st.from).toISOString());
      if (st.to) qs.set("to", new Date(st.to).toISOString());
    } else if (st.range !== "all") {
      qs.set("from", new Date(Date.now() - Number(st.range) * 3600000).toISOString());
    }
    if (st.disc) qs.set("discipline", st.disc);
    if (st.type) qs.set("call_type", st.type);
    if (st.q.trim()) qs.set("q", st.q.trim());
    try {
      const r = await api("GET", "/api/calls/search?" + qs);
      if (!append) tbody.replaceChildren();
      tbody.append(...r.results.map(row));
      count += r.results.length;
      offset += r.results.length;
      if (!count) tbody.replaceChildren(h("tr", {}, h("td", { colspan: 9, class: "muted" }, "No closed calls match.")));
      info.textContent = `${count}${r.more ? "+" : ""} closed call${count === 1 ? "" : "s"}, newest first`;
      more.style.display = r.more ? "" : "none";
    } catch (e) { toast(e.message, true); }
  }
  load();
  return h("div", { class: "view" },
    h("div", { class: "row" }, h("h2", { style: "margin:0" }, "Inactive calls"), info),
    h("div", { class: "row", style: "margin:8px 0" },
      sel("range", INACTIVE_RANGES), custom,
      sel("disc", [["", "All departments"], ["POLICE", "Police"], ["FIRE", "Fire"], ["EMS", "EMS"]]),
      typeSel, text),
    h("table", {}, h("thead", {}, h("tr", {}, ["Call #", "Received", "Type", "Location", "Units", "Closed", "Disposition", "Assigned to", "Case #"]
      .map((t, i) => h("th", { class: [1, 5, 7, 8].includes(i) ? "hide-sm" : "" }, t)))), tbody),
    h("div", { class: "row", style: "margin-top:8px" }, more));
}

// ---------------------------------------------------------------- admin
function adminView() {
  const root = h("div", { class: "view" });
  const tabs = [];
  if (can("admin")) tabs.push(["users", "Users"]);
  if (can("unit.manage")) tabs.push(["units", "Units"]);
  if (can("admin")) tabs.push(["call_types", "Call types"], ["dispositions", "Dispositions"]);
  S.adminTab = S.adminTab && tabs.some(([t]) => t === S.adminTab) ? S.adminTab : tabs[0][0];
  const content = h("div", {});
  const tabBar = h("div", { class: "row", style: "margin-bottom:12px" }, tabs.map(([t, l]) =>
    h("button", { class: S.adminTab === t ? "primary" : "", onclick: () => { S.adminTab = t; root.replaceWith(adminView()); } }, l)));
  root.append(tabBar, content);
  const load = { users: adminUsers, units: adminUnits, call_types: () => adminRef("call-types", true), dispositions: () => adminRef("dispositions", false) }[S.adminTab];
  load().then((el) => content.replaceChildren(el)).catch((e) => toast(e.message, true));
  return root;
}
function rerenderAdmin() { const v = $("#main .view"); if (v) v.replaceWith(adminView()); }

async function adminUsers() {
  const { users } = await api("GET", "/api/admin/users");
  const err = h("div", { class: "error" });
  const f = h("form", {
    onsubmit: async (e) => {
      e.preventDefault();
      try { await api("POST", "/api/admin/users", formData(f)); toast("User created. Give them the temporary password; they must change it at first sign-in."); rerenderAdmin(); }
      catch (ex) { err.textContent = ex.message; }
    },
  }, h("h3", {}, "Add user"), h("div", { class: "grid" },
    field("Username *", "username", "", { required: true, max: 64 }), field("Full name *", "full_name", "", { required: true, max: 100 }),
    field("Badge #", "badge", "", { max: 20 }), field("Role *", "role", "dispatcher", { options: S.ref.roles, blank: false }),
    h("label", {}, "Temporary password *", h("input", { name: "password", type: "text", required: true, autocomplete: "off" }))),
    h("div", { class: "row", style: "margin-top:8px" }, h("button", { class: "primary" }, "Create user"), err));
  const doAct = (u, body, msg) => act(() => api("PUT", `/api/admin/users/${u.id}`, body), msg).then(rerenderAdmin);
  const tbl = h("table", {}, h("thead", {}, h("tr", {}, ["Username", "Name", "Badge", "Role", "MFA", "Status", "Last login", ""].map((t) => h("th", {}, t)))),
    h("tbody", {}, users.map((u) => {
      const roleSel = h("select", { onchange: () => doAct(u, { action: "update", role: roleSel.value }, "Role updated") },
        S.ref.roles.map((r) => h("option", { value: r, selected: r === u.role }, r)));
      return h("tr", {},
        h("td", { class: "mono" }, u.username), h("td", {}, u.full_name), h("td", {}, u.badge || ""), h("td", {}, roleSel),
        h("td", {}, u.totp_enabled ? "on" : h("span", { class: "muted" }, "off")),
        h("td", {}, !u.active ? h("span", { class: "error" }, "disabled") : u.locked ? h("span", { class: "error" }, "LOCKED") : u.must_change_pw ? "temp pw" : "active"),
        h("td", { class: "mono" }, fmtShort(u.last_login_at)),
        h("td", { class: "row" },
          h("button", { class: "small", onclick: () => ask(`Reset password for ${u.username}`, { input: { label: "New temporary password" }, okLabel: "Reset password" })
            .then((pw) => pw && doAct(u, { action: "reset_password", password: pw }, "Password reset")) }, "reset pw"),
          u.locked ? h("button", { class: "small", onclick: () => doAct(u, { action: "unlock" }, "Unlocked") }, "unlock") : null,
          u.totp_enabled ? h("button", { class: "small", onclick: () => ask(`Reset two-factor for ${u.username}? They will re-enroll at next sign-in.`, { okLabel: "Reset", danger: true })
            .then((ok) => ok && doAct(u, { action: "reset_mfa" }, "MFA reset")) }, "reset MFA") : null,
          h("button", { class: "small" + (u.active ? " danger" : ""), onclick: () => doAct(u, { action: "update", active: !u.active }, u.active ? "Disabled" : "Enabled") }, u.active ? "disable" : "enable")));
    })));
  return h("div", {}, tbl, f);
}

async function adminUnits() {
  const { units } = await api("GET", "/api/admin/units");
  const err = h("div", { class: "error" });
  const f = h("form", {
    onsubmit: async (e) => {
      e.preventDefault();
      try { await api("POST", "/api/admin/units", formData(f)); toast("Unit added"); S.seq = null; await refreshBoard(); rerenderAdmin(); }
      catch (ex) { err.textContent = ex.message; }
    },
  }, h("h3", {}, "Add unit"), h("div", { class: "grid" },
    field("Unit code * (e.g. 1A21, CAR3)", "unit_code", "", { required: true, max: 15 }), field("Description", "description", "", { max: 100 }),
    field("Type", "unit_type", "PATROL", { groups: ["POLICE", "FIRE", "EMS"].map((d) => [DISC_LABEL[d],
      S.ref.unit_types.filter((t) => (S.ref.unit_type_discipline || {})[t] === d)]), blank: false })),
    h("div", { class: "row", style: "margin-top:8px" }, h("button", { class: "primary" }, "Add unit"), err));
  const tbl = h("table", {}, h("thead", {}, h("tr", {}, ["Code", "Description", "Type", "Discipline", "Status", "Active", ""].map((t) => h("th", {}, t)))),
    h("tbody", {}, units.map((u) => h("tr", {},
      h("td", { class: "mono" }, u.unit_code), h("td", {}, u.description || ""), h("td", {}, label(u.unit_type)), h("td", {}, discTag(u)), h("td", {}, label(u.status)),
      h("td", {}, u.active ? "yes" : "no"),
      h("td", {}, h("button", { class: "small", onclick: () => act(() => api("PUT", `/api/admin/units/${u.id}`, { active: !u.active }), "Updated").then(rerenderAdmin) }, u.active ? "deactivate" : "activate"),
        " ", h("button", { class: "small", onclick: () => unitHistoryModal(u) }, "history"))))));
  return h("div", {}, tbl, f);
}

async function unitHistoryModal(u) {
  const { history } = await api("GET", `/api/units/${u.id}/history`);
  openModal(h("div", {}, h("h2", {}, `Status history — ${u.unit_code}`),
    h("table", {}, h("tbody", {}, history.map((x) => h("tr", {}, h("td", { class: "mono" }, fmt(x.at)), h("td", {}, label(x.status)), h("td", { class: "mono" }, x.call_number || ""), h("td", {}, x.note || ""))))),
    h("button", { style: "margin-top:10px", onclick: closeModal }, "Close")));
}

async function adminRef(path, withPrio) {
  const { items } = await api("GET", `/api/admin/${path}`);
  const save = async (body) => { await act(() => api("POST", `/api/admin/${path}`, body), "Saved"); S.ref = await api("GET", "/api/reference"); rerenderAdmin(); };
  const err = h("div", { class: "error" });
  const f = h("form", { onsubmit: (e) => { e.preventDefault(); save(formData(f)); } },
    h("h3", {}, "Add / update (same code overwrites)"),
    h("div", { class: "grid" }, field("Code *", "code", "", { required: true, max: 20 }), field("Description *", "description", "", { required: true, max: 100, cls: "wide" }),
      withPrio ? field("Default priority", "default_priority", 3, { options: S.ref.priorities, blank: false }) : null,
      withPrio ? field("Discipline", "discipline", "POLICE", { options: [["POLICE", "Police"], ["FIRE", "Fire"], ["EMS", "EMS"]], blank: false }) : null),
    h("div", { class: "row", style: "margin-top:8px" }, h("button", { class: "primary" }, "Save"), err));
  const tbl = h("table", {}, h("thead", {}, h("tr", {}, ["Code", "Description", withPrio ? "Default P" : null, withPrio ? "Discipline" : null, "Active", ""].filter(Boolean).map((t) => h("th", {}, t)))),
    h("tbody", {}, items.map((x) => h("tr", {}, h("td", { class: "mono" }, x.code), h("td", {}, x.description), withPrio ? h("td", {}, x.default_priority) : null, withPrio ? h("td", {}, discTag(x)) : null,
      h("td", {}, x.active ? "yes" : "no"),
      h("td", {}, h("button", { class: "small", onclick: () => save({ ...x, active: !x.active }) }, x.active ? "deactivate" : "activate"))))));
  return h("div", {}, tbl, f);
}

// ---------------------------------------------------------------- audit
function auditView() {
  const out = h("div", {});
  const f = h("form", {
    onsubmit: async (e) => {
      e.preventDefault();
      const qs = new URLSearchParams(Object.entries(formData(f)).filter(([, v]) => v)).toString();
      try {
        const r = await api("GET", "/api/audit?" + qs);
        out.replaceChildren(
          h("p", { class: r.chain_ok ? "" : "error" }, r.chain_ok ? `✔ Audit chain verified (${r.chain_rows} entries, no tampering detected).` :
            `✖ AUDIT CHAIN BROKEN at entry ${r.chain_first_bad_id}. Notify your administrator / CJIS TAC.`),
          h("table", {}, h("thead", {}, h("tr", {}, ["#", "Time", "User", "IP", "Action", "Entity", "Detail"].map((t) => h("th", {}, t)))),
            h("tbody", {}, r.entries.map((x) => h("tr", {}, h("td", { class: "mono" }, x.id), h("td", { class: "mono" }, fmt(x.at)), h("td", {}, x.username || ""),
              h("td", { class: "mono" }, x.ip || ""), h("td", {}, x.action), h("td", {}, x.entity ? `${x.entity} ${x.entity_id || ""}` : ""),
              h("td", { class: "mono", style: "font-size:11px;word-break:break-all" }, x.detail || ""))))));
      } catch (ex) { toast(ex.message, true); }
    },
  }, h("div", { class: "grid" }, field("Username", "username", ""), field("Action", "action", "", { placeholder: "e.g. LOGIN_FAIL, CALL_VIEW" }),
    field("Entity", "entity", "", { options: ["call", "unit", "user", "person", "vehicle", "export"] }), field("Entity id", "entity_id", ""),
    field("Max rows", "limit", "200")),
  h("div", { class: "row", style: "margin-top:8px" }, h("button", { class: "primary" }, "Load audit log")));
  setTimeout(() => f.requestSubmit(), 0);
  return h("div", { class: "view" }, h("h2", {}, "Audit log"), f, out);
}

// ---------------------------------------------------------------- export
// ---------------------------------------------------------------- import interim paper forms
function fileBase64(file) {
  return new Promise((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(String(r.result).split(",", 2)[1] || "");
    r.onerror = () => reject(new Error(`Couldn't read ${file.name}.`));
    r.readAsDataURL(file);
  });
}
function importView() {
  const list = h("div", {});
  const hist = h("div", {}, h("span", { class: "muted" }, "Loading…"));
  const pending = [];
  const importAll = h("button", { class: "primary", disabled: true, onclick: async () => {
    importAll.disabled = true;
    for (const p of pending.filter((x) => x.ready && !x.done)) await p.commit();
    loadHistory();
  } }, "Import all ready files");
  const updateImportBtn = () => { importAll.disabled = !pending.some((x) => x.ready && !x.done); };
  const input = h("input", { type: "file", accept: "application/pdf,.pdf", multiple: true, style: "width:auto", onchange: async () => {
    for (const file of [...input.files]) {
      const card = h("div", { class: "sub" }, h("strong", {}, file.name), h("span", { class: "muted" }, "  checking…"));
      list.prepend(card);
      const item = { ready: false, done: false };
      pending.push(item);
      let data;
      try {
        if (file.size > 20000000) throw new Error("That file is too large.");
        data = await fileBase64(file);
        const r = await api("POST", "/api/import/forms", { filename: file.name, data, commit: false });
        const p = r.preview;
        const status = h("span", {});
        item.commit = async () => {
          try {
            const c = await api("POST", "/api/import/forms", { filename: file.name, data, commit: true });
            item.done = true;
            status.replaceChildren(h("strong", {}, "✓ Imported as call "),
              h("a", { href: "#", onclick: (e) => { e.preventDefault(); openCall(c.call_id); } }, c.call_number),
              c.arrests && c.arrests.length ? ` (arrest ${c.arrests.join(", ")})` : "");
          } catch (e) { status.replaceChildren(h("span", { class: "error" }, e.message)); }
          updateImportBtn();
        };
        item.ready = true;
        const btn = h("button", { class: "small primary", onclick: () => { btn.remove(); item.commit().then(loadHistory); } }, "Import this file");
        status.replaceChildren(btn);
        const t = (iso) => iso ? fmt(iso) : "—";
        card.replaceChildren(
          h("div", { class: "row" }, h("strong", {}, file.name), h("span", { class: "badge" }, p.form), h("span", { class: "grow" }), status),
          h("table", {}, h("tbody", {},
            h("tr", {}, h("td", { class: "muted" }, "Call type"), h("td", {}, `${p.call_type}${p.type_text ? ` (form said: ${p.type_text})` : ""}`)),
            h("tr", {}, h("td", { class: "muted" }, "Received"), h("td", {}, t(p.received_at))),
            h("tr", {}, h("td", { class: "muted" }, "Location"), h("td", {}, p.location || "—")),
            p.case_number ? h("tr", {}, h("td", { class: "muted" }, "Case #"), h("td", { class: "mono" }, p.case_number)) : null,
            h("tr", {}, h("td", { class: "muted" }, "Units"), h("td", {}, p.units.length ? p.units.map((u) =>
              `${u.code}${u.officer ? ` (${u.officer})` : ""}${u.exists ? "" : " — new, added as inactive"}`).join("; ") : "—")),
            p.persons.length ? h("tr", {}, h("td", { class: "muted" }, "People"), h("td", {}, p.persons.map((x) => `${x.name} (${x.role.toLowerCase()})`).join("; "))) : null,
            p.vehicles.length ? h("tr", {}, h("td", { class: "muted" }, "Vehicles"), h("td", {}, p.vehicles.map((x) => [x.plate, x.state, x.desc].filter(Boolean).join(" ")).join("; "))) : null,
            p.arrests.length ? h("tr", {}, h("td", { class: "muted" }, "Arrests"), h("td", {}, p.arrests.map((x) => `${x.name}${x.offense ? ` — ${x.offense}` : ""}`).join("; "))) : null,
            h("tr", {}, h("td", { class: "muted" }, "Closed"), h("td", {}, `${t(p.closed_at)} — ${p.disposition}`)),
            h("tr", {}, h("td", { class: "muted" }, "Notes"), h("td", {}, `${p.notes} timeline entr${p.notes === 1 ? "y" : "ies"}; all ${p.fields} form boxes are kept word-for-word in the call narrative`)))),
          h("div", { class: "error" }, p.warnings.map((w) => h("div", {}, "⚠ " + w))));
      } catch (e) {
        card.replaceChildren(h("strong", {}, file.name), " ", h("span", { class: "error" }, e.message));
      }
      updateImportBtn();
    }
    input.value = "";
  } });
  function loadHistory() {
    api("GET", "/api/import/history").then((r) => {
      hist.replaceChildren(r.imports.length ? h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, "Imported"), h("th", {}, "File"), h("th", {}, "Form"), h("th", {}, "Call"), h("th", {}, "By"))),
        h("tbody", {}, r.imports.map((x) => h("tr", { class: "click", onclick: () => openCall(x.call_id) },
          h("td", { class: "mono" }, fmt(x.imported_at)), h("td", {}, x.filename), h("td", {}, x.form), h("td", { class: "mono" }, x.call_number), h("td", {}, x.username || ""))))) :
        h("div", { class: "muted" }, "Nothing imported yet."));
    }).catch((e) => hist.replaceChildren(h("span", { class: "error" }, e.message)));
  }
  loadHistory();
  return h("div", { class: "view" },
    h("h2", {}, "Import interim call sheets"),
    h("p", { class: "muted" }, "Choose the filled-in PDF call sheets used while Valcour was down (MPD Call Sheet, Traffic Stop, Fire, EMS). " +
      "Each one is checked first and shown below; nothing is saved until you click Import. Each sheet becomes a closed call with its " +
      "times, units, people, vehicles and arrests, and a copy of every box on the form goes into the call's narrative. " +
      "The same file can't be imported twice."),
    h("div", { class: "row" }, input, importAll),
    list,
    h("h3", {}, "Already imported"), hist);
}

function exportView() {
  const f = h("form", {
    onsubmit: (e) => {
      e.preventDefault();
      const d = formData(f);
      const qs = new URLSearchParams(Object.entries(d).filter(([, v]) => v)).toString();
      if (DEMO) { toast("Downloads are turned off in the demo. In the real system this saves a ZIP of every record."); return; }
      window.location.href = "/api/export" + (qs ? "?" + qs : "");
      toast("Export started — check your downloads.");
    },
  }, h("div", { class: "grid" }, field("Calls received from (optional)", "from", "", { type: "datetime-local" }),
    field("Calls received to (optional)", "to", "", { type: "datetime-local" })),
  h("div", { class: "row", style: "margin-top:8px" }, h("button", { class: "primary" }, "Download export (.zip)")));
  const arch = h("div", { class: "sub" }, h("span", { class: "muted" }, "Loading archive status…"));
  api("GET", "/api/archive/status").then((st) => {
    if (!st.enabled) {
      arch.replaceChildren(h("strong", {}, "Call archive folder: not configured."),
        h("div", { class: "muted" }, "Set [archive] dir in config.ini (for example I:\\CAD\\Calls) to keep a copy of every call on a network drive."));
      return;
    }
    arch.replaceChildren(
      h("div", {}, h("strong", {}, "Call archive folder: "), h("span", { class: "mono" }, st.dir)),
      h("div", { class: st.last_error ? "error" : "" }, st.last_error ? `Problem: ${st.last_error} — will retry automatically.` :
        `Last successful copy: ${st.last_ok ? fmt(st.last_ok) : "not yet"}.`),
      h("div", {}, `${st.calls_total} calls total · ${st.calls_not_yet_archived} waiting to be copied · ${st.written_total} files written since server start`),
      h("button", { class: "small", style: "margin-top:6px", onclick: () => act(() => api("POST", "/api/archive/run"), "Archive copy started").then(() => setTimeout(() => setView("export"), 1500)) }, "Copy now"));
  }).catch((e) => arch.replaceChildren(h("span", { class: "error" }, e.message)));
  const pager = h("div", { class: "sub" }, h("span", { class: "muted" }, "Loading Active911 status…"));
  api("GET", "/api/alerts/status").then((st) => {
    if (!st.enabled) {
      pager.replaceChildren(h("strong", {}, "Active911 paging: off."),
        h("div", { class: "muted" }, st.config_problem ? `Configuration problem: ${st.config_problem}` : "Set up in config.ini [active911] (IT)."));
      return;
    }
    pager.replaceChildren(h("div", {}, h("strong", {}, "Active911 paging: on "), `for ${st.disciplines.map((d) => DISC_LABEL[d]).join(", ")}.`),
      h("div", {}, `${st.sent} sent · ${st.pending} waiting · `, h("span", { class: st.failed ? "error" : "" }, `${st.failed} failed`),
        st.last_sent ? ` · last sent ${fmt(st.last_sent)}` : ""),
      st.last_error ? h("div", { class: "error" }, `Last problem: ${st.last_error}`) : null);
  }).catch((e) => pager.replaceChildren(h("span", { class: "error" }, e.message)));
  const today = new Date();
  const dayInput = h("input", { type: "date", id: "daily-date", value: `${today.getFullYear()}-${pad(today.getMonth() + 1)}-${pad(today.getDate())}` });
  const daily = h("div", { class: "sub" },
    h("h3", { style: "margin-top:0" }, "Daily call log (PDF)"),
    h("div", { class: "row" }, h("label", {}, "Day", dayInput),
      h("button", { class: "primary", style: "align-self:flex-end", onclick: () => {
        if (!dayInput.value) return;
        window.location.href = "/api/export/daily-pdf?date=" + encodeURIComponent(dayInput.value);
        toast("Downloading the daily call log…");
      } }, "Download PDF")),
    h("div", { class: "muted" }, "Lists every call received that day with units, on-scene and closed times, and dispositions."));
  const nf = h("form", { onsubmit: (e) => {
    e.preventDefault();
    if (DEMO) { toast("Downloads are turned off in the demo."); return; }
    const qs = new URLSearchParams(Object.entries(formData(nf)).filter(([, v]) => v)).toString();
    window.location.href = "/api/nibrs/export" + (qs ? "?" + qs : "");
  } }, h("div", { class: "row" }, field("Incidents from", "from", "", { type: "datetime-local" }), field("to", "to", "", { type: "datetime-local" }),
    h("button", { class: "primary", style: "align-self:flex-end" }, "Download NIBRS data")));
  const nibrsBox = can("nibrs") ? h("div", { class: "sub" }, h("h3", { style: "margin-top:0" }, "NIBRS crime data"),
    h("div", { class: "muted" }, "Approved reports (Group A incidents) and Group B arrests, in FBI NIBRS codes, for the state's incident-based reporting program. Structured data for the state or a vendor to load — not a certified submission file."),
    nf) : null;
  return h("div", { class: "view" }, h("h2", {}, "Export data"), arch, pager, daily, nibrsBox,
    h("p", {}, "Downloads every call, narrative entry, unit time, person, vehicle, unit status change, and the audit log as JSON and CSV — " +
      "for import into Valcour when it returns or into a replacement system. Leave the dates blank to export everything."),
    h("p", { class: "muted" }, "The export contains criminal justice information. Store it only on agency-controlled, encrypted media. The export itself is recorded in the audit log."),
    f);
}

// ---------------------------------------------------------------- account
function accountModal() {
  const err = h("div", { class: "error" });
  const f = h("form", {
    onsubmit: async (e) => {
      e.preventDefault();
      const d = formData(f);
      if (d.new_password !== d.confirm) { err.textContent = "Passwords do not match."; return; }
      try { await api("POST", "/api/me/password", { current_password: d.current_password, new_password: d.new_password }); toast("Password changed"); closeModal(); }
      catch (ex) { err.textContent = ex.message; }
    },
  }, h("h3", {}, "Change password"), h("div", { class: "grid" },
    h("label", {}, "Current", h("input", { type: "password", name: "current_password", required: true, autocomplete: "current-password" })),
    h("label", {}, "New", h("input", { type: "password", name: "new_password", required: true, autocomplete: "new-password" })),
    h("label", {}, "Confirm", h("input", { type: "password", name: "confirm", required: true, autocomplete: "new-password" }))),
  h("div", { class: "row", style: "margin-top:8px" }, h("button", { class: "primary" }, "Change password"), err));
  openModal(h("div", {}, h("h2", {}, `Account — ${S.me.user.username}`),
    h("p", { class: "muted" }, `Role: ${S.me.user.role}. Two-factor: ${S.me.user.totp_enabled ? "enabled" : "not enabled"}. Version ${S.me.version}.`),
    f, !S.me.user.totp_enabled ? h("div", {}, h("h3", {}, "Two-factor sign-in"), mfaSetupBlock(async () => { closeModal(); await boot(); })) : null,
    h("div", { style: "margin-top:12px" }, h("button", { onclick: closeModal }, "Close"))));
}

// ---------------------------------------------------------------- keyboard
document.addEventListener("keydown", (e) => {
  if (!S.me) return;
  if (e.key === "F2") { e.preventDefault(); newCallModal(); }
  else if (e.key === "Escape") { if ($("#modal")) closeModal(); else if (S.callId) closeDrawer(); }
});
window.addEventListener("beforeunload", (e) => {
  const t = document.querySelector("#drawer textarea");
  if (t && t.value.trim()) { e.preventDefault(); e.returnValue = ""; }
});

boot();

// ---------------------------------------------------------------- records (RMS)
const RMS = {
  persons: { title: "People", one: "person", prefix: "P", flags: () => S.ref.person_flags || [] },
  places: { title: "Places", one: "place", prefix: "L", flags: () => S.ref.place_flags || [] },
  vehicles: { title: "Vehicles", one: "vehicle", prefix: "V", flags: () => S.ref.vehicle_flags || [] },
};
function flagChips(flags) {
  return (flags || []).length ? h("span", { class: "flags" }, flags.map((f) => h("span", { class: "flag" }, label(f)))) : null;
}
function recordFields(kind, r) {
  r = r || {};
  if (kind === "persons") {
    return [
      field("Last name *", "last_name", r.last_name, { required: true, max: 80 }), field("First name", "first_name", r.first_name, { max: 80 }),
      field("Middle", "middle_name", r.middle_name, { max: 80 }), field("Suffix", "suffix", r.suffix, { max: 10 }),
      field("Date of birth", "dob", r.dob, { type: "date" }), field("Sex", "sex", r.sex, { options: ["M", "F", "X", "U"] }),
      field("Race", "race", r.race, { max: 20 }), field("Height", "height", r.height, { max: 10 }), field("Weight", "weight", r.weight, { max: 10 }),
      field("Hair", "hair", r.hair, { max: 20 }), field("Eyes", "eyes", r.eyes, { max: 20 }),
      field("Address", "address", r.address, { max: 200, cls: "wide" }), field("City", "city", r.city, { max: 80 }),
      field("State", "state", r.state, { max: 2 }), field("ZIP", "zip", r.zip, { max: 10 }),
      field("Phone", "phone", r.phone, { max: 40 }), field("Email", "email", r.email, { max: 120 }),
      field("Operator license #", "dl_number", r.dl_number, { max: 40 }), field("OLN state", "dl_state", r.dl_state, { max: 2 }),
      field("Aliases / nicknames", "aliases", r.aliases, { max: 300, cls: "wide" }),
      field("Scars, marks, tattoos", "marks", r.marks, { max: 500, cls: "full" }),
    ];
  }
  if (kind === "places") {
    return [
      field("Address *", "address", r.address, { required: true, max: 200, cls: "wide" }), field("City", "city", r.city, { max: 80 }),
      field("State", "state", r.state, { max: 2 }), field("ZIP", "zip", r.zip, { max: 10 }),
      field("Business / common name", "name", r.name, { max: 150, cls: "wide" }),
      field("Type", "place_type", r.place_type || "OTHER", { options: S.ref.place_types || ["OTHER"], blank: false }),
      field("Contact / keyholder", "contact_name", r.contact_name, { max: 150 }), field("Contact phone", "contact_phone", r.contact_phone, { max: 40 }),
    ];
  }
  return [
    field("Plate", "plate", r.plate, { max: 15 }), field("Plate state", "plate_state", r.plate_state, { max: 2 }),
    field("VIN", "vin", r.vin, { max: 17, cls: "wide" }), field("Year", "year", r.year, { max: 4, inputmode: "numeric" }),
    field("Make", "make", r.make, { max: 30 }), field("Model", "model", r.model, { max: 40 }), field("Style", "style", r.style, { max: 20 }),
    field("Color", "color", r.color, { max: 30 }),
    field("Owner (person record number, e.g. P-12)", "owner_ref", r.owner_person_id ? `P-${r.owner_person_id}` : "", { max: 12 }),
  ];
}
function flagBoxes(kind, current) {
  const set = new Set((current || "").split(",").filter(Boolean));
  return h("fieldset", { class: "flagset" }, h("legend", {}, kind === "places" ? "Premise hazards" : "Caution flags"),
    h("div", { class: "row" }, RMS[kind].flags().map((f) => h("label", { class: "check" },
      h("input", { type: "checkbox", name: "flg_" + f, checked: set.has(f) }), label(f)))));
}
function recordBody(kind, form) {
  const d = formData(form);
  const body = {};
  const flags = [];
  for (const [k, v] of Object.entries(d)) {
    if (k.startsWith("flg_")) { if (v) flags.push(k.slice(4)); } else if (k === "owner_ref") {
      body.owner_person_id = v ? Number(String(v).replace(/[^0-9]/g, "")) || null : null;
    } else body[k] = v;
  }
  body.flags = flags;
  return body;
}
function recordForm(kind, r, onSave, extra) {
  const err = h("div", { class: "error" });
  const f = h("form", {
    onsubmit: async (e) => {
      e.preventDefault();
      try { await onSave(recordBody(kind, f)); } catch (ex) { err.textContent = ex.message; }
    },
  },
    h("div", { class: "grid" }, recordFields(kind, r)),
    flagBoxes(kind, r && r.flags),
    h("div", { class: "grid" }, field(kind === "places" ? "Hazard details" : "Caution details", "flag_note", r && r.flag_note, { max: 500, cls: "full" }),
      field("Notes", "notes", r && r.notes, { textarea: true, rows: 3, max: 4000, cls: "full" })),
    h("div", { class: "row", style: "margin-top:10px" }, can("rms.edit") ? h("button", { class: "primary" }, r ? "Save changes" : `Create ${RMS[kind].one} record`) : null,
      h("button", { type: "button", onclick: closeModal }, "Close"), extra || null, err));
  if (!can("rms.edit")) for (const el of f.elements) if (el.type !== "button") el.disabled = true;
  return f;
}
async function recordModal(kind, id) {
  let d;
  try { d = await api("GET", `/api/rms/${kind}/${id}`); } catch (e) { toast(e.message, true); return; }
  const r = d.record;
  const flags = (r.flags || "").split(",").filter(Boolean);
  const hist = h("table", {}, h("thead", {}, h("tr", {}, ["Call #", "Received", "Type", kind === "places" ? "Location" : "Role", "Disp / status"].map((t) => h("th", {}, t)))),
    h("tbody", {}, d.history.length ? d.history.map((x) => h("tr", { class: "click", onclick: () => { closeModal(); openCall(x.id); } },
      h("td", { class: "mono" }, x.call_number), h("td", { class: "mono" }, fmtShort(x.received_at)), h("td", {}, discTag(x), " ", x.call_type),
      h("td", {}, kind === "places" ? (x.location_address || "") : label(x.role || "")), h("td", {}, x.disposition || x.status)))
      : h("tr", {}, h("td", { colspan: 5, class: "muted" }, "No calls linked yet."))));
  const toggle = can("rms.edit") ? h("button", { type: "button", class: r.active ? "danger" : "", onclick: () =>
    ask(r.active ? "Mark this record inactive (for example, a duplicate)? It stays in history and can be reactivated." : "Reactivate this record?", { okLabel: r.active ? "Mark inactive" : "Reactivate" })
      .then((ok) => ok && act(() => api("PUT", `/api/rms/${kind}/${id}`, { active: !r.active }), "Updated").then(() => recordModal(kind, id))) },
    r.active ? "Mark inactive" : "Reactivate") : null;
  const form = recordForm(kind, r, async (body) => {
    body.version = r.version;
    await api("PUT", `/api/rms/${kind}/${id}`, body); toast("Record saved"); await refreshAll(); recordModal(kind, id);
  }, toggle);
  openModal(h("div", {},
    h("div", { class: "row" }, h("h2", { style: "margin:0" }, `${d.ref}  ${d.description}`), r.active ? null : h("span", { class: "badge b-CLOSED" }, "INACTIVE")),
    flags.length ? h("div", { class: "caution-banner", role: "alert" }, h("strong", {}, "⚠ " + flags.map(label).join(", ")), r.flag_note ? ` — ${r.flag_note}` : "") : null,
    d.owner ? h("div", {}, "Owner: ", h("a", { href: "#", onclick: (e) => { e.preventDefault(); recordModal("persons", d.owner.id); } }, `${d.owner.ref} ${d.owner.description}`), " ", flagChips(d.owner.flags)) : null,
    d.vehicles && d.vehicles.length ? h("div", {}, "Vehicles: ", d.vehicles.map((v) => h("span", {}, h("a", { href: "#", onclick: (e) => { e.preventDefault(); recordModal("vehicles", v.id); } }, `${v.ref} ${v.description}`), " ", flagChips(v.flags), " "))) : null,
    d.reports && d.reports.length ? [h("h3", {}, `Reports (${d.reports.length})`), h("table", {}, h("tbody", {}, d.reports.map((x) =>
      h("tr", { class: "click", onclick: () => reportModal(x.id) }, h("td", { class: "mono" }, x.report_number), h("td", {}, x.title || ""),
        h("td", {}, label(x.role || "")), h("td", {}, statusBadge(x.status))))))] : null,
    d.arrests && d.arrests.length ? [h("h3", {}, `Arrests (${d.arrests.length})`), h("table", {}, h("tbody", {}, d.arrests.map((x) =>
      h("tr", { class: "click", onclick: () => arrestModal(x.id) }, h("td", { class: "mono" }, x.arrest_number), h("td", { class: "mono" }, fmtShort(x.arrested_at)),
        h("td", {}, x.charges || "")))))] : null,
    d.property && d.property.length ? [h("h3", {}, `Property owned (${d.property.length})`), h("table", {}, h("tbody", {}, d.property.map((x) =>
      h("tr", { class: "click", onclick: () => propertyModal(x.id) }, h("td", { class: "mono" }, x.item_number), h("td", {}, x.description), h("td", {}, label(x.status))))))] : null,
    h("h3", {}, `Call history (${d.history.length})`), hist,
    h("h3", {}, "Details"), form));
}
function newRecordModal(kind) {
  openModal(h("div", {}, h("h2", {}, `New ${RMS[kind].one} record`),
    recordForm(kind, null, async (body) => {
      const r = await api("POST", `/api/rms/${kind}`, body);
      toast(`${r.ref} created`); recordModal(kind, r.id);
    })));
}
function linkModal(kind, it) {
  const results = h("div", {});
  const pick = (rec) => act(() => api("POST", `/api/${kind}/${it.id}/link`, { rms_id: rec.id }), `Linked to ${rec.ref}`).then(closeModal);
  const list = (rows, empty) => rows.length ? h("table", {}, h("tbody", {}, rows.map((r) => h("tr", {},
    h("td", { class: "mono" }, r.ref), h("td", {}, r.description, " ", flagChips(r.flags)),
    h("td", {}, h("button", { class: "small primary", onclick: () => pick(r) }, "Link"))))))
    : h("div", { class: "muted" }, empty);
  const q = h("input", { value: kind === "persons" ? [it.last_name, it.first_name].filter(Boolean).join(" ") : (it.plate || it.vin || ""), "aria-label": "Search records" });
  const run = async () => {
    try { const r = await api("GET", `/api/rms/${kind}?q=${encodeURIComponent(q.value)}`); results.replaceChildren(list(r.results, "No records found.")); }
    catch (e) { toast(e.message, true); }
  };
  q.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); run(); } });
  const who = kind === "persons" ? [it.last_name, it.first_name].filter(Boolean).join(", ") + (it.dob ? ` (DOB ${it.dob})` : "") : [it.plate, it.plate_state, it.make].filter(Boolean).join(" ");
  openModal(h("div", {},
    h("h2", {}, `Link ${RMS[kind].one} record — ${who || "unnamed"}`),
    (it.suggest || []).length ? [h("h3", {}, "Possible matches"), list(it.suggest, "")] : null,
    h("h3", {}, "Search"), h("div", { class: "row" }, h("div", { class: "grow" }, q), h("button", { onclick: run }, "Search")), results,
    h("div", { class: "row", style: "margin-top:12px" },
      h("button", { class: "primary", onclick: () => act(() => api("POST", `/api/${kind}/${it.id}/link`, { create: true }), "New record created and linked").then(closeModal) },
        `Create new ${RMS[kind].one} record from this entry`),
      h("button", { onclick: closeModal }, "Cancel"))));
  if (!(it.suggest || []).length && q.value) run();
}
function recordsView() {
  S.rmsKind = S.rmsKind || "persons";
  if (["reports", "arrests", "property"].includes(S.rmsKind)) return caseListView(S.rmsKind);
  const kind = S.rmsKind;
  const out = h("div", {});
  const q = h("input", { name: "q", placeholder: kind === "persons" ? "Name, alias, license # or phone" : kind === "places" ? "Address, business or contact name" : "Plate, VIN, make, model or color", "aria-label": "Search" });
  const flagged = h("input", { type: "checkbox", name: "flagged" });
  const run = async (e) => {
    if (e) e.preventDefault();
    const qs = new URLSearchParams({ q: q.value, ...(flagged.checked ? { flagged: "1" } : {}) }).toString();
    try {
      const r = await api("GET", `/api/rms/${kind}?${qs}`);
      out.replaceChildren(h("div", { class: "muted", style: "margin:8px 0" }, `${r.results.length} record(s)${r.results.length >= 100 ? " — showing the first 100, narrow your search" : ""}`),
        h("table", {}, h("thead", {}, h("tr", {}, ["Record", "Description", "Flags"].map((t) => h("th", {}, t)))),
          h("tbody", {}, r.results.map((x) => h("tr", { class: "click", onclick: () => recordModal(kind, x.id) },
            h("td", { class: "mono" }, x.ref), h("td", {}, x.description), h("td", {}, flagChips(x.flags)))))));
    } catch (ex) { toast(ex.message, true); }
  };
  const tabs = h("div", { class: "row", style: "margin-bottom:10px" }, recordTabs(),
    h("span", { class: "grow" }),
    can("rms.edit") ? h("button", { onclick: () => newRecordModal(kind) }, `+ New ${RMS[kind].one} record`) : null);
  const form = h("form", { onsubmit: run, class: "row" }, h("div", { class: "grow" }, q),
    h("label", { class: "check" }, flagged, kind === "places" ? "Only places with hazards" : "Only flagged"),
    h("button", { class: "primary" }, "Search"));
  setTimeout(() => { q.focus(); run(); }, 0);
  return h("div", { class: "view" }, h("h2", {}, "Records"), tabs, form, out);
}

// ---------------------------------------------------------------- reports, arrests, property
const codeOpts = (obj) => Object.entries(obj || {}).map(([k, v]) => [k, `${k} — ${v}`]);
const STATUS_CLASS = { DRAFT: "b-PENDING", RETURNED: "b-PENDING", SUBMITTED: "b-ACTIVE", APPROVED: "b-CLOSED" };
const statusBadge = (st) => h("span", { class: `badge ${STATUS_CLASS[st] || ""}` }, label(st));
function offenseGroups() {
  const all = S.ref.nibrs_offenses || [];
  return [["Group A (incident)", all.filter((o) => o.group === "A").map((o) => [o.code, `${o.code} — ${o.description}`])],
    ["Group B (arrest only)", all.filter((o) => o.group === "B").map((o) => [o.code, `${o.code} — ${o.description}`])]];
}
function recordTabs() {
  const tabs = Object.entries(RMS).map(([k, v]) => [k, v.title]);
  if (can("report.view")) tabs.push(["reports", "Reports"], ["arrests", "Arrests"], ["property", "Property & evidence"]);
  return tabs.map(([k, t]) => h("button", { class: S.rmsKind === k ? "primary" : "", onclick: () => { S.rmsKind = k; renderView(); } }, t));
}
async function tryAct(fn, okMsg, after) {
  try { const r = await fn(); if (okMsg) toast(okMsg); if (after) await after(r); return r; }
  catch (e) {
    if (e.message === "Not signed in") return null;
    if (e.data && e.data.problems) problemsModalNote(e.message, e.data.problems); else toast(e.message, true);
    return null;
  }
}
function problemsModalNote(msg, problems) {
  const box = $("#problems-box");
  const list = h("div", { class: "problems", id: "problems-box", role: "alert" }, h("strong", {}, msg), h("ul", {}, problems.map((p) => h("li", {}, p))));
  if (box) box.replaceWith(list); else toast(`${msg} ${problems.join(" ")}`, true);
}
function personPicker(onPick, opts = {}) {
  const q = h("input", { placeholder: "Search: last name, first name, or license #", "aria-label": "Search people" });
  const res = h("div", {});
  const search = async () => {
    try {
      const r = await api("GET", `/api/rms/persons?q=${encodeURIComponent(q.value)}`);
      res.replaceChildren(r.results.length ? h("table", {}, h("tbody", {}, r.results.slice(0, 8).map((x) => h("tr", {},
        h("td", { class: "mono" }, x.ref), h("td", {}, x.description, " ", flagChips(x.flags)),
        h("td", {}, h("button", { class: "small primary", type: "button", onclick: () => onPick({ rms_person_id: x.id }, x.description) }, opts.useLabel || "Use"))))))
        : h("div", { class: "muted" }, "No match. Create a new person below."));
    } catch (e) { toast(e.message, true); }
  };
  q.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); search(); } });
  const nf = {
    last_name: h("input", { "aria-label": "Last name" }), first_name: h("input", { "aria-label": "First name" }),
    dob: h("input", { type: "date", "aria-label": "Date of birth" }),
    sex: h("select", { "aria-label": "Sex" }, ["", "M", "F", "U"].map((v) => h("option", { value: v }, v || "Sex"))),
    race: h("select", { "aria-label": "Race" }, h("option", { value: "" }, "Race"), Object.entries(S.ref.nibrs_races || {}).map(([k, v]) => h("option", { value: k }, v))),
  };
  return h("div", { class: "picker" },
    h("div", { class: "row" }, h("div", { class: "grow" }, q), h("button", { type: "button", onclick: search }, "Search")), res,
    h("details", {}, h("summary", {}, "Not on file? Create a new person record"),
      h("div", { class: "grid", style: "margin-top:6px" },
        h("label", {}, "Last name *", nf.last_name), h("label", {}, "First name", nf.first_name), h("label", {}, "Date of birth", nf.dob),
        h("label", {}, "Sex", nf.sex), h("label", {}, "Race", nf.race)),
      h("button", { type: "button", style: "margin-top:6px", onclick: () => {
        if (!nf.last_name.value.trim()) { toast("Enter a last name.", true); return; }
        const person = Object.fromEntries(Object.entries(nf).map(([k, el]) => [k, el.value]).filter(([, v]) => v));
        onPick({ person }, [person.last_name, person.first_name].filter(Boolean).join(", "));
      } }, opts.createLabel || "Create and use")));
}

function callReportsBlock(c, d) {
  if (!can("report.view")) return null;
  const reps = d.reports || [];
  const arr = d.arrests || [];
  return h("div", {}, h("h3", {}, "Reports & arrests"),
    reps.length || arr.length ? h("table", {}, h("tbody", {},
      reps.map((x) => h("tr", { class: "click", onclick: () => reportModal(x.id) }, h("td", {}, "Report"), h("td", { class: "mono" }, x.report_number),
        h("td", {}, x.title || ""), h("td", {}, statusBadge(x.status)))),
      arr.map((x) => h("tr", { class: "click", onclick: () => arrestModal(x.id) }, h("td", {}, "Arrest"), h("td", { class: "mono" }, x.arrest_number),
        h("td", {}, [x.last_name, x.first_name].filter(Boolean).join(", ")), h("td", {}))))) : h("div", { class: "muted" }, "None yet."),
    h("div", { class: "row no-print", style: "margin-top:6px" },
      can("report.write") ? h("button", { class: "small", onclick: () => tryAct(() => api("POST", "/api/reports", { call_id: c.id }), null,
        (r) => { toast(`Report ${r.report_number} started` + (r.people_not_linked ? ` — ${r.people_not_linked} person(s) on the call aren't linked to records yet` : "")); refreshAll(); reportModal(r.id); }) }, "Write report") : null,
      can("arrest.write") ? h("button", { class: "small", onclick: () => newArrestModal({ call_id: c.id, report_id: reps.length ? reps[0].id : null }) }, "Record arrest") : null));
}

async function reportModal(id) {
  let d;
  try { d = await api("GET", `/api/reports/${id}`); } catch (e) { toast(e.message, true); return; }
  const r = d.report;
  const C = d.can;
  const reload = () => reportModal(id);
  const run = (fn, msg) => tryAct(fn, msg, reload);
  const ro = !C.edit;
  const hasA = d.offenses.some((o) => o.group === "A");
  // --- workflow bar
  const flow = h("div", { class: "row" },
    C.submit ? h("button", { class: "primary", onclick: () => tryAct(() => api("POST", `/api/reports/${id}/submit`), "Report submitted for approval", reload) }, "Submit for approval") : null,
    C.approve ? h("button", { class: "primary", onclick: () => run(() => api("POST", `/api/reports/${id}/approve`), "Report approved") }, "Approve") : null,
    C.return ? h("button", { onclick: () => ask(`Return ${r.report_number} to the author?`, { input: { label: "What needs to change?" }, okLabel: "Return report" })
      .then((reason) => reason && run(() => api("POST", `/api/reports/${id}/return`, { reason }), "Report returned")) }, "Return for changes") : null,
    h("span", { class: "grow" }), h("button", { onclick: closeModal }, "Close"));
  const problems = d.problems.length ? h("div", { class: "problems", id: "problems-box", role: "alert" },
    h("strong", {}, `NIBRS check: ${d.problems.length} item(s) to fix before submitting`), h("ul", {}, d.problems.map((p) => h("li", {}, p))))
    : h("div", { id: "problems-box", class: "muted" }, hasA ? "NIBRS check: OK" : "");
  // --- details
  const df = h("form", { onsubmit: (e) => { e.preventDefault(); const b = formData(df); b.version = r.version; run(() => api("PUT", `/api/reports/${id}`, b), "Report saved"); } },
    h("fieldset", { disabled: ro, class: "plain" },
      h("div", { class: "grid" },
        field("Report type", "report_type", r.report_type, { options: S.ref.report_types, blank: false }),
        field("Title", "title", r.title, { max: 150, cls: "wide" }),
        field("Occurred from", "occurred_from", r.occurred_from, { type: "datetime-local" }),
        field("Occurred to", "occurred_to", r.occurred_to, { type: "datetime-local" }),
        field("Reported", "reported_at", r.reported_at, { type: "datetime-local" }),
        field("Location", "location_address", r.location_address, { max: 200, cls: "wide" }),
        field("City / town", "location_city", r.location_city, { max: 80 }),
        h("label", { class: "check" }, h("input", { type: "checkbox", name: "offender_unknown", checked: !!r.offender_unknown }), "Offender unknown"),
        field("Narrative", "narrative", r.narrative, { textarea: true, rows: 10, max: 50000, cls: "full" })),
      C.edit ? h("button", { class: "primary", style: "margin-top:6px" }, "Save report") : null));
  // --- clearance
  const cf = h("form", { class: "row", onsubmit: (e) => { e.preventDefault(); run(() => api("PUT", `/api/reports/${id}`, formData(cf)), "Clearance saved"); } },
    h("fieldset", { disabled: !C.clearance, class: "plain row" },
      field("Clearance", "clearance", r.clearance, { options: S.ref.clearances, blank: false }),
      field("Exceptional clearance reason", "exceptional_code", r.exceptional_code, { options: codeOpts(S.ref.nibrs_exceptional) }),
      field("Cleared on", "cleared_at", r.cleared_at, { type: "datetime-local" }),
      C.clearance ? h("button", { style: "align-self:flex-end" }, "Save clearance") : null));
  // --- offenses
  const sel = (name, value, opts, onchange, disabled) => h("select", { "aria-label": name, disabled, onchange },
    h("option", { value: "" }, ""), opts.map(([k, v]) => h("option", { value: k, selected: k === value }, v)));
  const W = S.ref.nibrs_weapons || {};
  const offTbl = h("table", {}, h("thead", {}, h("tr", {}, ["Offense", "A/C", "Location", "Weapon/force", "Statute", ""].map((t) => h("th", {}, t)))),
    h("tbody", {}, d.offenses.length ? d.offenses.map((o) => h("tr", {},
      h("td", {}, h("strong", {}, o.offense_code), ` ${o.description}`, o.group === "B" ? h("span", { class: "muted" }, " (Group B)") : null),
      h("td", {}, o.attempted === "A" ? "Attempted" : "Completed"),
      h("td", {}, C.edit ? sel("Location type", o.location_type, codeOpts(S.ref.nibrs_locations), (e) => run(() => api("PUT", `/api/report-offenses/${o.id}`, { location_type: e.target.value }), null))
        : o.location_type ? `${o.location_type} ${(S.ref.nibrs_locations || {})[o.location_type] || ""}` : h("span", { class: "error" }, "—")),
      h("td", {}, C.edit && (o.weapons || "").split(",").filter(Boolean).length <= 1
        ? sel("Weapon/force", (o.weapons || "").split(",")[0] || "", codeOpts(W), (e) => run(() => api("PUT", `/api/report-offenses/${o.id}`, { weapons: e.target.value ? [e.target.value] : [] }), null))
        : (o.weapons || "").split(",").filter(Boolean).map((w) => `${w} ${W[w] || ""}`).join("; ")),
      h("td", {}, o.statute || ""),
      h("td", {}, C.edit ? h("button", { class: "small danger", onclick: () => run(() => api("DELETE", `/api/report-offenses/${o.id}`), "Offense removed") }, "remove") : null)))
      : h("tr", {}, h("td", { colspan: 6, class: "muted" }, "No offenses. (Reports without a crime, like found property or information, don't need one.)"))));
  const of = h("form", { onsubmit: (e) => { e.preventDefault(); const b = formData(of); b.weapons = [b.w1, b.w2, b.w3].filter(Boolean); delete b.w1; delete b.w2; delete b.w3;
    run(() => api("POST", `/api/reports/${id}/offenses`, b), "Offense added"); } },
    h("div", { class: "grid" },
      field("Offense (NIBRS) *", "offense_code", "", { groups: offenseGroups(), required: true, cls: "wide" }),
      field("Attempted / completed", "attempted", "C", { options: [["C", "Completed"], ["A", "Attempted"]], blank: false }),
      field("Location type", "location_type", "", { options: codeOpts(S.ref.nibrs_locations), cls: "wide" }),
      field("Weapon/force 1", "w1", "", { options: codeOpts(W) }), field("Weapon/force 2", "w2", "", { options: codeOpts(W) }),
      field("Weapon/force 3", "w3", "", { options: codeOpts(W) }),
      field("Vermont statute", "statute", "", { max: 120, placeholder: "e.g. 13 V.S.A. § 1023" })),
    h("button", { style: "margin-top:6px" }, "Add offense"));
  // --- people
  const pplTbl = h("table", {}, h("thead", {}, h("tr", {}, ["Role", "Person", "Age/Sex", "Victim type", "Injury", "Relationship to offender", ""].map((t) => h("th", {}, t)))),
    h("tbody", {}, d.persons.length ? d.persons.map((x) => {
      const put = (k) => (e) => run(() => api("PUT", `/api/report-persons/${x.id}`, { [k]: e.target.value }), null);
      const isV = x.role === "VICTIM";
      return h("tr", {},
        h("td", {}, label(x.role)),
        h("td", {}, x.record ? [h("a", { href: "#", onclick: (e) => { e.preventDefault(); recordModal("persons", x.record.id); } }, `${x.record.ref} ${x.record.description}`), " ", flagChips(x.record.flags)] : (x.victim_name || "")),
        h("td", {}, x.record ? [x.record.age ?? "?", x.record.sex || ""].join(" / ") : ""),
        h("td", {}, isV ? sel("Victim type", x.victim_type, codeOpts(S.ref.nibrs_victim_types), put("victim_type"), ro) : ""),
        h("td", {}, isV ? sel("Injury", x.injury, codeOpts(S.ref.nibrs_injuries), put("injury"), ro) : ""),
        h("td", {}, isV ? sel("Relationship", x.relationship, codeOpts(S.ref.nibrs_relationships), put("relationship"), ro) : ""),
        h("td", {}, C.edit ? h("button", { class: "small danger", onclick: () => run(() => api("DELETE", `/api/report-persons/${x.id}`), "Removed") }, "remove") : null));
    }) : h("tr", {}, h("td", { colspan: 7, class: "muted" }, "No people yet."))));
  const roleSel = h("select", { "aria-label": "Role" }, (S.ref.report_roles || []).map((x) => h("option", { value: x }, label(x))));
  const bizName = h("input", { placeholder: "Business / society victim name (instead of a person)", "aria-label": "Business or society victim name" });
  const bizType = h("select", { "aria-label": "Victim type" }, codeOpts(S.ref.nibrs_victim_types).filter(([k]) => !["I", "L"].includes(k)).map(([k, v]) => h("option", { value: k }, v)));
  const addPerson = C.edit ? h("div", { class: "sub" }, h("div", { class: "row" }, h("strong", {}, "Add person as"), roleSel),
    personPicker((pick) => run(() => api("POST", `/api/reports/${id}/persons`, { role: roleSel.value, ...pick }), "Person added")),
    h("div", { class: "row", style: "margin-top:6px" }, h("div", { class: "grow" }, bizName), bizType,
      h("button", { type: "button", onclick: () => bizName.value.trim() && run(() => api("POST", `/api/reports/${id}/persons`, { role: "VICTIM", victim_name: bizName.value, victim_type: bizType.value }), "Victim added") }, "Add victim"))) : null;
  // --- vehicles
  const vehTbl = d.vehicles.length ? h("table", {}, h("tbody", {}, d.vehicles.map((v) => h("tr", {}, h("td", {}, label(v.role)),
    h("td", {}, h("a", { href: "#", onclick: (e) => { e.preventDefault(); recordModal("vehicles", v.record.id); } }, `${v.record.ref} ${v.record.description}`), " ", flagChips(v.record.flags)),
    h("td", {}, C.edit ? h("button", { class: "small danger", onclick: () => run(() => api("DELETE", `/api/report-vehicles/${v.id}`), "Removed") }, "remove") : null)))))
    : h("div", { class: "muted" }, "No vehicles.");
  const vq = h("input", { placeholder: "Plate or VIN", "aria-label": "Vehicle plate or VIN" });
  const vRole = h("select", { "aria-label": "Vehicle role" }, (S.ref.report_vehicle_roles || []).map((x) => h("option", { value: x }, label(x))));
  const addVehicle = C.edit ? h("div", { class: "row", style: "margin-top:6px" }, h("div", { class: "grow" }, vq), vRole,
    h("button", { type: "button", onclick: async () => {
      if (!vq.value.trim()) return;
      const r2 = await api("GET", `/api/rms/vehicles?q=${encodeURIComponent(vq.value)}`).catch(() => ({ results: [] }));
      const body = r2.results.length ? { rms_vehicle_id: r2.results[0].id } : { vehicle: { plate: vq.value } };
      run(() => api("POST", `/api/reports/${id}/vehicles`, { ...body, role: vRole.value }), r2.results.length ? `Linked ${r2.results[0].ref}` : "New vehicle record created");
    } }, "Add vehicle")) : null;
  // --- property / arrests / supplements
  const propTbl = d.property.length ? h("table", {}, h("tbody", {}, d.property.map((p) => h("tr", { class: "click", onclick: () => propertyModal(p.id) },
    h("td", { class: "mono" }, p.item_number), h("td", {}, p.description), h("td", {}, p.loss_type ? (S.ref.nibrs_loss_types || {})[p.loss_type] : ""),
    h("td", {}, p.value != null ? `$${p.value}` : ""), h("td", {}, label(p.status))))))
    : h("div", { class: "muted" }, "No property.");
  const arrTbl = d.arrests.length ? h("table", {}, h("tbody", {}, d.arrests.map((a) => h("tr", { class: "click", onclick: () => arrestModal(a.id) },
    h("td", { class: "mono" }, a.arrest_number), h("td", {}, [a.last_name, a.first_name].filter(Boolean).join(", ")), h("td", { class: "mono" }, fmtShort(a.arrested_at))))))
    : h("div", { class: "muted" }, "No arrests.");
  const supText = h("textarea", { rows: 3, maxlength: 50000, placeholder: "Supplement: follow-up information (saved permanently, can't be edited)", "aria-label": "Supplement" });
  const supps = h("div", {}, d.supplements.map((x) => h("div", { class: "sub" }, h("div", { class: "muted" }, `${fmt(x.at)} — ${x.username}`), h("div", { class: "pre" }, x.text))),
    C.supplement ? h("div", { style: "margin-top:6px" }, supText, h("button", { style: "margin-top:4px", onclick: () => supText.value.trim() && run(() => api("POST", `/api/reports/${id}/supplements`, { text: supText.value }), "Supplement added") }, "Add supplement")) : null);
  openModal(h("div", {},
    h("div", { class: "row" }, h("h2", { style: "margin:0" }, `Report ${r.report_number}`), statusBadge(r.status), h("span", { class: "muted" }, label(r.report_type))),
    h("div", { class: "muted" }, `Author: ${d.author || "?"}`, d.approver ? ` · Approved by ${d.approver} ${fmtShort(r.approved_at)}` : "",
      d.call ? [" · Call ", h("a", { href: "#", onclick: (e) => { e.preventDefault(); closeModal(); openCall(d.call.id); } }, d.call.call_number)] : "",
      d.place ? [" · Place ", h("a", { href: "#", onclick: (e) => { e.preventDefault(); recordModal("places", d.place.id); } }, d.place.ref), " ", flagChips(d.place.flags)] : ""),
    r.status === "RETURNED" && r.return_reason ? h("div", { class: "problems", role: "alert" }, h("strong", {}, "Returned for changes: "), r.return_reason) : null,
    flow, problems,
    h("h3", {}, "Report"), df,
    h("h3", {}, "Offenses"), offTbl, C.edit ? of : null,
    h("h3", {}, "People"), pplTbl, addPerson,
    h("h3", {}, "Vehicles"), vehTbl, addVehicle,
    h("h3", {}, "Property"), propTbl, can("property.write") ? h("button", { class: "small", style: "margin-top:6px", onclick: () => newPropertyModal({ report_id: id }) }, "+ Add property") : null,
    h("h3", {}, "Arrests"), arrTbl, can("arrest.write") ? h("button", { class: "small", style: "margin-top:6px", onclick: () => newArrestModal({ report_id: id, call_id: r.call_id }) }, "+ Record arrest") : null,
    h("h3", {}, "Clearance"), cf,
    h("h3", {}, `Supplements (${d.supplements.length})`), supps), true);
}

function arrestFields(a) {
  a = a || {};
  return [
    field("Arrested at", "arrested_at", a.arrested_at || new Date().toISOString(), { type: "datetime-local" }),
    field("Location", "location", a.location, { max: 200, cls: "wide" }),
    field("Arrest type (NIBRS)", "arrest_type", a.arrest_type || "O", { options: codeOpts(S.ref.nibrs_arrest_types), blank: false, cls: "wide" }),
    field("Armed with", "armed_with", a.armed_with || "01", { options: codeOpts(S.ref.nibrs_armed_with), blank: false }),
    field("Arresting officer", "arresting_officer", a.arresting_officer, { max: 150 }),
    field("Custody", "custody_status", a.custody_status, { options: S.ref.custody_statuses }),
    field("Release type / conditions", "release_type", a.release_type, { max: 60 }), field("Bail", "bail", a.bail, { max: 60 }),
    field("Court", "court", a.court, { max: 120 }), field("Court date", "court_date", a.court_date, { type: "date" }),
    field("Citation #", "citation_number", a.citation_number, { max: 40 }),
    field("Juvenile disposition (under 18)", "juvenile_disposition", a.juvenile_disposition, { options: [["H", "Handled within department"], ["R", "Referred to other authorities"]] }),
    field("Notes", "notes", a.notes, { textarea: true, rows: 3, max: 4000, cls: "full" }),
  ];
}
function chargeFields() {
  return [field("Charge description *", "description", "", { max: 300, required: true, cls: "wide" }),
    field("Vermont statute", "statute", "", { max: 120, placeholder: "e.g. 23 V.S.A. § 1201" }),
    field("NIBRS offense", "offense_code", "", { groups: offenseGroups() }),
    field("Level", "level", "MISDEMEANOR", { options: S.ref.charge_levels, blank: false })];
}
function newArrestModal(opts) {
  let picked = null;
  const who = h("div", { class: "muted" }, "Arrestee: not chosen yet");
  const err = h("div", { class: "error" });
  const f = h("form", {
    onsubmit: async (e) => {
      e.preventDefault();
      if (!picked) { err.textContent = "Choose or create the arrestee first."; return; }
      const b = formData(f);
      const charge = { description: b.description, statute: b.statute, offense_code: b.offense_code, level: b.level };
      for (const k of Object.keys(charge)) delete b[k];
      try {
        const r = await api("POST", "/api/arrests", { ...b, ...picked, report_id: opts.report_id || null, call_id: opts.call_id || null, charges: charge.description ? [charge] : [] });
        toast(`Arrest ${r.arrest_number} recorded`); await refreshAll(); arrestModal(r.id);
      } catch (ex) { err.textContent = ex.message; }
    },
  }, h("div", { class: "grid" }, arrestFields(null)), h("h3", {}, "First charge"), h("div", { class: "grid" }, chargeFields()),
    h("div", { class: "row", style: "margin-top:10px" }, h("button", { class: "primary" }, "Record arrest"), h("button", { type: "button", onclick: closeModal }, "Cancel"), err));
  openModal(h("div", {}, h("h2", {}, "Record arrest"), h("h3", {}, "Arrestee"), who,
    personPicker((pick, desc) => { picked = pick; who.textContent = `Arrestee: ${desc}`; who.className = ""; }, { useLabel: "Choose", createLabel: "Create and choose" }),
    h("h3", {}, "Arrest"), f), true);
}
async function arrestModal(id) {
  let d;
  try { d = await api("GET", `/api/arrests/${id}`); } catch (e) { toast(e.message, true); return; }
  const a = d.arrest;
  const reload = () => arrestModal(id);
  const ed = can("arrest.write");
  const f = h("form", { onsubmit: (e) => { e.preventDefault(); const b = formData(f); b.version = a.version; tryAct(() => api("PUT", `/api/arrests/${id}`, b), "Arrest saved", reload); } },
    h("fieldset", { disabled: !ed, class: "plain" }, h("div", { class: "grid" }, arrestFields(a)), ed ? h("button", { class: "primary", style: "margin-top:6px" }, "Save") : null));
  const cf = h("form", { onsubmit: (e) => { e.preventDefault(); tryAct(() => api("POST", `/api/arrests/${id}/charges`, formData(cf)), "Charge added", reload); } },
    h("div", { class: "grid" }, chargeFields()), h("button", { style: "margin-top:6px" }, "Add charge"));
  openModal(h("div", {},
    h("div", { class: "row" }, h("h2", { style: "margin:0" }, `Arrest ${a.arrest_number}`), h("span", { class: "grow" }), h("button", { onclick: closeModal }, "Close")),
    h("div", {}, "Arrestee: ", h("a", { href: "#", onclick: (e) => { e.preventDefault(); recordModal("persons", d.person.id); } }, `${d.person.ref} ${d.person.description}`),
      d.person.age != null ? ` · age ${d.person.age} at arrest` : "", " ", flagChips(d.person.flags)),
    h("div", { class: "muted" }, d.report ? ["Report ", h("a", { href: "#", onclick: (e) => { e.preventDefault(); reportModal(d.report.id); } }, d.report.report_number), " "] : "",
      d.call ? ["Call ", h("a", { href: "#", onclick: (e) => { e.preventDefault(); closeModal(); openCall(d.call.id); } }, d.call.call_number)] : ""),
    h("h3", {}, "Charges"), h("table", {}, h("thead", {}, h("tr", {}, ["Charge", "Statute", "NIBRS", "Level", ""].map((t) => h("th", {}, t)))),
      h("tbody", {}, d.charges.length ? d.charges.map((ch) => h("tr", {}, h("td", {}, ch.description), h("td", {}, ch.statute || ""), h("td", {}, ch.offense_code || ""),
        h("td", {}, label(ch.level)), h("td", {}, ed ? h("button", { class: "small danger", onclick: () => tryAct(() => api("DELETE", `/api/arrest-charges/${ch.id}`), "Charge removed", reload) }, "remove") : null)))
        : h("tr", {}, h("td", { colspan: 5, class: "muted" }, "No charges yet.")))),
    ed ? cf : null, h("h3", {}, "Arrest details"), f), true);
}

function propertyFields(p) {
  p = p || {};
  return [
    field("Description *", "description", p.description, { max: 300, required: true, cls: "wide" }),
    field("Class", "property_class", p.property_class || "EVIDENCE", { options: S.ref.property_classes, blank: false }),
    field("Loss type (NIBRS)", "loss_type", p.loss_type, { options: codeOpts(S.ref.nibrs_loss_types) }),
    field("Category (NIBRS)", "category", p.category, { options: codeOpts(S.ref.nibrs_property_categories), cls: "wide" }),
    field("Make", "make", p.make, { max: 60 }), field("Model", "model", p.model, { max: 60 }), field("Serial #", "serial", p.serial, { max: 60 }),
    field("Quantity", "quantity", p.quantity || 1, { type: "number" }), field("Value ($)", "value", p.value ?? "", { type: "number", step: "0.01" }),
    field("Owner (person record, e.g. P-12)", "owner_ref", p.owner_person_id ? `P-${p.owner_person_id}` : "", { max: 12 }),
    field("Recovered", "recovered_at", p.recovered_at, { type: "datetime-local" }),
    field("Notes", "notes", p.notes, { textarea: true, rows: 2, max: 4000, cls: "full" }),
  ];
}
const propBody = (b) => { b.owner_person_id = b.owner_ref ? Number(String(b.owner_ref).replace(/[^0-9]/g, "")) || null : null; delete b.owner_ref; return b; };
function newPropertyModal(opts) {
  const err = h("div", { class: "error" });
  const inCustody = h("input", { type: "checkbox", checked: true });
  const f = h("form", {
    onsubmit: async (e) => {
      e.preventDefault();
      try {
        const r = await api("POST", "/api/property", { ...propBody(formData(f)), report_id: opts.report_id || null, in_custody: inCustody.checked });
        toast(`Item ${r.item_number} logged`); propertyModal(r.id);
      } catch (ex) { err.textContent = ex.message; }
    },
  }, h("div", { class: "grid" }, propertyFields(null), field("Storage location", "storage_location", "", { max: 120 }), field("Collected from", "collected_from", "", { max: 150 })),
    h("label", { class: "check", style: "margin-top:8px" }, inCustody, "In police custody (start the chain of custody). Untick for items only reported, like a stolen bike."),
    h("div", { class: "row", style: "margin-top:10px" }, h("button", { class: "primary" }, "Log item"), h("button", { type: "button", onclick: closeModal }, "Cancel"), err));
  openModal(h("div", {}, h("h2", {}, "Add property / evidence"), f), true);
}
async function propertyModal(id) {
  let d;
  try { d = await api("GET", `/api/property/${id}`); } catch (e) { toast(e.message, true); return; }
  const p = d.item;
  const reload = () => propertyModal(id);
  const ed = can("property.write");
  const f = h("form", { onsubmit: (e) => { e.preventDefault(); const b = propBody(formData(f)); b.version = p.version; tryAct(() => api("PUT", `/api/property/${id}`, b), "Item saved", reload); } },
    h("fieldset", { disabled: !ed, class: "plain" }, h("div", { class: "grid" }, propertyFields(p)), ed ? h("button", { class: "primary", style: "margin-top:6px" }, "Save") : null));
  const closedOut = ["RELEASED", "DISPOSED"].includes(p.status);
  const af = h("form", { onsubmit: (e) => { e.preventDefault(); tryAct(() => api("POST", `/api/property/${id}/custody`, formData(af)), "Custody updated", reload); } },
    h("div", { class: "grid" },
      field("Action", "action", "TRANSFERRED", { options: (S.ref.custody_actions || []).filter((x) => x !== "COLLECTED"), blank: false }),
      field("To (person / agency)", "to_party", "", { max: 150 }), field("Storage location", "location", "", { max: 120 }),
      field("Note (required for disposal: method and authority)", "note", "", { max: 1000, cls: "wide" })),
    h("button", { style: "margin-top:6px" }, "Record custody change"));
  openModal(h("div", {},
    h("div", { class: "row" }, h("h2", { style: "margin:0" }, `Item ${p.item_number}`), h("span", { class: "badge" }, label(p.status)), h("span", { class: "grow" }), h("button", { onclick: closeModal }, "Close")),
    h("div", { class: "muted" }, p.storage_location ? `Location: ${p.storage_location} · ` : "",
      d.report ? ["Report ", h("a", { href: "#", onclick: (e) => { e.preventDefault(); reportModal(d.report.id); } }, d.report.report_number)] : "",
      d.owner ? [" · Owner ", h("a", { href: "#", onclick: (e) => { e.preventDefault(); recordModal("persons", d.owner.id); } }, `${d.owner.ref} ${d.owner.description}`)] : ""),
    h("h3", {}, "Chain of custody"), h("table", {}, h("thead", {}, h("tr", {}, ["When", "Action", "From", "To", "Location", "By", "Note"].map((t) => h("th", {}, t)))),
      h("tbody", {}, d.custody.length ? d.custody.map((x) => h("tr", {}, h("td", { class: "mono" }, fmt(x.at)), h("td", {}, label(x.action)), h("td", {}, x.from_party || ""),
        h("td", {}, x.to_party || ""), h("td", {}, x.location || ""), h("td", {}, x.username || ""), h("td", {}, x.note || "")))
        : h("tr", {}, h("td", { colspan: 7, class: "muted" }, "Not in police custody.")))),
    ed && !closedOut && p.status !== "NOT_IN_CUSTODY" ? af : null,
    h("h3", {}, "Details"), f), true);
}

function caseListView(kind) {
  const out = h("div", {});
  const q = h("input", { placeholder: kind === "reports" ? "Report #, title, address or narrative text" : kind === "arrests" ? "Arrest #, name or citation #" : "Item #, description, serial # or location", "aria-label": "Search" });
  const extra = kind === "reports" ? h("select", { "aria-label": "Status" }, h("option", { value: "" }, "Any status"),
    ["SUBMITTED", "RETURNED", "DRAFT", "APPROVED"].map((x) => h("option", { value: x }, x === "SUBMITTED" ? "Awaiting approval" : label(x))))
    : kind === "property" ? h("select", { "aria-label": "Status" }, h("option", { value: "" }, "Any status"),
      ["IN_CUSTODY", "CHECKED_OUT", "RELEASED", "DISPOSED", "NOT_IN_CUSTODY"].map((x) => h("option", { value: x }, label(x)))) : null;
  const mine = kind === "reports" ? h("input", { type: "checkbox" }) : null;
  const run = async (e) => {
    if (e) e.preventDefault();
    const qs = new URLSearchParams({ q: q.value, ...(extra && extra.value ? { status: extra.value } : {}), ...(mine && mine.checked ? { mine: "1" } : {}) }).toString();
    try {
      const r = await api("GET", `/api/${kind}?${qs}`);
      const rows = r.results;
      let head, cells, open;
      if (kind === "reports") {
        head = ["Report #", "Title", "Offenses", "Occurred", "Author", "Status", "Clearance"];
        cells = (x) => [h("td", { class: "mono" }, x.report_number), h("td", {}, x.title || label(x.report_type)), h("td", {}, x.offenses || ""), h("td", { class: "mono" }, fmtShort(x.occurred_from)),
          h("td", {}, x.author || ""), h("td", {}, statusBadge(x.status)), h("td", {}, label(x.clearance))];
        open = (x) => reportModal(x.id);
      } else if (kind === "arrests") {
        head = ["Arrest #", "Arrestee", "When", "Charges", "Custody"];
        cells = (x) => [h("td", { class: "mono" }, x.arrest_number), h("td", {}, [x.last_name, x.first_name].filter(Boolean).join(", "), " ", flagChips((x.flags || "").split(",").filter(Boolean))),
          h("td", { class: "mono" }, fmtShort(x.arrested_at)), h("td", {}, x.charges || ""), h("td", {}, label(x.custody_status || ""))];
        open = (x) => arrestModal(x.id);
      } else {
        head = ["Item #", "Description", "Class", "Serial", "Status", "Location", "Report"];
        cells = (x) => [h("td", { class: "mono" }, x.item_number), h("td", {}, x.description), h("td", {}, label(x.property_class)), h("td", {}, x.serial || ""),
          h("td", {}, label(x.status)), h("td", {}, x.storage_location || ""), h("td", { class: "mono" }, x.report_number || "")];
        open = (x) => propertyModal(x.id);
      }
      out.replaceChildren(h("div", { class: "muted", style: "margin:8px 0" }, `${rows.length} found`),
        h("div", { class: "scroll-x" }, h("table", {}, h("thead", {}, h("tr", {}, head.map((t) => h("th", {}, t)))),
          h("tbody", {}, rows.map((x) => h("tr", { class: "click", onclick: () => open(x) }, cells(x)))))));
    } catch (ex) { toast(ex.message, true); }
  };
  const newBtn = kind === "reports" && can("report.write") ? h("button", { onclick: () => tryAct(() => api("POST", "/api/reports", {}), null, (r) => { toast(`Report ${r.report_number} started`); reportModal(r.id); }) }, "+ New report")
    : kind === "arrests" && can("arrest.write") ? h("button", { onclick: () => newArrestModal({}) }, "+ Record arrest")
      : kind === "property" && can("property.write") ? h("button", { onclick: () => newPropertyModal({}) }, "+ Add property") : null;
  const form = h("form", { onsubmit: run, class: "row" }, h("div", { class: "grow" }, q), extra,
    mine ? h("label", { class: "check" }, mine, "Only mine") : null, h("button", { class: "primary" }, "Search"));
  setTimeout(() => { q.focus(); run(); }, 0);
  return h("div", { class: "view" }, h("h2", {}, "Records"), h("div", { class: "row", style: "margin-bottom:10px" }, recordTabs(), h("span", { class: "grow" }), newBtn), form, out);
}
