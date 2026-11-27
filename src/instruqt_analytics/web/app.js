// Instruqt analytics web app. Vanilla JS, no dependencies.
const $ = (s) => document.querySelector(s);
const NS = "http://www.w3.org/2000/svg";
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const state = { d: null, filter: null, sort: { key: "start", dir: 1 }, sel: null };
// Exported report: the event's data is embedded in the page and nothing is fetched.
const EMBED = (() => { const n = document.getElementById("data"); return n ? JSON.parse(n.textContent) : null; })();
const STATIC = !!EMBED;

function el(tag, attrs = {}, parent) {
  const e = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  if (parent) parent.appendChild(e);
  return e;
}
function svg(w, h) { return el("svg", { viewBox: `0 0 ${w} ${h}`, role: "img" }); }
const tz = () => (state.d ? state.d.event.tz_hours : 0);
const local = (iso) => new Date(Date.parse(iso) + tz() * 3600e3);
const hm = (iso) => (iso ? local(iso).toISOString().slice(11, 16) : "–");
const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"], MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const day = (iso) => { const d = local(iso); return `${DAYS[d.getUTCDay()]} ${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]} ${d.getUTCFullYear()}`; };
const tzName = () => { const e = state.d.event, o = e.tz_hours; return `${e.tz_label}, UTC${o >= 0 ? "+" : "−"}${Math.abs(o)}`; };
const fmtMin = (m) => { if (m == null) return "–"; m = Math.round(m); return m >= 60 ? `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, "0")} min` : `${m} min`; };

// Tooltip
const tip = $("#tip");
function showTip(ev, html) { tip.innerHTML = html; tip.hidden = false; moveTip(ev); }
function moveTip(ev) {
  const x = Math.min(ev.clientX + 14, innerWidth - tip.offsetWidth - 8);
  tip.style.left = x + "px"; tip.style.top = ev.clientY + 14 + "px";
}
function hideTip() { tip.hidden = true; }
function hover(node, html) {
  node.addEventListener("mouseenter", (e) => showTip(e, typeof html === "function" ? html() : html));
  node.addEventListener("mousemove", moveTip);
  node.addEventListener("mouseleave", hideTip);
}

async function getJSON(u) {
  const r = await fetch(u);
  const j = await r.json();
  if (!r.ok) throw new Error(j.error || r.statusText);
  return j;
}

let eventsLoaded = false;
async function initOverview() {
  if (eventsLoaded) return;
  eventsLoaded = true;
  if (STATIC) return loadStatic();
  const evs = await getJSON("/api/events");
  const sel = $("#event");
  sel.innerHTML = evs.map((e) => `<option value="${esc(e.key)}" ${e.available ? "" : "disabled"}>${esc(e.title)} - ${esc(e.lab || e.track)}${e.partial ? " (pull running)" : e.available ? "" : " (no log yet)"}</option>`).join("");
  const want = new URLSearchParams(location.hash.split("?")[1] || "").get("event");
  const first = evs.find((e) => e.key === want && e.available) || evs.find((e) => e.available);
  if (first) sel.value = first.key;
  sel.onchange = () => load(sel.value);
  if (first) load(first.key); else $("#title").textContent = "No events with a log file yet";
}

// Hide menu: the sidebar folds to an icon rail, remembered in this browser.
function initSide() {
  const btn = $("#sideCollapse");
  if (!btn) return;
  const set = (on) => {
    document.body.classList.toggle("side-collapsed", on);
    btn.setAttribute("aria-expanded", String(!on));
    btn.setAttribute("aria-label", on ? "Show the menu" : "Hide the menu");
    btn.querySelector(".nav-label").textContent = on ? "Show menu" : "Hide menu";
  };
  let saved = false;
  try { saved = localStorage.getItem("ia.sideCollapsed") === "1"; } catch (e) {}
  set(saved);
  btn.addEventListener("click", () => {
    const on = !document.body.classList.contains("side-collapsed");
    set(on);
    try { localStorage.setItem("ia.sideCollapsed", on ? "1" : "0"); } catch (e) {}
  });
}

function route() {
  const page = (location.hash.match(/^#\/(\w+)/) || [, "overview"])[1];
  const known = ["overview", "labs", "compare", "pots", "logs"];
  const p = STATIC ? "overview" : known.includes(page) ? page : "overview";
  known.forEach((k) => ($("#page-" + k).hidden = k !== p));
  document.querySelectorAll(".side a").forEach((a) => a.classList.toggle("on", a.dataset.page === p));
  $("#drawer").hidden = true;
  if (p === "overview") initOverview();
  if (p === "pots") pots();
  if (p === "compare") initCompare();
  if (p === "labs") initLabs();
  if (p === "logs") pulls();
}
addEventListener("hashchange", route);

async function load(key) {
  history.replaceState(null, "", `#/overview?event=${encodeURIComponent(key)}`);
  $("#status").textContent = "Loading…"; $("#status").className = "status";
  try { state.d = await getJSON(`/api/event/${encodeURIComponent(key)}`); }
  catch (e) { $("#status").textContent = e.message; $("#status").className = "status warn"; return; }
  state.filter = null; state.sel = null;
  const ev = state.d.event;
  $("#status").textContent = ev.partial ? "The log pull for this event is still running: numbers will change." : `From ${ev.log_file}`;
  $("#status").className = "status" + (ev.partial ? " warn" : "");
  $("#exShare").href = `/export/${key}?build=shareable`;
  $("#exInternal").href = `/export/${key}?build=internal`;
  $("#exPrint").href = `/export/${key}?build=shareable&view=1`;
  render();
}

// Exported file: show only the Overview, from the embedded data.
function loadStatic() {
  const { build, d } = EMBED, ev = d.event;
  state.d = d;
  document.body.classList.add("static");
  document.querySelectorAll('.side a[data-page="pots"], .side a[data-page="logs"], .side a[data-page="compare"], .side a[data-page="labs"]').forEach((a) => (a.hidden = true));
  $(".pick").hidden = true; $(".export").hidden = true;
  const b = $("#banner");
  b.hidden = false; b.className = "banner" + (build === "internal" ? " internal" : "");
  b.textContent = build === "internal" ? "Internal build: contains identifiers, do not send" : "Shareable build: no identifiers";
  $("#status").textContent = ev.partial ? "Built while the log pull was still running: numbers may be incomplete." : `From ${ev.log_file}`;
  $("#status").className = "status" + (ev.partial ? " warn" : "");
  if (build !== "internal") $("#failCard .sub").textContent = "Solve scripts that exited with an error, grouped by the last line they printed. Log lines are only in the internal build.";
  render();
  $("#defsList").innerHTML = d.tiles.map((t) => `<dt>${esc(t.value)} ${esc(t.label)}</dt><dd>${esc(t.info)}</dd>`).join("");
  $("#defs").hidden = false;
  $("#foot").innerHTML = `Built ${esc(d.built)} from <code>${esc(ev.log_file)}</code> by instruqt-analytics. ` +
    `Cohort: sandboxes whose first log entry falls between ${esc(ev.start)} and ${esc(ev.end)}. ` +
    "Hours are measured from first to last log entry per sandbox, slightly below what Instruqt counts. " +
    "Hours are prepaid in team pots, so an event costs nothing extra until its pot runs out." +
    (ev.partial ? " Built while the log pull was still running." : "");
  $("#foot").hidden = false;
}

function render() {
  const d = state.d, S = d.summary, ev = d.event;
  hidePop();
  $("#title").textContent = ev.title;
  const sb = d.sandboxes;
  $("#subtitle").textContent = sb.length ? `${ev.track_title} · ${local(sb[0].start).toUTCString().slice(0, 16)}, ${hm(sb[0].start)} ${ev.tz_label} · ${ev.track}` : ev.track;
  $("#tiles").innerHTML = d.tiles.map((t, i) => `<div class="tile${t.key === "sandboxes" ? " link" : ""}" data-i="${i}">
      <button class="info" data-i="${i}" aria-label="What is this?">i</button>
      <div class="n">${esc(t.value)}</div><div class="k">${esc(t.label)}</div></div>`).join("");
  $("#tiles").querySelectorAll(".info").forEach((b) => {
    const t = d.tiles[+b.dataset.i];
    b.addEventListener("mouseenter", () => popover(b, t, true));
    b.addEventListener("focus", () => popover(b, t, true));
    b.addEventListener("mouseleave", () => { if (!$("#pop").dataset.pinned) hidePop(); });
    b.addEventListener("blur", () => { if (!$("#pop").dataset.pinned) hidePop(); });
    b.onclick = (e) => { e.stopPropagation(); e.preventDefault(); const p = $("#pop"); p.dataset.pinned = p.dataset.pinned ? "" : "1"; popover(b, t, true); };
  });
  const X = d.excluded || [], xn = $("#excludedNote");
  xn.hidden = !X.length;
  if (X.length) {
    const h = X.reduce((a, x) => a + (x.hours || 0), 0);
    xn.innerHTML = `Left out: ${X.length} facilitator or test sandbox${X.length > 1 ? "es" : ""} (${h.toFixed(1)} h, still counted against the team pot). ` +
      `<a href="#" id="exShow">Show</a><span id="exList" hidden>: ${X.map((x) => `<code>${esc(x.id)}</code> ${esc(x.reason || "")}`).join("; ")}</span>`;
    $("#exShow").onclick = (e) => { e.preventDefault(); const l = $("#exList"); l.hidden = !l.hidden; e.target.textContent = l.hidden ? "Show" : "Hide"; };
  }
  const sbTile = $("#tiles").querySelector(".tile.link");
  if (sbTile) sbTile.onclick = () => $("#sandboxes").scrollIntoView({ behavior: "smooth", block: "start" });
  funnel(); times(); timeline(); standings(); progress(); stages(); stuck(); table(); fails();
  $("#idleNote").textContent = `${S.idle_hours.toFixed(1)} of ${S.hours.toFixed(1)} sandbox hours (${Math.round(100 * (S.idle_share || 0))}%) came after each sandbox's last action. ` +
    `Allowing ${S.grace_min} minutes to wrap up, ${(S.wasted_hours || 0).toFixed(1)} hours were wasted` +
    (S.wasted_pot_share != null ? `: ${(100 * S.wasted_pot_share).toFixed(1)}% of the ${d.team_pot.name} team pot's ${d.team_pot.track_hours} track hours.` : ".") +
    (S.after_end_hours != null ? ` When the session ended at ${hm(S.session_end)}, ${S.running_at_end} sandbox${S.running_at_end === 1 ? " was" : "es were"} still running; ` +
      `${S.after_end_hours.toFixed(1)} sandbox hours came after the end.` : " No session end time is set for this event (config/events.yaml).");
}

function funnel() {
  const C = state.d.challenges, n = state.d.sandboxes.length;
  const W = 560, rowH = 22, gap = 12, left = 210, right = 50, H = C.length * (rowH + gap);
  const s = svg(W, H), max = Math.max(1, ...C.map((c) => c.reached));
  C.forEach((c, i) => {
    const y = i * (rowH + gap), w = Math.max(2, ((W - left - right) * c.reached) / max);
    const g = el("g", { class: "bar-row" }, s);
    el("text", { x: left - 10, y: y + rowH / 2 + 4, "text-anchor": "end", class: "lbl" }, g).textContent = `${c.n}. ${c.title}`;
    el("rect", { x: left, y, width: w, height: rowH, rx: 4, class: "bar-r" + (state.filter && state.filter.type === "stop" && state.filter.n !== c.n ? " dim" : "") }, g);
    el("text", { x: left + w + 8, y: y + rowH / 2 + 4, class: "val" }, g).textContent = c.reached;
    const hit = el("rect", { x: 0, y: y - gap / 2, width: W, height: rowH + gap, class: "bar-hit" }, g);
    hover(hit, `<b>${esc(c.n + ". " + c.title)}</b><br>Reached ${c.reached} of ${n}<br>Passed ${c.passed} · skipped ${c.skipped}<br>Stopped here ${c.stopped_here}`);
    hit.onclick = () => setFilter({ type: "stop", n: c.n, label: `Stopped at ${c.n}` });
  });
  $("#funnel").replaceChildren(s);
}

function times() {
  const C = state.d.challenges, X = state.d.sandboxes;
  const W = 560, rowH = 42, left = 210, right = 20, H = C.length * rowH + 26;
  const vals = X.flatMap((x) => Object.values(x.minutes).filter((v) => v != null));
  const vmax = Math.max(10, ...vals, ...C.map((c) => c.limit || 0)) * 1.05;
  const x = (v) => left + ((W - left - right) * v) / vmax, s = svg(W, H);
  const step = vmax <= 120 ? 15 : 30;
  for (let t = 0; t <= vmax; t += step) {
    el("line", { x1: x(t), x2: x(t), y1: 0, y2: H - 22, class: "gridl" }, s);
    el("text", { x: x(t), y: H - 6, "text-anchor": "middle", class: "axis" }, s).textContent = t;
  }
  C.forEach((c, i) => {
    const y = i * rowH + rowH / 2;
    el("text", { x: left - 10, y: y + 4, "text-anchor": "end", class: "lbl" }, s).textContent = `${c.n}. ${c.title}`;
    if (c.limit) { const l = el("line", { x1: x(c.limit), x2: x(c.limit), y1: y - 15, y2: y + 15, class: "limit" }, s); hover(l, `Time limit ${c.limit} min`); }
    X.filter((sx) => sx.minutes[c.n] != null).forEach((sx, j) => {
      const v = sx.minutes[c.n], jit = ((j * 7) % 5 - 2) * 3;
      const dot = el("circle", { cx: x(v), cy: y + jit, r: 4, class: "dot" + (sx.skipped[c.n] ? " skipd" : "") + (state.sel === sx.id ? " sel" : "") }, s);
      hover(dot, `<b>${esc(sx.id)}</b><br>${v.toFixed(1)} min on ${c.n}. ${esc(c.title)}${sx.passed[c.n] ? "<br>Passed" : ""}${sx.skipped[c.n] ? "<br>Skipped" : ""}`);
      dot.onclick = () => openSandbox(sx.id);
    });
    if (c.median != null) { const m = el("line", { x1: x(c.median), x2: x(c.median), y1: y - 13, y2: y + 13, class: "median" }, s); hover(m, `Median ${c.median} min (n=${c.minutes.length})`); }
  });
  const key = document.createElement("div"); key.className = "key dots";
  key.innerHTML = `<span style="--c:var(--s1)">Did not skip</span><span style="--c:var(--s2)">Skipped</span>`;
  $("#times").replaceChildren(key, s);
}

function timeline() {
  const P = state.d.timeline;
  if (!P.length) { $("#timeline").textContent = "No data"; return; }
  const W = 1100, H = 260, L = 40, R = 16, T = 10, B = 26;
  const t0 = Date.parse(P[0].t), t1 = Date.parse(P[P.length - 1].t), vmax = Math.max(1, ...P.map((p) => p.running));
  const x = (t) => L + ((W - L - R) * (Date.parse(t) - t0)) / Math.max(1, t1 - t0), y = (v) => T + (H - T - B) * (1 - v / vmax);
  const s = svg(W, H);
  const yStep = Math.max(1, Math.ceil(vmax / 4 / 5) * 5);
  for (let v = 0; v <= vmax; v += yStep) {
    el("line", { x1: L, x2: W - R, y1: y(v), y2: y(v), class: "gridl" }, s);
    el("text", { x: L - 6, y: y(v) + 4, "text-anchor": "end", class: "axis" }, s).textContent = v;
  }
  const spanH = (t1 - t0) / 3600e3, tickMin = spanH > 12 ? 180 : spanH > 4 ? 60 : 30;
  // ticks on round local times, independent of the 5-minute data points
  const step = tickMin * 60e3, off = tz() * 3600e3;
  let lastDay = null;
  for (let tt = Math.ceil((t0 + off) / step) * step - off; tt <= t1; tt += step) {
    const iso = new Date(tt).toISOString(), dl = day(iso);
    const label = lastDay !== null && dl !== lastDay ? `${dl.slice(0, -5)} ${hm(iso)}` : hm(iso); lastDay = dl;
    el("text", { x: x(iso), y: H - 6, "text-anchor": "middle", class: "axis" }, s).textContent = label;
  }
  const path = (k) => P.map((p, i) => `${i ? "L" : "M"}${x(p.t).toFixed(1)},${y(p[k]).toFixed(1)}`).join(" ");
  const area = P.map((p, i) => `${i ? "L" : "M"}${x(p.t).toFixed(1)},${y(p.running).toFixed(1)}`).join(" ") + " " +
    [...P].reverse().map((p) => `L${x(p.t).toFixed(1)},${y(p.in_use).toFixed(1)}`).join(" ") + " Z";
  el("path", { d: area, class: "gap" }, s);
  el("path", { d: path("running"), class: "ln ln1" }, s);
  el("path", { d: path("in_use"), class: "ln ln2" }, s);
  const S0 = state.d.summary;
  [["session_start", "Session start"], ["session_end", "Session end"]].forEach(([k, lab]) => {
    const t = S0[k]; if (!t) return;
    const ms = Date.parse(t); if (ms < t0 || ms > t1) return;
    el("line", { x1: x(t), x2: x(t), y1: T, y2: H - B, class: "sess" }, s);
    el("text", { x: x(t) + 4, y: T + 10, class: "sesslbl" }, s).textContent = `${lab} ${hm(t)}`;
  });
  const cross = el("line", { y1: T, y2: H - B, class: "cross", visibility: "hidden" }, s);
  const hit = el("rect", { x: L, y: T, width: W - L - R, height: H - T - B, fill: "transparent" }, s);
  hit.addEventListener("mousemove", (e) => {
    const r = s.getBoundingClientRect(), px = ((e.clientX - r.left) / r.width) * W;
    const i = Math.max(0, Math.min(P.length - 1, Math.round(((px - L) / (W - L - R)) * (P.length - 1))));
    const p = P[i]; cross.setAttribute("x1", x(p.t)); cross.setAttribute("x2", x(p.t)); cross.setAttribute("visibility", "visible");
    showTip(e, `<b>${day(p.t)}, ${hm(p.t)}</b><br>${esc(tzName())}<br>Running ${p.running}<br>Before last action ${p.in_use}<br>Idle ${p.running - p.in_use}`);
  });
  hit.addEventListener("mouseleave", () => { cross.setAttribute("visibility", "hidden"); hideTip(); });
  const d0 = day(P[0].t), d1 = day(P[P.length - 1].t);
  const cap = document.createElement("p"); cap.className = "axiscap";
  cap.textContent = `${d0 === d1 ? d0 : d0 + " to " + d1} · times in ${tzName()}`;
  $("#timeline").replaceChildren(s, cap);
}

function setFilter(f) {
  state.filter = state.filter && f && state.filter.type === f.type && state.filter.n === f.n ? null : f;
  funnel(); table();
  if (state.filter) $("#sandboxes").scrollIntoView({ behavior: "smooth", block: "start" });
}

function table() {
  const d = state.d, n = d.summary.n_challenges;
  const chips = [{ type: "finished", label: "Finished" }, { type: "idle", label: "Idle over 1 h at end" }, { type: "errors", label: "Had errors" }];
  if (state.filter && state.filter.type === "stop") chips.unshift(state.filter);
  $("#filters").innerHTML = chips.map((c, i) => `<button class="chip ${state.filter && state.filter.type === c.type ? "on" : ""}" data-i="${i}">${esc(c.label)}</button>`).join("") +
    (state.filter ? `<button class="chip" data-clear>Clear</button>` : "");
  $("#filters").querySelectorAll("[data-i]").forEach((b) => (b.onclick = () => setFilter(chips[+b.dataset.i])));
  const clr = $("#filters").querySelector("[data-clear]"); if (clr) clr.onclick = () => setFilter(null);
  const f = state.filter;
  let rows = d.sandboxes.filter((x) => !f || (f.type === "stop" ? x.furthest === f.n && !(f.n === n && x.finished)
    : f.type === "finished" ? x.finished : f.type === "idle" ? (x.idle_min || 0) > 60 : x.errors > 0));
  const cols = [["id", "Sandbox"], ["start", "Started"], ["alive_min", "Alive", 1], ["boot_s", "Boot", 1], ["furthest", "Furthest", 1],
    ["finished", "Finished"], ["idle_min", "Idle at end", 1], ["errors", "Errors", 1]];
  const { key, dir } = state.sort;
  rows = [...rows].sort((a, b) => ((a[key] ?? -1) > (b[key] ?? -1) ? dir : (a[key] ?? -1) < (b[key] ?? -1) ? -dir : 0));
  const fmt = { start: hm, alive_min: fmtMin, boot_s: (v) => (v == null ? "–" : fmtMin(v / 60)), finished: (v) => (v ? "Yes" : ""), idle_min: fmtMin };
  $("#sbTable").innerHTML = `<thead><tr>${cols.map(([k, l, num]) => `<th data-k="${k}" class="${num ? "num" : ""}">${l}${key === k ? (dir > 0 ? " ▲" : " ▼") : ""}</th>`).join("")}</tr></thead>
    <tbody>${rows.map((x) => `<tr data-id="${esc(x.id)}">${cols.map(([k, , num]) => `<td class="${num ? "num" : ""}">${esc((fmt[k] || ((v) => v))(x[k]))}</td>`).join("")}</tr>`).join("")}</tbody>`;
  $("#sbTable").querySelectorAll("th").forEach((th) => (th.onclick = () => { state.sort = { key: th.dataset.k, dir: state.sort.key === th.dataset.k ? -state.sort.dir : 1 }; table(); }));
  $("#sbTable").querySelectorAll("tbody tr").forEach((tr) => (tr.onclick = () => openSandbox(tr.dataset.id)));
}

function fails() {
  const F = state.d.failed_skips, C = Object.fromEntries(state.d.challenges.map((c) => [c.n, `${c.n}. ${c.title}`]));
  $("#failCard").hidden = !F.length;
  const g = {};
  F.forEach((f) => { const k = [f.challenge, f.exit, f.output.slice(0, 120)].join("\u0000"); (g[k] = g[k] || { f, n: 0, all: [] }).n++; g[k].all.push(f); });
  const groups = Object.values(g).sort((a, b) => b.n - a.n);
  $("#failTable").innerHTML = `<tr><th>Challenge</th><th>Exit code</th><th>Last output</th><th class="num">Count</th></tr>` +
    groups.map(({ f, n }, i) => `<tr data-i="${i}"><td>${esc(C[f.challenge] || "?")}</td><td>${esc(f.exit)}</td><td><code>${esc(f.output)}</code></td><td class="num">${n}</td></tr>`).join("");
  $("#failTable").querySelectorAll("tr[data-i]").forEach((tr) => (tr.onclick = () => failContext(groups[+tr.dataset.i], C)));
}

// Exported file: log lines come from the page itself (internal build only).
function failStatic(group, C) {
  const file = state.d.event.log_file, title = `Failed skip: ${C[group.f.challenge] || "?"} (${group.n})`;
  const head = (f) => `${esc(f.sandbox)} · ${esc(day(f.t))}, ${hm(f.t)}${f.line ? " · line " + f.line : ""}`;
  if (!group.all.some((f) => f.ctx)) {
    openModal(title, "");
    $("#modalBody").innerHTML = '<p class="sub" style="padding:0 18px">Log lines are only in the internal build of this report, so they are not in this file.</p>' +
      group.all.map((f) => `<div class="ctx"><h3>${head(f)}</h3></div>`).join("");
    return;
  }
  let only = true;
  const draw = () => {
    $("#modalBody").innerHTML = group.all.map((f) => `<div class="ctx"><h3>${head(f)}</h3>${f.ctx ? logHTML(only ? f.ctx.sandbox : f.ctx.raw, f.line) : ""}</div>`).join("");
  };
  openModal(title, `<label><input type="checkbox" id="onlySb" checked> Only that sandbox's lines</label><span class="count">5 lines before and after each failure, from <code>${esc(file)}</code></span>`);
  $("#onlySb").onchange = (e) => { only = e.target.checked; draw(); };
  draw();
}

async function failContext(group, C) {
  if (STATIC) return failStatic(group, C);
  const file = state.d.event.log_file;
  let only = true;
  const draw = async () => {
    $("#modalBody").innerHTML = '<p class="sub" style="padding:0 18px">Loading…</p>';
    const parts = await Promise.all(group.all.map((f) =>
      getJSON(`/api/log?file=${encodeURIComponent(file)}&line=${f.line}&n=5${only ? "&sandbox=" + encodeURIComponent(f.sandbox) : ""}`).then((r) => ({ f, r }))));
    $("#modalBody").innerHTML = parts.map(({ f, r }) => `<div class="ctx"><h3>${esc(f.sandbox)} · ${esc(day(f.t))}, ${hm(f.t)} · line ${f.line}</h3>${logHTML(r.lines, f.line)}</div>`).join("");
  };
  openModal(`Failed skip: ${C[group.f.challenge] || "?"} (${group.n})`,
    `<label><input type="checkbox" id="onlySb" checked> Only that sandbox's lines</label><span class="count">5 lines before and after each failure, from <code>${esc(file)}</code></span>`);
  $("#onlySb").onchange = (e) => { only = e.target.checked; draw(); };
  draw();
}

const ccol = (n) => `var(--c${((n - 1) % 8) + 1})`;
const chName = (n) => { const c = state.d.challenges.find((c) => c.n === n); return c ? `${c.n}. ${c.title}` : `Challenge ${n}`; };
const ranked = () => [...state.d.sandboxes].sort((a, b) => a.rank - b.rank);
function where(x) {
  const n = state.d.summary.n_challenges;
  if (x.finished) return "Finished";
  return x.furthest ? `Stopped at ${chName(x.furthest)}` : "Never reached a challenge";
}

function standings() {
  const C = state.d.challenges;
  const rows = ranked();
  $("#standings").innerHTML = `<tr><th class="num">#</th><th>Sandbox</th><th>Challenges</th><th class="num">Solved</th><th class="num">Skipped</th>
    <th class="num">Failed Checks</th><th class="num">Time to last solve</th><th>Where they ended</th></tr>` +
    rows.map((x) => `<tr data-id="${esc(x.id)}"><td class="num">${x.rank}</td><td>${esc(x.id)}</td><td><span class="pips">${C.map((c) => {
        const cls = c.n in x.skips ? "skip" : c.n in x.passes ? "solved" : x.furthest >= c.n ? "open" : "";
        const what = c.n in x.skips ? "skipped" : c.n in x.passes ? "solved" : x.furthest >= c.n ? "reached, not solved" : "not reached";
        return `<span class="pip ${cls}" style="--pc:${ccol(c.n)}" data-c="${c.n}" data-what="${what}"></span>`; }).join("")}</span></td>
      <td class="num">${x.solved_n}</td><td class="num">${x.skipped_n || ""}</td><td class="num">${x.failed_checks || ""}</td>
      <td class="num">${fmtMin(x.elapsed_min)}</td><td>${esc(where(x))}</td></tr>`).join("");
  $("#standings").querySelectorAll("tr[data-id]").forEach((tr) => {
    tr.onclick = () => openSandbox(tr.dataset.id);
    const x = state.d.sandboxes.find((s) => s.id === tr.dataset.id);
    tr.querySelectorAll(".pip").forEach((pip) => hover(pip, () => pipTip(x, +pip.dataset.c, pip.dataset.what)));
  });
}

function pipTip(x, n, what) {
  const fails = x.attempts.filter((at) => at.challenge === n && at.result === "fail");
  const checks = x.attempts.filter((at) => at.challenge === n).length;
  const seg = x.segments.find((sg) => sg[0] === n);
  const lines = [`<b>${esc(chName(n))}</b>`, `${esc(x.id)}: ${esc(what)}`];
  if (seg) lines.push(`Ready at ${hm(seg[1])}`);
  if (x.minutes[n] != null) lines.push(`Time on it: ${fmtMin(x.minutes[n])}`);
  if (n in x.passes && !(n in x.skips)) lines.push(`Solved at ${hm(x.passes[n])}`);
  if (n in x.skips) lines.push(`Skipped at ${hm(x.skips[n])}`);
  if (checks) lines.push(`Checks: ${checks}${fails.length ? `, ${fails.length} failed` : ""}`);
  if (fails.length) lines.push(`Last failure: ${esc(fails[fails.length - 1].message)}`);
  return `<div class="ptip">${lines.join("<br>")}</div>`;
}

function progress() {
  const C = state.d.challenges, rows = ranked();
  $("#progressKey").innerHTML = C.map((c) => `<span class="sw"><i style="background:${ccol(c.n)}"></i>${esc(c.n + ". " + c.title)}</span>`).join("") +
    `<span class="sw"><i style="background:var(--crit);width:2px"></i>Failed Check</span><span class="sw">○ Solved</span><span class="sw">✕ Skipped</span>`;
  if (!rows.length) { $("#progress").textContent = ""; return; }
  const W = 1100, L = 150, R = 10, T = 22, rowH = 18;
  const t0 = Math.min(...rows.map((x) => Date.parse(x.start))), t1 = Math.max(...rows.map((x) => Date.parse(x.end || x.start)), ...rows.flatMap((x) => x.segments.map((sg) => Date.parse(sg[2]))));
  const H = T + rows.length * rowH + 6, x = (t) => L + ((W - L - R) * (Date.parse(t) - t0)) / Math.max(1, t1 - t0);
  const s = svg(W, H);
  const spanMin = (t1 - t0) / 60e3, step = [5, 10, 15, 30, 60, 120, 240].find((m) => spanMin / m <= 12) || 360;
  const off = tz() * 3600e3, stepMs = step * 60e3;
  for (let tt = Math.ceil((t0 + off) / stepMs) * stepMs - off; tt <= t1; tt += stepMs) {
    const iso = new Date(tt).toISOString();
    el("line", { x1: x(iso), x2: x(iso), y1: T - 4, y2: H, class: "gridl" }, s);
    el("text", { x: x(iso), y: T - 8, "text-anchor": "middle", class: "axis" }, s).textContent = hm(iso);
  }
  rows.forEach((sx, i) => {
    const y = T + i * rowH, g = el("g", { class: "pg-row" }, s);
    const bg = el("rect", { x: 0, y, width: W, height: rowH, class: "pg-bg" }, g);
    bg.onclick = () => openSandbox(sx.id);
    el("text", { x: L - 8, y: y + 13, "text-anchor": "end", class: "pg-who" }, g).textContent = `${sx.rank}. ${sx.id}`;
    const end = sx.end || (sx.segments.length ? sx.segments[sx.segments.length - 1][2] : sx.start);
    el("rect", { x: x(sx.start), y: y + 8, width: Math.max(1, x(end) - x(sx.start)), height: 2, class: "pg-life" }, g);
    sx.segments.forEach(([c, a, b]) => {
      const r = el("rect", { x: x(a), y: y + 3, width: Math.max(2, x(b) - x(a)), height: 12, rx: 3, fill: ccol(c) }, g);
      hover(r, `<b>${esc(sx.id)}</b><br>${esc(chName(c))}<br>${hm(a)} to ${hm(b)}`);
      r.onclick = () => openSandbox(sx.id);
    });
    sx.attempts.filter((at) => at.result === "fail").forEach((at) => {
      const l = el("line", { x1: x(at.t), x2: x(at.t), y1: y + 1, y2: y + 17, class: "pg-fail" }, g);
      hover(l, `<b>${hm(at.t)} failed Check</b><br>${esc(chName(at.challenge))}<br>${esc(at.message)}`);
    });
    Object.entries(sx.passes).forEach(([c, t]) => { if (c in sx.skips) return;
      const d = el("circle", { cx: x(t), cy: y + 9, r: 4, class: "pg-cap" }, g); hover(d, `<b>${hm(t)} solved</b><br>${esc(chName(+c))}`); });
    Object.entries(sx.skips).forEach(([c, t]) => {
      const p = el("path", { d: `M${x(t) - 4} ${y + 5}l8 8m0-8l-8 8`, class: "pg-skip" }, g); hover(p, `<b>${hm(t)} skipped</b><br>${esc(chName(+c))}`); });
  });
  const cap = document.createElement("p"); cap.className = "axiscap"; cap.textContent = `Times in ${tzName()}`;
  $("#progress").replaceChildren(s, cap);
}

function stages() {
  const C = state.d.challenges;
  $("#stages").innerHTML = `<tr><th>Challenge</th><th class="num">Reached</th><th class="num">Solved</th><th class="num">Skipped</th><th class="num">Failed skips</th>
    <th class="num">Median min</th><th class="num">Limit min</th><th class="num">Checks</th><th class="num">Failed</th><th class="num">First try</th></tr>` +
    C.map((c) => `<tr><td><i style="display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:6px;background:${ccol(c.n)}"></i>${esc(c.n + ". " + c.title)}</td>
      <td class="num">${c.reached}</td><td class="num">${c.solved ?? c.passed}</td><td class="num">${c.skipped || ""}</td><td class="num">${c.skip_failed || ""}</td>
      <td class="num">${c.median ?? "–"}</td><td class="num">${c.limit ?? "–"}</td><td class="num">${c.checks}</td><td class="num">${c.failed_checks ?? ""}</td>
      <td class="num">${c.with_checks ? `${c.first_try}/${c.with_checks}` : "–"}</td></tr>`).join("");
}

function stuck() {
  const C = state.d.challenges.filter((c) => (c.failures || []).length);
  $("#stuckCard").hidden = !C.length;
  $("#stuck").innerHTML = `<div class="stuck">${C.map((c) => `<h3><i style="display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:6px;background:${ccol(c.n)}"></i>${esc(c.n + ". " + c.title)}</h3><ul>` +
    c.failures.map((k, i) => `<li data-c="${c.n}" data-i="${i}"><span class="cnt">${k.count}× · ${k.sandboxes.length} sandbox${k.sandboxes.length === 1 ? "" : "es"}</span>
      <span>${esc(k.example)}<span class="who" hidden>${k.sandboxes.map((sid) => `<button data-id="${esc(sid)}">${esc(sid)}</button>`).join("")}</span></span></li>`).join("") + "</ul>").join("")}</div>`;
  $("#stuck").querySelectorAll("li").forEach((li) => (li.onclick = (e) => {
    const b = e.target.closest("button[data-id]");
    if (b) { e.stopPropagation(); return openSandbox(b.dataset.id); }
    const w = li.querySelector(".who"); w.hidden = !w.hidden;
  }));
}

function openSandbox(id) {
  const x = state.d.sandboxes.find((s) => s.id === id); if (!x) return;
  state.sel = id; times();
  const C = Object.fromEntries(state.d.challenges.map((c) => [c.n, c.title]));
  const label = { ready: "Challenge ready", check: "Check", pass: "Check passed", fail: "Check failed", skip: "Skip", "skip failed": "Skip failed", next: "Next" };
  $("#drawerBody").innerHTML = `<h3>${esc(x.id)}</h3><p class="sub">Started ${hm(x.start)}, ended ${hm(x.end)} ${esc(state.d.event.tz_label)}</p>
    <dl><dt>Alive</dt><dd>${fmtMin(x.alive_min)}</dd><dt>Boot</dt><dd>${x.boot_s == null ? "–" : fmtMin(x.boot_s / 60)}${x.pooled ? ` (claimed from a Hot Start pool after waiting ${fmtMin(x.pool_wait_min)})` : ""}</dd>
    ${x.hot_start ? `<dt>Hot Start</dt><dd>${fmtMin(x.hot_start_min)} ${x.hot_start === "unclaimed" ? "(in the pool, never claimed)" : "(in the pool before it was claimed)"}</dd>` : ""}
    <dt>Furthest</dt><dd>${x.furthest ? esc(x.furthest + ". " + C[x.furthest]) : "none"}</dd><dt>Finished</dt><dd>${x.finished ? "Yes" : "No"}</dd>
    <dt>Idle at end</dt><dd>${fmtMin(x.idle_min)}</dd><dt>Errors</dt><dd>${x.errors}</dd>
    <dt>Rank</dt><dd>${x.rank ?? "–"} · ${x.solved_n ?? 0} solved${x.skipped_n ? `, ${x.skipped_n} skipped` : ""}</dd></dl>
    <h3>What happened</h3><ul class="acts">${(() => {
      const fails = (x.attempts || []).filter((at) => at.result === "fail"); let fi = 0, lastCh = null;
      const since = (t) => { const m = Math.round((Date.parse(t) - Date.parse(x.start)) / 60e3); return `+${m} min`; };
      return x.actions.map((a) => {
        if (a.kind === "check" && a.challenge) lastCh = a.challenge;
        const ch = a.challenge || (a.kind === "pass" || a.kind === "fail" ? lastCh : null);
        const msg = a.kind === "fail" && fails[fi] ? fails[fi++].message : "";
        const warn = a.kind === "fail" || a.kind === "skip failed" ? " row-fail" : a.kind === "skip" ? " row-skip" : "";
        return `<li class="${warn.trim()}"><time>${hm(a.t)}</time><span class="since">${since(a.t)}</span><span><span class="k-${a.kind.replace(" ", "")}">${esc(label[a.kind] || a.kind)}</span>
          ${ch ? " · " + esc(ch + ". " + C[ch]) : ""}${msg ? `<span class="msg">${esc(msg)}</span>` : ""}</span></li>`; }).join(""); })()}</ul>`;
  $("#drawer").hidden = false;
}
$("#drawerClose").onclick = () => { $("#drawer").hidden = true; state.sel = null; times(); };
addEventListener("keydown", (e) => { if (e.key === "Escape") { $("#drawer").hidden = true; $("#exportMenu").hidden = true; closeModal(); hidePop(); } });

async function pulls() {
  try {
    const P = await getJSON("/api/pulls");
    $("#pullTable").innerHTML = `<tr><th>File</th><th>Status</th><th class="num">Size</th><th>Last entry (UTC)</th></tr>` +
      P.map((p, i) => `<tr data-f="${esc(p.file)}"><td><code>${esc(p.file)}</code></td><td>${p.running ? "Running" : "Done"}</td><td class="num">${p.mb} MB</td><td>${esc(p.last || "–")}</td></tr>`).join("");
    $("#pullTable").querySelectorAll("tr[data-f]").forEach((tr) => (tr.onclick = () => viewLog(tr.dataset.f)));
  } catch (e) {}
}

function logHTML(lines, hit) {
  return `<pre class="loglines">${lines.map(([n, t]) => `<span class="ln${n === hit ? " hit" : ""}${/ ERROR: /.test(t) ? " err" : ""}"><span class="n">${n}</span>${esc(t)}</span>`).join("")}</pre>`;
}

function viewLog(file) {
  const PAGE = 1000;
  let start = 1, q = "", offset = 0, total = 0;
  openModal(file, `<input id="logQ" type="search" placeholder="Search, e.g. a sandbox ID or 'solve failed'">
    <button id="logPrev">◀ Previous</button><button id="logNext">Next ▶</button><span class="count" id="logCount"></span>`);
  const draw = async () => {
    const u = q ? `/api/log?file=${encodeURIComponent(file)}&q=${encodeURIComponent(q)}&offset=${offset}&limit=${PAGE}`
                : `/api/log?file=${encodeURIComponent(file)}&start=${start}&limit=${PAGE}`;
    $("#logCount").textContent = "Loading…";
    const r = await getJSON(u);
    total = r.total;
    $("#modalBody").innerHTML = r.lines.length ? logHTML(r.lines) : '<p class="sub" style="padding:0 18px">No lines.</p>';
    $("#modalBody").scrollTop = 0;
    const a = q ? offset + 1 : start, b = q ? offset + r.lines.length : start + r.lines.length - 1;
    $("#logCount").textContent = q ? `${total.toLocaleString()} matching lines · showing ${a.toLocaleString()} to ${b.toLocaleString()}`
                                   : `${total.toLocaleString()} lines · showing ${a.toLocaleString()} to ${b.toLocaleString()}`;
    $("#logPrev").disabled = q ? offset === 0 : start === 1;
    $("#logNext").disabled = q ? offset + PAGE >= total : start + PAGE > total;
  };
  $("#logPrev").onclick = () => { if (q) offset = Math.max(0, offset - PAGE); else start = Math.max(1, start - PAGE); draw(); };
  $("#logNext").onclick = () => { if (q) offset += PAGE; else start += PAGE; draw(); };
  let tmo;
  $("#logQ").oninput = (e) => { clearTimeout(tmo); tmo = setTimeout(() => { q = e.target.value.trim(); offset = 0; start = 1; draw(); }, 300); };
  draw();
}

function openModal(title, tools) {
  $("#modalTitle").textContent = title;
  $("#modalTools").innerHTML = tools || "";
  $("#modalBody").innerHTML = "";
  $("#modal").hidden = false;
}
function closeModal() { $("#modal").hidden = true; }
$("#modalClose").onclick = closeModal;
$("#modal").addEventListener("click", (e) => { if (e.target.id === "modal") closeModal(); });

// Info popovers
function popover(btn, t, show) {
  const p = $("#pop");
  if (!show && !p.hidden && p.dataset.key === t.key) return hidePop();
  p.dataset.key = t.key;
  p.innerHTML = `<b>${esc(t.value)} ${esc(t.label)}</b><br>${esc(t.info)}`;
  p.hidden = false;
  const r = btn.getBoundingClientRect();
  p.style.top = r.bottom + 6 + "px";
  const w = p.offsetWidth, side = (document.querySelector(".side:not([hidden])") || { getBoundingClientRect: () => ({ right: 0 }) }).getBoundingClientRect().right;
  const left = r.left + w + 8 <= innerWidth ? r.left : r.right - w;   // open to the right when it fits
  p.style.left = Math.max(side + 8, Math.min(left, innerWidth - w - 8)) + "px";
}
function hidePop() { $("#pop").hidden = true; $("#pop").dataset.key = ""; $("#pop").dataset.pinned = ""; }
document.addEventListener("click", (e) => { if (!e.target.closest(".pop, .info")) hidePop(); });

// Labs: one lab across all its events
let labPickLoaded = false;
async function initLabs() {
  if (!labPickLoaded) {
    labPickLoaded = true;
    const L = await getJSON("/api/labs");
    const sel = $("#labPick");
    sel.innerHTML = L.map((l) => `<option value="${esc(l.track)}">${esc(l.lab)} (${l.events} event${l.events === 1 ? "" : "s"})</option>`).join("");
    const want = new URLSearchParams(location.hash.split("?")[1] || "").get("lab");
    if (want && L.some((l) => l.track === want)) sel.value = want;
    sel.onchange = () => { history.replaceState(null, "", `#/labs?lab=${encodeURIComponent(sel.value)}`); labPage(sel.value); };
  }
  labPage($("#labPick").value);
}

function tilesInto(box, T) {
  box.innerHTML = T.map((t, i) => `<div class="tile" data-i="${i}"><button class="info" data-i="${i}" aria-label="What is this?">i</button>
      <div class="n${typeof t.value === "string" && /[a-z]{3}/i.test(t.value) && !/ (h|min)$|%$/.test(t.value) ? " word" : ""}">${esc(t.value)}</div><div class="k">${esc(t.label)}</div></div>`).join("");
  box.querySelectorAll(".info").forEach((b) => {
    const t = T[+b.dataset.i];
    b.addEventListener("mouseenter", () => popover(b, t, true));
    b.addEventListener("focus", () => popover(b, t, true));
    b.addEventListener("mouseleave", () => { if (!$("#pop").dataset.pinned) hidePop(); });
    b.addEventListener("blur", () => { if (!$("#pop").dataset.pinned) hidePop(); });
    b.onclick = (e) => { e.stopPropagation(); e.preventDefault(); const p = $("#pop"); p.dataset.pinned = p.dataset.pinned ? "" : "1"; popover(b, t, true); };
  });
}

async function labPage(track) {
  if (!track) return;
  const d = await getJSON(`/api/lab?track=${encodeURIComponent(track)}`), S = d.summary;
  hidePop();
  $("#labTitle").textContent = d.title;
  const from = S.logs_from ? new Date(S.logs_from).toISOString().slice(0, 10) : null;
  $("#labSub").textContent = `${d.track}` + (d.team_pot ? ` · build and testing count against the ${d.team_pot} pot` : "") + (from ? ` · logs from ${from}` : "");
  tilesInto($("#labTiles"), d.tiles);
  labHours(d); labPerStage(d); labStages(d); labArrivals(d); labPlaying(d); labUnused(d); labEventsTable(d);
}

const MON = (m) => { const [y, mo] = m.split("-"); return `${MONTHS[+mo - 1]} ${y}`; };
function labHours(d) {
  const kinds = [["event", "Participants at events", "var(--c1)"], ["facilitator", "Facilitators and tests at events", "var(--c3)"], ["build", "Build and testing", "var(--c2)"]];
  const M = d.months, W = 560, H = 240, L = 40, R = 10, T = 12, B = 30;
  const vmax = Math.max(1, ...M.map((m) => m.event + m.facilitator + m.build)) * 1.08;
  const bw = Math.min(56, (W - L - R) / Math.max(1, M.length) - 12);
  const x = (i) => L + ((W - L - R) * (i + 0.5)) / Math.max(1, M.length), y = (v) => T + (H - T - B) * (1 - v / vmax);
  const s = svg(W, H);
  Array.from({ length: 5 }, (_, i) => (vmax * i) / 4).forEach((v) => {
    el("line", { x1: L, x2: W - R, y1: y(v), y2: y(v), class: "gridl" }, s);
    el("text", { x: L - 6, y: y(v) + 4, "text-anchor": "end", class: "axis" }, s).textContent = Math.round(v); });
  M.forEach((m, i) => {
    let acc = 0;
    kinds.forEach(([k, , col]) => {
      const v = m[k]; if (!v) return;
      const r = el("rect", { x: x(i) - bw / 2, y: y(acc + v) + 1, width: bw, height: Math.max(1, y(acc) - y(acc + v) - 2), rx: 3, fill: col }, s);
      acc += v;
      hover(r, `<b>${MON(m.month)}</b><br>${kinds.map(([kk, lab]) => `${lab}: ${m[kk].toFixed(1)} h`).join("<br>")}`);
    });
    el("text", { x: x(i), y: H - 10, "text-anchor": "middle", class: "axis" }, s).textContent = MON(m.month);
    el("text", { x: x(i), y: y(acc) - 5, "text-anchor": "middle", class: "val" }, s).textContent = acc.toFixed(1);
  });
  const S = d.summary;
  $("#labKeyH").innerHTML = kinds.map(([k, lab, col]) => `<span style="--c:${col}">${lab} (${(k === "event" ? S.event_hours : k === "facilitator" ? S.facilitator_hours : S.build_hours).toFixed(1)} h)</span>`).join("");
  $("#labHours").replaceChildren(s);
}

function labPerStage(d) {
  const E = d.events, W = 560, rowH = 30, L = 210, R = 60, T = 8;
  const H = T + rowH * Math.max(1, E.length) + 26;
  const vmax = Math.max(0.5, ...E.map((e) => e.hours_per_stage || 0), d.summary.hours_per_stage || 0) * 1.1;
  const x = (v) => L + (W - L - R) * (v / vmax);
  const s = svg(W, H);
  E.forEach((e, i) => {
    const yy = T + i * rowH;
    el("text", { x: L - 8, y: yy + rowH / 2 + 4, "text-anchor": "end", class: "lbl" }, s).textContent = e.title.length > 30 ? e.title.slice(0, 29) + "…" : e.title;
    if (e.hours_per_stage != null) {
      const r = el("rect", { x: L, y: yy + 6, width: Math.max(2, x(e.hours_per_stage) - L), height: rowH - 12, rx: 4, class: "bar-r" }, s);
      el("text", { x: x(e.hours_per_stage) + 6, y: yy + rowH / 2 + 4, class: "val" }, s).textContent = e.hours_per_stage.toFixed(1) + " h";
      hover(r, `<b>${esc(e.title)}</b><br>${e.hours.toFixed(1)} h for ${e.stages_solved} stages passed<br>${e.sandboxes} sandboxes, ${e.finishers} finished`);
    } else el("text", { x: L + 4, y: yy + rowH / 2 + 4, class: "val" }, s).textContent = "no stages passed";
  });
  const lv = d.summary.hours_per_stage;
  if (lv) {
    el("line", { x1: x(lv), x2: x(lv), y1: T, y2: T + rowH * E.length, class: "cross", "stroke-dasharray": "4 3" }, s);
    el("text", { x: x(lv), y: T + rowH * E.length + 16, "text-anchor": "middle", class: "axis" }, s).textContent = `lab: ${lv.toFixed(1)} h`;
  }
  $("#labPerStage").replaceChildren(s);
}

function labStages(d) {
  const G = d.stages, W = 1100, rowH = 34, L = 230, R = 140, T = 6;
  const H = T + rowH * Math.max(1, G.length) + 8;
  const s = svg(W, H);
  const parts = [["solved", "Passed", "var(--s1)"], ["skipped", "Skipped", "var(--s2)"], ["stopped", "Stopped or still on it", "var(--grid)"]];
  G.forEach((g, i) => {
    const yy = T + i * rowH, n = g.reached || 0;
    el("text", { x: L - 8, y: yy + rowH / 2 + 4, "text-anchor": "end", class: "lbl" }, s).textContent = `${g.n}. ${g.title}`;
    if (!n) { el("text", { x: L + 4, y: yy + rowH / 2 + 4, class: "val" }, s).textContent = "never reached"; return; }
    const v = { solved: g.solved, skipped: g.skipped, stopped: Math.max(0, n - g.solved - g.skipped) };
    let acc = 0;
    const tw = W - L - R;
    parts.forEach(([k, lab, col]) => {
      if (!v[k]) return;
      const w = (tw * v[k]) / n;
      const r = el("rect", { x: L + (tw * acc) / n + 1, y: yy + 7, width: Math.max(1, w - 2), height: rowH - 14, rx: 4, fill: col }, s);
      acc += v[k];
      hover(r, `<b>${esc(g.n + ". " + g.title)}</b><br>Reached by ${n}<br>${parts.map(([kk, ll]) => `${ll}: ${v[kk]} (${Math.round((100 * v[kk]) / n)}%)`).join("<br>")}`);
    });
    el("text", { x: W - R + 8, y: yy + rowH / 2 + 4, class: "val" }, s).textContent = `${Math.round((100 * g.solved) / n)}% of ${n} passed`;
  });
  $("#labKeyS").innerHTML = parts.map(([, lab, col]) => `<span style="--c:${col}">${lab}</span>`).join("");
  $("#labStages").replaceChildren(s);
  const pct = (v) => (v == null ? "–" : Math.round(v * 100) + "%");
  const cols = [["Stage", (g) => `${g.n}. ${esc(g.title)}`], ["Reached", (g) => g.reached, 1], ["Passed", (g) => `${g.solved} (${pct(g.solve_rate)})`, 1],
    ["First check passed", (g) => (g.with_checks ? `${g.first_try} of ${g.with_checks} (${pct(g.first_try_rate)})` : "–"), 1],
    ["Failed checks", (g) => g.failed_checks, 1], ["Failed checks per pass", (g) => g.fails_per_solve ?? "–", 1],
    ["Skipped", (g) => `${g.skipped} (${pct(g.skip_rate)})`, 1], ["Median time", (g) => fmtMin(g.median), 1],
    ["Time limit", (g) => (g.limit ? g.limit + " min" : "–"), 1], ["Over the limit", (g) => (g.over_limit == null ? "–" : `${pct(g.over_limit)} of ${g.timed}`), 1]];
  $("#labStageTable").innerHTML = `<tr>${cols.map(([l, , n]) => `<th class="${n ? "num" : ""}">${l}</th>`).join("")}</tr>` +
    G.map((g) => `<tr>${cols.map(([, f, n]) => `<td class="${n ? "num" : ""}">${f(g)}</td>`).join("")}</tr>`).join("");
}

function labArrivals(d) {
  const E = d.events.filter((e) => e.session_start && e.arrivals.length);
  const box = $("#labArrivals");
  if (!E.length) { box.innerHTML = `<p class="note">No event of this lab has session times yet (config/events.yaml).</p>`; return; }
  const W = 1100, rowH = 34, L = 230, R = 30, T = 8, B = 28;
  const all = E.flatMap((e) => e.arrivals);
  const lo = Math.min(0, ...all) - 2, hi = Math.max(30, ...all) + 2;
  const H = T + rowH * E.length + B, x = (m) => L + ((W - L - R) * (m - lo)) / (hi - lo);
  const s = svg(W, H);
  const step = hi - lo > 120 ? 30 : 15;
  for (let m = Math.ceil(lo / step) * step; m <= hi; m += step) {
    el("line", { x1: x(m), x2: x(m), y1: T, y2: T + rowH * E.length, class: "gridl" }, s);
    el("text", { x: x(m), y: H - 8, "text-anchor": "middle", class: "axis" }, s).textContent = m === 0 ? "start" : (m > 0 ? "+" : "") + m;
  }
  el("line", { x1: x(0), x2: x(0), y1: T, y2: T + rowH * E.length, class: "cross", "stroke-dasharray": "4 3" }, s);
  E.forEach((e, i) => {
    const yy = T + i * rowH + rowH / 2;
    el("text", { x: L - 8, y: yy + 4, "text-anchor": "end", class: "lbl" }, s).textContent = e.title.length > 30 ? e.title.slice(0, 29) + "…" : e.title;
    const med = e.arrival_median;
    e.arrivals.forEach((m, j) => {
      const late = m > med + 15, jit = ((j % 5) - 2) * 3;
      const c = el("circle", { cx: x(m), cy: yy + jit, r: 5, fill: late ? "var(--s2)" : "var(--s1)", class: "cdot", "fill-opacity": 0.8 }, s);
      hover(c, `<b>${esc(e.title)}</b><br>${m >= 0 ? "+" : ""}${Math.round(m)} min from the session start${late ? "<br>Straggler" : ""}`);
    });
    el("line", { x1: x(med), x2: x(med), y1: yy - 11, y2: yy + 11, class: "median" }, s);
    hover(el("rect", { x: x(med) - 4, y: yy - 12, width: 8, height: 24, fill: "transparent" }, s),
      `<b>${esc(e.title)}</b><br>Median: ${Math.round(med)} min from the start<br>${e.late} straggler${e.late === 1 ? "" : "s"} of ${e.arrivals.length}`);
  });
  box.replaceChildren(s);
}

function labPlaying(d) {
  const E = d.events.filter((e) => e.playing.length && e.players);
  const box = $("#labPlaying");
  if (!E.length) { box.innerHTML = `<p class="note">No event of this lab has session times yet (config/events.yaml).</p>`; $("#labKeyP").innerHTML = ""; return; }
  const W = 1100, H = 260, L = 44, R = 16, T = 12, B = 30;
  const pts = E.flatMap((e) => e.playing.map((p) => p[0]));
  const lo = Math.min(...pts, 0), hi = Math.max(...pts, ...E.map((e) => e.session_len || 0));
  const x = (m) => L + ((W - L - R) * (m - lo)) / Math.max(1, hi - lo), y = (v) => T + (H - T - B) * (1 - v);
  const s = svg(W, H);
  [0, 0.25, 0.5, 0.75, 1].forEach((v) => { el("line", { x1: L, x2: W - R, y1: y(v), y2: y(v), class: "gridl" }, s);
    el("text", { x: L - 6, y: y(v) + 4, "text-anchor": "end", class: "axis" }, s).textContent = Math.round(v * 100) + "%"; });
  const step = hi - lo > 240 ? 60 : 30;
  for (let m = Math.ceil(lo / step) * step; m <= hi; m += step) el("text", { x: x(m), y: H - 8, "text-anchor": "middle", class: "axis" }, s).textContent = relLabel(m);
  E.forEach((e, k) => {
    const col = evCol(d.events.indexOf(e));
    if (e.session_len) el("line", { x1: x(e.session_len), x2: x(e.session_len), y1: T, y2: H - B, stroke: col, "stroke-dasharray": "5 4", "stroke-width": 1.5 }, s);
    el("path", { d: e.playing.map((p, j) => `${j ? "L" : "M"}${x(p[0])},${y(p[1] / e.players)}`).join(" "), class: "cline", stroke: col }, s);
    const hit = el("path", { d: e.playing.map((p, j) => `${j ? "L" : "M"}${x(p[0])},${y(p[1] / e.players)}`).join(" "), stroke: "transparent", "stroke-width": 12, fill: "none" }, s);
    hit.addEventListener("mousemove", (ev) => {
      const r = s.getBoundingClientRect(), m = lo + ((ev.clientX - r.left) * (W / r.width) - L) * (hi - lo) / (W - L - R);
      const p = e.playing.reduce((a, b) => (Math.abs(b[0] - m) < Math.abs(a[0] - m) ? b : a));
      showTip(ev, `<b>${esc(e.title)}</b><br>${relLabel(p[0])}: ${p[1]} of ${e.players} still playing (${Math.round((100 * p[1]) / e.players)}%)`);
    });
    hit.addEventListener("mouseleave", hideTip);
  });
  $("#labKeyP").innerHTML = E.map((e) => `<span style="--c:${evCol(d.events.indexOf(e))}">${esc(e.title)}</span>`).join("");
  box.replaceChildren(s);
}

function labUnused(d) {
  const E = d.events, W = 1100, rowH = 30, L = 230, R = 150, T = 6;
  const H = T + rowH * Math.max(1, E.length) + 8;
  const parts = [["never_started_hours", "Never reached the first challenge", "var(--c4)"], ["unused_hours", "Reached it, nothing pressed", "var(--c2)"]];
  const vmax = Math.max(0.5, ...E.map((e) => e.never_started_hours + e.unused_hours)) * 1.05;
  const x = (v) => L + ((W - L - R) * v) / vmax;
  const s = svg(W, H);
  E.forEach((e, i) => {
    const yy = T + i * rowH;
    el("text", { x: L - 8, y: yy + rowH / 2 + 4, "text-anchor": "end", class: "lbl" }, s).textContent = e.title.length > 30 ? e.title.slice(0, 29) + "…" : e.title;
    let acc = 0;
    parts.forEach(([k, , col]) => {
      if (!e[k]) return;
      const r = el("rect", { x: x(acc) + (acc ? 1 : 0), y: yy + 6, width: Math.max(2, x(acc + e[k]) - x(acc) - (acc ? 2 : 0)), height: rowH - 12, rx: 4, fill: col }, s);
      acc += e[k];
      hover(r, `<b>${esc(e.title)}</b><br>Never reached the first challenge: ${e.never_started} (${e.never_started_hours.toFixed(1)} h)<br>Reached it, nothing pressed: ${e.unused} (${e.unused_hours.toFixed(1)} h)<br>${e.hours ? Math.round((100 * acc) / e.hours) : 0}% of the event's ${e.hours.toFixed(1)} h`);
    });
    const tot = e.never_started_hours + e.unused_hours;
    el("text", { x: x(tot) + 6, y: yy + rowH / 2 + 4, class: "val" }, s).textContent = tot ? `${tot.toFixed(1)} h (${Math.round((100 * tot) / Math.max(0.01, e.hours))}%)` : "none";
  });
  $("#labKeyU").innerHTML = parts.map(([, lab, col]) => `<span style="--c:${col}">${lab}</span>`).join("");
  $("#labUnused").replaceChildren(s);
}

function labEventsTable(d) {
  const dayOf = (e) => { const t = new Date(Date.parse(e.start) + e.tz_hours * 3600e3); return `${t.getUTCDate()} ${MONTHS[t.getUTCMonth()]} ${t.getUTCFullYear()}`; };
  $("#labEvents").innerHTML = `<tr><th>Event</th><th>Date</th><th class="num">Sandboxes</th><th class="num">Finished</th><th class="num">Stages passed</th><th class="num">Sandbox hours</th><th class="num">Facilitators and tests</th><th class="num">Hours per stage passed</th></tr>` +
    d.events.map((e) => `<tr data-k="${esc(e.key)}"><td>${esc(e.title)}</td><td>${dayOf(e)}</td><td class="num">${e.sandboxes}</td><td class="num">${e.finishers}</td><td class="num">${e.stages_solved}</td>` +
      `<td class="num">${e.hours.toFixed(1)}</td><td class="num">${e.facilitator_hours ? e.facilitator_hours.toFixed(1) : "–"}</td><td class="num">${e.hours_per_stage == null ? "–" : e.hours_per_stage.toFixed(1) + " h"}</td></tr>`).join("");
  $("#labEvents").querySelectorAll("tr[data-k]").forEach((tr) => (tr.onclick = () => { location.hash = `#/overview?event=${encodeURIComponent(tr.dataset.k)}`; $("#event").value = tr.dataset.k; load(tr.dataset.k); }));
}

// Compare
let labsLoaded = false;
async function initCompare() {
  if (!labsLoaded) {
    labsLoaded = true;
    const L = await getJSON("/api/labs");
    const sel = $("#lab");
    sel.innerHTML = L.map((l) => `<option value="${esc(l.track)}">${esc(l.lab)} (${l.events} event${l.events === 1 ? "" : "s"})</option>`).join("");
    const want = new URLSearchParams(location.hash.split("?")[1] || "").get("lab");
    if (want && L.some((l) => l.track === want)) sel.value = want;
    sel.onchange = () => { history.replaceState(null, "", `#/compare?lab=${encodeURIComponent(sel.value)}`); compareLab(sel.value); };
  }
  allEvents();
  compareLab($("#lab").value);
}

function lineCats(el_, events, key, pct, keyEl, wide) {
  const C = events[0] ? events[0].challenges : [];
  const W = wide ? 1100 : 560, H = 230, L = 40, R = 16, T = 12, B = 34;
  const vals = events.flatMap((e) => e.challenges.map((c) => c[key]).filter((v) => v != null));
  const vmax = pct ? 1 : Math.max(10, ...vals, ...C.map((c) => c.limit || 0)) * 1.08;
  const nC = Math.max(1, ...events.map((e) => e.challenges.length));
  const x = (i) => L + ((W - L - R) * (nC === 1 ? 0.5 : i / (nC - 1))), y = (v) => T + (H - T - B) * (1 - v / vmax);
  const s = svg(W, H);
  const ticks = pct ? [0, 0.25, 0.5, 0.75, 1] : Array.from({ length: 5 }, (_, i) => Math.round((vmax * i) / 4));
  ticks.forEach((v) => { el("line", { x1: L, x2: W - R, y1: y(v), y2: y(v), class: "gridl" }, s);
    el("text", { x: L - 6, y: y(v) + 4, "text-anchor": "end", class: "axis" }, s).textContent = pct ? Math.round(v * 100) + "%" : v; });
  for (let i = 0; i < nC; i++) el("text", { x: x(i), y: H - 14, "text-anchor": "middle", class: "axis" }, s).textContent = `Ch ${i + 1}`;
  if (!pct) (events[0] ? events[0].challenges : []).forEach((c, i) => { if (c.limit) el("line", { x1: x(i) - 10, x2: x(i) + 10, y1: y(c.limit), y2: y(c.limit), class: "limit" }, s); });
  events.forEach((e, k) => {
    const col = `var(--c${(k % 8) + 1})`;
    const pts = e.challenges.map((c, i) => [i, c[key]]).filter(([, v]) => v != null);
    if (pts.length > 1) el("path", { d: pts.map(([i, v], j) => `${j ? "L" : "M"}${x(i)},${y(v)}`).join(" "), class: "cline", stroke: col }, s);
    pts.forEach(([i, v]) => { const c = e.challenges[i]; const d = el("circle", { cx: x(i), cy: y(v), r: 5, fill: col, class: "cdot" }, s);
      hover(d, `<b>${esc(e.title)}</b><br>${esc(c.n + ". " + c.title)}<br>${pct ? Math.round(v * 100) + "%" : v + " min"}`); });
  });
  keyEl.innerHTML = events.map((e, k) => `<span style="--c:var(--c${(k % 8) + 1})">${esc(e.title)}</span>`).join("");
  el_.replaceChildren(s);
}

const ALLCOLS = [
  ["title", "Event"], ["lab", "Lab"], ["start", "Date"], ["team_pot", "Team pot"], ["sandboxes", "Sandboxes", 1], ["hours", "Sandbox hours", 1], ["hot_start_hours", "of which Hot Start", 1],
  ["finishers", "Finished", 1], ["idle_share", "After last action", 1], ["wasted_hours", "Wasted hours", 1], ["wasted_pot_share", "Wasted, % of pot", 1],
  ["running_at_end", "Running at session end", 1], ["after_end_hours", "Hours after session end", 1]];
let allSort = { key: "start", dir: 1 }, allRows = null;
async function allEvents() {
  if (!allRows) allRows = (await getJSON("/api/all-events")).events;
  const R = [...allRows].sort((a, b) => { const k = allSort.key, va = a[k] ?? -1, vb = b[k] ?? -1; return va > vb ? allSort.dir : va < vb ? -allSort.dir : 0; });
  const dayOf = (e) => { const d = new Date(Date.parse(e.start) + e.tz_hours * 3600e3); return `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]} ${d.getUTCFullYear()}`; };
  const f = { start: (v, r) => dayOf(r), hours: (v) => v.toFixed(1), hot_start_hours: (v) => (v ? v.toFixed(1) : "–"), idle_share: (v) => (v == null ? "–" : Math.round(v * 100) + "%"),
    wasted_hours: (v) => (v == null ? "–" : v.toFixed(1)), wasted_pot_share: (v) => (v == null ? "–" : (100 * v).toFixed(1) + "%"),
    after_end_hours: (v) => (v == null ? "–" : v.toFixed(1)), running_at_end: (v) => (v == null ? "–" : v),
    sandboxes: (v, r) => v + (r.excluded ? ` (+${r.excluded})` : "") };
  const sum = (k) => allRows.reduce((a, r) => a + (r[k] || 0), 0);
  const tot = { title: "All events", lab: "", start: "", team_pot: "", sandboxes: sum("sandboxes"), hours: sum("hours").toFixed(1), hot_start_hours: sum("hot_start_hours").toFixed(1), finishers: sum("finishers"),
    idle_share: Math.round((100 * sum("idle_hours")) / Math.max(1, sum("hours"))) + "%", wasted_hours: sum("wasted_hours").toFixed(1), wasted_pot_share: "",
    running_at_end: "", after_end_hours: sum("after_end_hours").toFixed(1) };
  $("#allTable").innerHTML = `<tr>${ALLCOLS.map(([k, l, num]) => `<th data-k="${k}" class="${num ? "num" : ""}">${l}${allSort.key === k ? (allSort.dir > 0 ? " ▲" : " ▼") : ""}</th>`).join("")}</tr>` +
    R.map((r) => `<tr data-k="${esc(r.key)}">${ALLCOLS.map(([k, , num]) => `<td class="${num ? "num" : ""}">${esc(f[k] ? f[k](r[k], r) : r[k])}</td>`).join("")}</tr>`).join("") +
    `<tr class="total">${ALLCOLS.map(([k, , num]) => `<td class="${num ? "num" : ""}">${esc(tot[k] ?? "")}</td>`).join("")}</tr>`;
  $("#allTable").querySelectorAll("th").forEach((th) => (th.onclick = () => { allSort = { key: th.dataset.k, dir: allSort.key === th.dataset.k ? -allSort.dir : 1 }; allEvents(); }));
  $("#allTable").querySelectorAll("tr[data-k]").forEach((tr) => (tr.onclick = () => { location.hash = `#/overview?event=${encodeURIComponent(tr.dataset.k)}`; $("#event").value = tr.dataset.k; load(tr.dataset.k); }));
}

const evCol = (k) => `var(--c${(k % 8) + 1})`;
const evKey = (E) => E.map((e, k) => `<span style="--c:${evCol(k)}">${esc(e.title)}</span>`).join("");

function cmpFunnel(E) {
  const C = E.length ? E.reduce((a, e) => (e.challenges.length > a.length ? e.challenges : a), []) : [];
  const total = E.reduce((a, e) => a + e.sandboxes, 0);
  const W = 1100, rowH = 22, gap = 12, L = 230, R = 70, H = C.length * (rowH + gap);
  const s = svg(W, H), x = (v) => ((W - L - R) * v) / Math.max(1, total);
  C.forEach((c, i) => {
    const y = i * (rowH + gap);
    el("text", { x: L - 10, y: y + rowH / 2 + 4, "text-anchor": "end", class: "lbl" }, s).textContent = `${c.n}. ${c.title}`;
    let at = L, sum = 0;
    E.forEach((e, k) => {
      const ch = e.challenges.find((z) => z.n === c.n); const v = ch ? ch.reached_n : 0; sum += v;
      if (!v) return;
      const w = x(v), r = el("rect", { x: at, y, width: Math.max(1, w - 2), height: rowH, rx: 3, fill: evCol(k) }, s);
      hover(r, `<b>${esc(e.title)}</b><br>${esc(c.n + ". " + c.title)}<br>${v} of ${e.sandboxes} sandboxes reached it (${Math.round((100 * v) / Math.max(1, e.sandboxes))}%)`);
      at += w;
    });
    el("text", { x: at + 8, y: y + rowH / 2 + 4, class: "val" }, s).textContent = `${sum} of ${total} (${Math.round((100 * sum) / Math.max(1, total))}%)`;
  });
  $("#cmpKeyF").innerHTML = evKey(E);
  $("#cmpFunnel").replaceChildren(s);
}

function cmpSpread(E) {
  const C = E.length ? E.reduce((a, e) => (e.challenges.length > a.length ? e.challenges : a), []) : [];
  const W = 1100, rowH = 46, L = 230, R = 20, H = C.length * rowH + 26;
  const vals = E.flatMap((e) => e.challenges.flatMap((c) => c.minutes || []));
  const vmax = Math.max(10, ...vals, ...C.map((c) => c.limit || 0)) * 1.05;
  const x = (v) => L + ((W - L - R) * v) / vmax, s = svg(W, H);
  const step = vmax <= 120 ? 15 : 30;
  for (let t = 0; t <= vmax; t += step) {
    el("line", { x1: x(t), x2: x(t), y1: 0, y2: H - 22, class: "gridl" }, s);
    el("text", { x: x(t), y: H - 6, "text-anchor": "middle", class: "axis" }, s).textContent = t;
  }
  C.forEach((c, i) => {
    const y = i * rowH + rowH / 2;
    el("text", { x: L - 10, y: y + 4, "text-anchor": "end", class: "lbl" }, s).textContent = `${c.n}. ${c.title}`;
    if (c.limit) { const l = el("line", { x1: x(c.limit), x2: x(c.limit), y1: y - 17, y2: y + 17, class: "limit" }, s); hover(l, `Time limit ${c.limit} min`); }
    const all = [];
    E.forEach((e, k) => {
      const ch = e.challenges.find((z) => z.n === c.n); if (!ch) return;
      (ch.minutes || []).forEach((v, j) => {
        all.push(v);
        const jit = (((j * 7 + k * 3) % 7) - 3) * 3;
        const d = el("circle", { cx: x(v), cy: y + jit, r: 4, fill: evCol(k), "fill-opacity": 0.7, stroke: "var(--card)", "stroke-width": 1 }, s);
        hover(d, `<b>${esc(e.title)}</b><br>${esc(c.n + ". " + c.title)}<br>${v.toFixed(1)} min`);
      });
    });
    if (all.length) {
      const sorted = [...all].sort((a, b) => a - b), md = sorted[Math.floor((sorted.length - 1) / 2)];
      const m = el("line", { x1: x(md), x2: x(md), y1: y - 15, y2: y + 15, class: "median" }, s);
      hover(m, `Median across all events: ${md.toFixed(1)} min (n=${all.length})`);
    }
  });
  $("#cmpKeyT").innerHTML = evKey(E);
  const cap = document.createElement("p"); cap.className = "axiscap"; cap.textContent = "Minutes";
  $("#cmpSpread").replaceChildren(s, cap);
}

function relLabel(m) {
  if (m === 0) return "start";
  const a = Math.abs(Math.round(m)), h = Math.floor(a / 60), mm = a % 60;
  return (m > 0 ? "+" : "−") + [h ? `${h} h` : "", mm ? `${mm} min` : ""].filter(Boolean).join(" ");
}

function cmpTimeline(E) {
  const W = 1100, H = 260, L = 40, R = 16, T = 12, B = 26;
  const pts = E.map((e) => e.timeline.points || []);
  const xmin = Math.min(0, ...pts.flat().map((p) => p[0])), xmax = Math.max(30, ...pts.flat().map((p) => p[0]));
  const vmax = Math.max(1, ...pts.flat().map((p) => p[1]));
  const x = (m) => L + ((W - L - R) * (m - xmin)) / (xmax - xmin), y = (v) => T + (H - T - B) * (1 - v / vmax);
  const s = svg(W, H);
  const yStep = Math.max(1, Math.ceil(vmax / 4 / 5) * 5);
  for (let v = 0; v <= vmax; v += yStep) {
    el("line", { x1: L, x2: W - R, y1: y(v), y2: y(v), class: "gridl" }, s);
    el("text", { x: L - 6, y: y(v) + 4, "text-anchor": "end", class: "axis" }, s).textContent = v;
  }
  const tick = xmax - xmin > 600 ? 120 : 30;
  for (let m = Math.ceil(xmin / tick) * tick; m <= xmax; m += tick) {
    el("text", { x: x(m), y: H - 6, "text-anchor": "middle", class: "axis" }, s).textContent = relLabel(m);
  }
  E.forEach((e, k) => {
    const P = pts[k]; if (!P.length) return;
    el("path", { d: P.map(([m, v], i) => `${i ? "L" : "M"}${x(m).toFixed(1)},${y(v).toFixed(1)}`).join(" "), class: "cline", stroke: evCol(k) }, s);
    if (e.timeline.session_len != null) {
      const ln = el("line", { x1: x(e.timeline.session_len), x2: x(e.timeline.session_len), y1: T, y2: H - B, stroke: evCol(k), "stroke-width": 1.5, "stroke-dasharray": "5 4" }, s);
      hover(ln, `<b>${esc(e.title)}</b><br>Session end, ${e.timeline.session_len} min after the start`);
    }
  });
  const cross = el("line", { y1: T, y2: H - B, class: "cross", visibility: "hidden" }, s);
  const hit = el("rect", { x: L, y: T, width: W - L - R, height: H - T - B, fill: "transparent" }, s);
  hit.addEventListener("mousemove", (ev) => {
    const r = s.getBoundingClientRect(), m = xmin + (((ev.clientX - r.left) / r.width) * W - L) / (W - L - R) * (xmax - xmin);
    cross.setAttribute("x1", x(m)); cross.setAttribute("x2", x(m)); cross.setAttribute("visibility", "visible");
    const rows = E.map((e, k) => { const P = pts[k]; let best = null; P.forEach((p) => { if (p[0] <= m) best = p; });
      return `<span style="color:${evCol(k)}">●</span> ${esc(e.title)}: ${best && m <= P[P.length - 1][0] ? best[1] : "–"}`; });
    showTip(ev, `<b>${relLabel(Math.round(m))}</b><br>${rows.join("<br>")}`);
  });
  hit.addEventListener("mouseleave", () => { cross.setAttribute("visibility", "hidden"); hideTip(); });
  $("#cmpKeyL").innerHTML = evKey(E);
  const cap = document.createElement("p"); cap.className = "axiscap"; cap.textContent = "Time since the session start (or the first sandbox)";
  $("#cmpTimeline").replaceChildren(s, cap);
}
function metricChart(lab, E, m, dayOf) {
  const [label, text, val, unit, what] = m;
  const vals = E.map((e) => val(e));
  const nums = vals.filter((v) => v != null);
  const vmax = Math.max(1e-9, ...nums), mean = nums.length ? nums.reduce((a, b) => a + b, 0) / nums.length : null;
  const W = 1000, rowH = 30, gap = 10, L = 300, R = 110, T = 8, H = T + E.length * (rowH + gap) + 24;
  const x = (v) => L + ((W - L - R) * v) / vmax, s = svg(W, H);
  E.forEach((e, k) => {
    const y = T + k * (rowH + gap), v = vals[k];
    el("text", { x: L - 10, y: y + rowH / 2 - 2, "text-anchor": "end", class: "lbl" }, s).textContent = e.title;
    el("text", { x: L - 10, y: y + rowH / 2 + 12, "text-anchor": "end", class: "axis" }, s).textContent = dayOf(e);
    if (v == null) { el("text", { x: L + 6, y: y + rowH / 2 + 4, class: "val" }, s).textContent = "no value"; return; }
    const r = el("rect", { x: L, y, width: Math.max(2, x(v) - L), height: rowH, rx: 4, fill: `var(--c${(k % 8) + 1})` }, s);
    hover(r, `<b>${esc(e.title)}</b><br>${esc(label)}: ${esc(text(e))}`);
    el("text", { x: x(v) + 8, y: y + rowH / 2 + 4, class: "val" }, s).textContent = text(e);
  });
  if (mean != null && nums.length > 1) {
    el("line", { x1: x(mean), x2: x(mean), y1: T - 4, y2: H - 20, class: "sess" }, s);
    el("text", { x: x(mean), y: H - 6, "text-anchor": "middle", class: "sesslbl" }, s).textContent = `average ${mean.toFixed(1)}${unit}`;
  }
  openModal(`${label}: ${lab}`, `<span class="count">${esc(what || "")}</span>`);
  const wrap = document.createElement("div"); wrap.style.padding = "8px 18px 14px"; wrap.appendChild(s);
  $("#modalBody").replaceChildren(wrap);
}

async function compareLab(track) {
  $("#cmpTable").innerHTML = '<tr><td class="sub">Loading…</td></tr>';
  const r = await getJSON(`/api/compare?track=${encodeURIComponent(track)}`);
  const E = r.events;
  const dayOf = (e) => { const d = new Date(Date.parse(e.start) + e.tz_hours * 3600e3); return `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]} ${d.getUTCFullYear()}`; };
  const pct = (v) => (v == null ? "–" : Math.round(v * 100) + "%");
  const num = (v, dgt = 1) => (v == null ? "–" : (+v).toFixed(dgt));
  // [label, text for the table, numeric value for the chart (or null), unit for the chart, what the number means]
  const metrics = [
    ["Date", (e) => dayOf(e), null], ["Team pot", (e) => e.team_pot, null],
    ["Sandboxes", (e) => e.sandboxes + (e.excluded ? ` (+${e.excluded} left out)` : ""), (e) => e.sandboxes, "", "Participant sandboxes (facilitators and tests left out)."],
    ["Sandbox hours", (e) => num(e.hours), (e) => e.hours, " h", "All sandbox time, including Hot Start pool time."],
    ["of which Hot Start", (e) => (e.hot_start_hours ? num(e.hot_start_hours) : "–"), (e) => e.hot_start_hours || 0, " h", "Time in a Hot Start pool, until claimed or for the whole life if never claimed."],
    ["Hours per sandbox", (e) => num(e.hours_per_sandbox, 2), (e) => e.hours_per_sandbox, " h", "Sandbox hours divided by sandboxes."],
    ["Share of team pot", (e) => (e.pot_share == null ? "–" : (100 * e.pot_share).toFixed(1) + "%"), (e) => (e.pot_share == null ? null : 100 * e.pot_share), "%", "Track hours as a share of the team pot's track hours."],
    ["Finished", (e) => `${e.finishers} (${pct(e.finish_rate)})`, (e) => (e.finish_rate == null ? null : 100 * e.finish_rate), "%", "Share of sandboxes that passed or skipped the last challenge."],
    ["Hours per finisher", (e) => num(e.hours_per_finisher), (e) => e.hours_per_finisher, " h", "Sandbox hours divided by sandboxes that finished. Events with no finishers have no bar."],
    ["Median boot", (e) => (e.median_boot_s == null ? "–" : fmtMin(e.median_boot_s / 60)), (e) => (e.median_boot_s == null ? null : e.median_boot_s / 60), " min", "Participant's wait from asking for the lab to the first challenge being ready."],
    ["From a Hot Start pool", (e) => (e.pooled ? `${e.pooled} (median wait ${fmtMin(e.median_pool_wait_min)})` : "–"), (e) => e.median_pool_wait_min || 0, " min", "Median time pooled sandboxes waited to be claimed."],
    ["Hours after last action", (e) => pct(e.idle_share), (e) => (e.idle_share == null ? null : 100 * e.idle_share), "%", "Share of sandbox hours after each sandbox's last Check, Skip or Next."],
    ["Wasted hours", (e) => num(e.wasted_hours), (e) => e.wasted_hours, " h", "Sandbox hours more than 15 minutes after each sandbox's last action."],
    ["Failed Checks", (e) => e.failed_checks, (e) => e.failed_checks, "", "Checks that didn't pass, across all sandboxes."],
  ];
  if (!E.length) { $("#cmpTable").innerHTML = '<tr><td class="sub">No events with logs for this lab.</td></tr>'; return; }
  const canChart = E.length > 1;
  $("#cmpTable").className = "cmp" + (canChart ? " clickable" : "");
  $("#cmpTable").innerHTML = `<tr><th></th>${E.map((e) => `<th class="ev num"><a href="#/overview?event=${encodeURIComponent(e.key)}" data-k="${esc(e.key)}">${esc(e.title)}</a></th>`).join("")}</tr>` +
    metrics.map(([lab, f, v], i) => `<tr${canChart && v ? ` data-m="${i}" title="Compare across events"` : ""}><td class="lab">${esc(lab)}${canChart && v ? ' <span class="chartico" aria-hidden="true">▸</span>' : ""}</td>${E.map((e) => `<td class="num">${esc(f(e))}</td>`).join("")}</tr>`).join("");
  $("#cmpTable").querySelectorAll("a[data-k]").forEach((a) => (a.onclick = (ev) => { ev.preventDefault(); ev.stopPropagation(); location.hash = `#/overview?event=${encodeURIComponent(a.dataset.k)}`; $("#event").value = a.dataset.k; load(a.dataset.k); }));
  $("#cmpTable").querySelectorAll("tr[data-m]").forEach((tr) => (tr.onclick = () => metricChart(r.lab, E, metrics[+tr.dataset.m], dayOf)));
  $("#cmpNote").textContent = canChart ? "Click a row to compare that number across the events. Click an event's name to open it in Overview." : "Click the event's name to open it in Overview. Comparisons need more than one event on the lab.";
  cmpFunnel(E); cmpSpread(E); cmpTimeline(E);
  lineCats($("#cmpReached"), E, "reached", true, $("#cmpKey1"));
  lineCats($("#cmpSolved"), E, "solved", true, $("#cmpKey2"));
  lineCats($("#cmpTimes"), E, "median", false, $("#cmpKey3"), true);
}
// Team pots
async function pots() {
  $("#pots").innerHTML = '<p class="sub">Working out hours from the logs…</p>';
  const u = await getJSON("/api/pots");
  const fmtH = (h) => (h == null ? "–" : h.toLocaleString(undefined, { maximumFractionDigits: 1 }));
  const meter = (label, used, cap, src, part) => {
    const pct = cap ? Math.min(100, (100 * used) / cap) : 0;
    return `<div class="meter"><div class="lab"><span>${esc(label)}</span><span>${fmtH(used)} of ${fmtH(cap)} h${cap ? ` · ${Math.round((100 * used) / cap)}%` : ""}</span></div>
      <div class="track"><div class="fill${part ? " part" : ""}" style="width:${pct}%"></div></div><div class="src">${src}</div></div>`;
  };
  $("#pots").innerHTML = u.pots.map((p) => {
    const r = (p.readings || [])[0];
    const ev = p.by_event.map((e) => `<tr><td>${esc(e.title)}</td><td class="num">${fmtH(e.hours)}</td></tr>`).join("") +
      (p.facilitator_hours ? `<tr><td>Facilitator and test sandboxes during events</td><td class="num">${fmtH(p.facilitator_hours)}</td></tr>` : "") +
      (p.outside_hours ? `<tr><td>Outside events (testing, development, other plays)</td><td class="num">${fmtH(p.outside_hours)}</td></tr>` : "");
    return `<section class="card pot"><h2>${esc(p.name)} team pot</h2>
      <p class="kind">${[esc(p.kind || ""), p.price_usd != null ? `$${p.price_usd.toLocaleString()}` : "", p.start || p.end ? `${esc(p.start || "")} to ${esc(p.end || "")}` : ""].filter(Boolean).join(" · ")}</p>
      ${p.status ? `<p class="statusnote">${esc(p.status)}</p>` : ""}
      <div class="meters">
        ${r ? meter("Track hours (Instruqt dashboard)", r.track_hours_used, p.track_hours, `Reading of ${esc(r.date)}${r.note ? ". " + esc(r.note) : ""}`) :
              meter("Track hours (Instruqt dashboard)", 0, p.track_hours, "No dashboard reading recorded yet.")}
        ${r && r.hot_start_hours_used != null ? meter("Hot Start hours (Instruqt dashboard)", r.hot_start_hours_used, p.hot_start_hours, `Reading of ${esc(r.date)}`) :
              meter("Hot Start hours (Instruqt dashboard)", 0, p.hot_start_hours, "No dashboard reading recorded yet.")}
        ${meter("Track hours in the pulled logs", p.track_log_hours ?? p.log_hours, p.track_hours, "Sandbox time from the log files below, minus Hot Start pool time. Measured like Instruqt's Usage report, which runs a little differently from the dashboard.", true)}
        ${p.hot_start_hours ? meter("Hot Start hours in the pulled logs", p.hot_start_log_hours || 0, p.hot_start_hours, "Time sandboxes waited in a Hot Start pool, until claimed or for their whole life if never claimed.", true) : ""}
      </div>
      ${ev ? `<div class="scroll"><table><tr><th>Where the logged hours went</th><th class="num">Hours</th></tr>${ev}</table></div>` : ""}
      <details><summary>Contract terms</summary><ul class="terms">${(p.terms || []).map((t) => `<li>${esc(t)}</li>`).join("")}</ul></details>
    </section>`;
  }).join("");
  $("#coverage").innerHTML = `<tr><th>Log file</th><th>First entry (UTC)</th><th>Last entry (UTC)</th></tr>` +
    u.coverage.map((c) => `<tr><td><code>${esc(c.file)}</code></td><td>${esc(c.first)}</td><td>${esc(c.last)}</td></tr>`).join("");
}

// Export menu
$("#exportBtn").onclick = (e) => { e.stopPropagation(); const m = $("#exportMenu"); m.hidden = !m.hidden; $("#exportBtn").setAttribute("aria-expanded", !m.hidden); };
document.addEventListener("click", () => ($("#exportMenu").hidden = true));

initSide();
route();
