// The Spark OS page. Everything it shows comes from this computer, and every text is put in as text, never as HTML.
const $ = id => document.getElementById(id);
function el(tag, props = {}, ...kids) {
  const { cls, data, on, ...rest } = props, e = document.createElement(tag);
  if (cls) e.className = cls;
  for (const [k, v] of Object.entries(data || {})) e.dataset[k] = v;
  for (const [k, v] of Object.entries(on || {})) e.addEventListener(k, v);
  for (const [k, v] of Object.entries(rest)) if (v !== false && v != null) e.setAttribute(k, v === true ? "" : v);
  e.append(...kids.flat().filter(k => k != null && k !== false && k !== ""));
  return e;
}
async function call(path, body) {
  let r;
  try { r = await fetch(path, body ? { method: "POST", headers: { "X-Spark": "1", "Content-Type": "application/json" }, body: JSON.stringify(body) } : {}); }
  catch { throw Error("Spark OS isn't answering. Is it still running?"); }
  const out = await r.json();
  if (!r.ok) throw Error(out.error);
  return out;
}
let quiet;
function toast(text) { $("toast").textContent = text; $("toast").classList.add("on"); clearTimeout(quiet); quiet = setTimeout(() => $("toast").classList.remove("on"), 5000); }

let S = null, health = null, tab = "apps", step = 0, asked = false;
const busy = new Set();
const PILL = { running: ["ok", "Running"], starting: ["warn", "Starting"], installing: ["warn", "Installing"], stopped: ["plain", "Stopped"], available: ["plain", "Not installed"], files: ["", "Downloaded"],
  port: ["bad", "Port is taken"], failed: ["bad", "Keeps stopping"], upcoming: ["plain", "Coming later"] };
const SHOTS = ["spark-security-cams", "spark-printer", "spark-orders", "spark-gps", "spark-auto", "spark-home", "spark-room", "spark-voice", "spark-cortex", "spark-remote", "sparks-eye", "spark-stream", "spark-vpn", "spark-switch", "spark-gridfinity-glow", "spark-labels", "spark-orb-v1", "spark-dual-rack", "spark-ams-stacker"];

function took(state) { S = state; draw(); }
async function act(id, what) {
  busy.add(id); draw();
  try { took(await call("api/app", { id, do: what })); } catch (e) { toast(e.message); }
  busy.delete(id); refresh();
}
async function refresh() { try { took(await call("api/state")); lost(false); } catch { lost(true); } }
function lost(yes) {
  if (yes && S) for (const a of S.apps) if (a.state === "running") a.state = "stopped";
  document.body.dataset.lost = yes ? "1" : "";
  if (yes) { banner("Spark OS isn't answering. If you stopped it, start it again and this page comes back by itself."); if (S) draw(); }
}
function banner(text) { $("banner").hidden = !text; if ($("banner").textContent !== text) $("banner").textContent = text; }

function appCard(a) {
  const [kind, word] = PILL[a.state], off = busy.has(a.id), b = (text, what, cls) => el("button", { cls, disabled: off, data: { do: what }, on: { click: () => act(a.id, what) } }, text), acts = [];
  if (a.state === "running") acts.push(el("a", { cls: "btn primary", href: a.url, target: "_blank", rel: "noopener" }, "Open"), b("Stop", "stop"));
  if (a.state === "starting") acts.push(b("Stop", "stop"));
  if (["stopped", "port", "failed"].includes(a.state)) acts.push(b("Start", "start", "primary"));
  if (a.state === "available") acts.push(b(`Install (${a.size_mb} MB)`, "install", "primary"));
  if (a.page && a.kind === "build") acts.push(el("a", { cls: "btn", href: a.page, target: "_blank", rel: "noopener" }, "Build guide"));
  const card = a.setup && S.cards.find(c => c.id === a.setup);
  if (card && !card.done && ["running", "stopped"].includes(a.state)) acts.push(el("button", { on: { click: () => { go("setup"); $("setup").querySelector(`[data-card="${card.id}"]`).scrollIntoView({ block: "center" }); } } }, "Connect yours"));
  return el("article", { cls: "glass card" + (a.state === "upcoming" ? " soon" : ""), data: { app: a.id, state: a.state } },
    SHOTS.includes(a.id) && el("div", { cls: "pic" }, el("img", { src: `shots/${a.id}.jpg`, alt: "", loading: "lazy" })),
    el("div", { cls: "in" },
      el("div", { cls: "row" }, el("h2", { cls: "grow" }, a.name), a.data === "demo" && !S.sandbox && el("span", { cls: "pill plain" }, "Made-up data"), el("span", { cls: "pill health " + kind }, word)),
      el("p", {}, a.about),
      a.say && el("p", { cls: "say" }, a.say),
      a.note && el("p", { cls: "small" }, a.note),
      a.talks_to && el("p", { cls: "small" }, "Talks to: " + a.talks_to + "."),
      acts.length ? el("div", { cls: "acts" }, acts) : ""));
}
function drawApps(into) {
  const part = (title, list) => list.length ? [el("h2", { cls: "h" }, title), el("div", { cls: "grid" }, list.map(appCard))] : [];
  into.replaceChildren(...part("Apps", S.apps.filter(a => a.kind === "app" && a.state !== "upcoming")), ...part("Things you build", S.apps.filter(a => a.kind === "build")), ...part("Coming later", S.apps.filter(a => a.state === "upcoming")));
}

function setupCard(c) {
  const app = S.apps.find(a => a.id === c.for), inputs = {};
  const result = el("p", { cls: "result", role: "status", hidden: true });
  const tell = (ok, text) => { result.hidden = false; result.className = "result " + (ok ? "good" : "bad"); result.textContent = text; };
  const send = async values => {
    form.querySelectorAll("button").forEach(b => b.disabled = true);
    try {
      const out = await call("api/setup", { card: c.id, values });
      S = out; tell(out.worked, (values && !out.worked ? "Saved, but not working yet. " : "") + out.text);
      const now = out.cards.find(x => x.id === c.id); pill.className = "pill " + (now.done ? "ok" : "plain");  pill.textContent = now.done ? (out.worked ? "Set up" : "Saved") : "Not set up"; gone.hidden = !now.done;
      for (const f of now.fields) { inputs[f.key].value = f.value; inputs[f.key].placeholder = f.secret && f.saved ? "Saved. Type to change it" : f.hint; }
    } catch (e) { tell(false, e.message); }
    form.querySelectorAll("button").forEach(b => b.disabled = false);
  };
  const pill = el("span", { cls: "pill " + (c.done ? "ok" : "plain") }, c.fields.length ? (c.done ? "Set up" : "Not set up") : app.state === "upcoming" ? "Coming later" : "In the app");
  const gone = el("button", { type: "button", hidden: !c.done, on: { click: () => send(null) } }, "Disconnect");
  const found = ((health && health.suggest) || {})[c.id] || [];
  const form = el("form", { cls: "glass", autocomplete: "off", data: { card: c.id }, on: { submit: e => { e.preventDefault(); send(Object.fromEntries(Object.entries(inputs).map(([k, i]) => [k, i.value]))); } } },
    el("div", { cls: "row" }, el("h2", { cls: "grow" }, c.name), pill),
    el("p", { cls: "dim" }, c.about),
    !c.fields.length && app.state === "upcoming" && el("p", { cls: "dim" }, `${app.name} isn't out yet, so there is nothing to connect here for now.`),
    !c.fields.length && app.state !== "upcoming" && el("p", { cls: "dim" }, `${app.name} finds your devices itself: open it and press Setup.`),
    !c.fields.length && app.state === "running" && el("a", { cls: "btn", href: app.url, target: "_blank", rel: "noopener" }, "Open " + app.name),
    found.length ? el("div", { cls: "row" }, found.map(s => el("button", { type: "button", on: { click: () => { for (const [k, v] of Object.entries(s.values)) inputs[k].value = v; } } }, "Use " + s.label))) : "",
    c.fields.map(f => el("label", {}, f.label, inputs[f.key] = el("input", { name: f.key, type: f.secret ? "password" : "text", autocomplete: f.secret ? "new-password" : "off", spellcheck: "false", autocapitalize: "off", value: f.value, placeholder: f.secret && f.saved ? "Saved. Type to change it" : f.hint }))),
    result,
    c.fields.length ? el("div", { cls: "row" }, el("button", { cls: "primary" }, "Save and test"), gone) : "");
  return form;
}
function drawSetup(into) {
  into.replaceChildren(el("div", { cls: "top" }, el("div", { cls: "grow" }, el("h2", {}, "Connect your things"), el("p", { cls: "dim" }, "All optional. " + (S.sandbox ? "This is the demo: what you type is gone when you stop it." : `Answers are kept in ${S.file} on this computer.`))), el("button", { on: { click: () => guide(0) } }, "Open the guide")),
    el("div", { cls: "setup" }, S.cards.map(setupCard)));
}

const MARK = { ok: ["ok", "OK"], note: ["warn", "Note"], need: ["bad", "Fix"] };
const checks = () => health ? el("div", { cls: "glass list" }, health.items.map(i => el("div", { data: { check: i.id } }, el("span", { cls: "pill plain " + MARK[i.state][0] }, MARK[i.state][1]), el("b", {}, i.label), el("span", {}, i.text)))) : el("p", { cls: "dim" }, "Looking at this computer…");
function drawComputer(into) {
  into.replaceChildren(el("div", { cls: "top" }, el("div", { cls: "grow" }, el("h2", {}, health ? health.summary : "This computer"), S.sandbox && el("p", { cls: "dim" }, "This part is real, even in the demo: it is the computer Spark OS runs on.")), el("button", { on: { click: () => examine() } }, "Check again")), checks());
}
async function examine() {
  health = null; if (tab === "computer") drawComputer($("computer"));
  try { health = await call("api/doctor"); } catch (e) { toast(e.message); return; }
  if (tab === "computer") drawComputer($("computer"));
  if ($("guide").open && step === 0) guide(0);
}

// the first-run guide
const picks = new Set();
function guide(to) {
  step = to;
  const g = $("guide"), end = async () => { try { S = await call("api/finish", {}); } catch (e) { toast(e.message); } g.close(); go("apps"); refresh(); };
  const pages = [
    () => ["Welcome. Here is your computer", health ? health.summary : "", checks()],
    () => ["Connect your things", "Skip whatever you don't have. Every app also works with made-up data.", el("div", { cls: "setup" }, S.cards.filter(c => c.fields.length).map(setupCard))],
    () => {
      const list = S.apps.filter(a => a.state === "available");
      return ["Pick your apps", list.length ? "They come from GitHub, once. After that they run without it." : "Every app that is out is already installed.",
        el("div", {}, list.map(a => { const t = el("button", { cls: "toggle", type: "button", role: "switch", "aria-checked": picks.has(a.id), "aria-label": a.name, data: { pick: a.id }, on: { click: () => { picks.has(a.id) ? picks.delete(a.id) : picks.add(a.id); t.setAttribute("aria-checked", picks.has(a.id)); } } });
          return el("div", { cls: "pick" }, t, el("div", { cls: "grow" }, el("b", {}, a.name), el("p", { cls: "dim" }, a.about)), el("span", { cls: "dim num" }, a.size_mb + " MB")); }))];
    }];
  const [title, text, body] = pages[to](), last = to === pages.length - 1;
  g.replaceChildren(el("div", { cls: "steps", "aria-hidden": "true" }, pages.map((_, i) => el("i", { cls: i <= to ? "on" : "" }))), el("h2", { id: "gtitle" }, title), el("p", { cls: "dim" }, text), el("div", { cls: "body" }, body),
    el("div", { cls: "foot" }, el("button", { on: { click: end } }, "Skip"), to > 0 && el("button", { on: { click: () => guide(to - 1) } }, "Back"),
      el("button", { cls: "primary", data: { next: "1" }, on: { click: async () => { if (!last) return guide(to + 1); const chosen = [...picks]; picks.clear(); await end(); for (const id of chosen) await act(id, "install"); } } }, last ? "Finish" : "Next")));
  if (!g.open) g.showModal();
  g.scrollTop = 0;
}

let drawn = "";
function draw() {
  const n = S.net;
  $("cloudbox").replaceChildren(el("p", {}, el("b", {}, "Spark OS has called no cloud service since it started."), " It can't: it only connects to private addresses, and your browser only lets this page talk to this computer."),
    el("p", {}, `Connections at home: ${n.home}. Internet addresses refused: ${n.refused}. App downloads from GitHub, only when you ask: ${n.downloads}.`),
    el("p", {}, "This counts Spark OS itself. Each app's card says who that app talks to."));
  banner(document.body.dataset.lost ? $("banner").textContent : S.sandbox ? "This is a demo. The apps are stand-ins, nothing is downloaded, and nothing is kept when you stop it." : S.demo ? "Demo data is on. Your own printer, cameras and mailbox are used when you start without --demo." : "");
  const key = JSON.stringify([S.apps, S.cards.map(c => c.done), [...busy]]);
  if (key !== drawn) { drawn = key; drawApps($("apps")); }              // redraw only on a change, so a click never lands on a card that is being replaced
}
function show(name) {
  tab = name;
  for (const b of $("tabs").children) b.setAttribute("aria-selected", b.dataset.tab === name);
  for (const id of ["apps", "setup", "computer"]) $(id).hidden = id !== name;
  if (name === "setup") drawSetup($("setup"));
  if (name === "computer") drawComputer($("computer"));
}
const here = () => ["setup", "computer"].find(t => "#" + t === location.hash) || "apps";      // each tab has its own address, so Back and a refresh work
function go(name) { if (name !== here()) history.pushState(null, "", "#" + name); show(name); }
$("tabs").addEventListener("click", e => { const t = e.target.closest("button"); if (t) go(t.dataset.tab); });
addEventListener("popstate", () => { if (S) show(here()); });
$("cloud").addEventListener("click", () => { const box = $("cloudbox"); box.hidden = !box.hidden; $("cloud").setAttribute("aria-expanded", !box.hidden); });
$("guide").addEventListener("cancel", e => { e.preventDefault(); $("guide").querySelector(".foot button").click(); });

await refresh();
if (S) { show(here()); if (S.first_run && !asked) { asked = true; guide(0); } }
examine();
setInterval(() => { if (!document.hidden) refresh(); }, 2500);
