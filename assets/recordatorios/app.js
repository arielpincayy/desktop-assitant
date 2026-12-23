const $ = (id) => document.getElementById(id);
const q = new URLSearchParams(location.search);
const API = q.get("api"), USER = q.get("user");
const now = new Date();
const at = (dayOff, h, m) => { const d = new Date(now); d.setDate(d.getDate() + dayOff); d.setHours(h, m, 0, 0); return d; };
const iso = (d) => new Date(d - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 16);

let items = [], editing = null, trashed = null, toastTimer, showDone = false, showAnn = false;

async function api(method, path, body) {
  try {
    const res = await fetch(API + path, {
      method, headers: { "Content-Type": "application/json" },
      body: body && JSON.stringify(body),
    });
    if (!res.ok) throw new Error(res.status);
    return res.status === 204 ? null : res.json();
  } catch {
    toast("No se pudo conectar con la API", false);
    throw 0;
  }
}
async function load() {
  const rows = await api("GET", "/reminders?user_id=" + encodeURIComponent(USER) + "&limit=500");
  items = rows.map((r) => ({ id: r.id, title: r.title, desc: r.description || "", schedule: r.schedule, when: new Date(r.status === "announced" ? r.notified_at : r.next_run), done: r.status === "done", ann: r.status === "announced", notified: r.notified_at, tz: r.timezone, action: r.action || "", command: r.command || "", instruction: r.instruction || "" }));
  render();
}
const save = (method, path, body) => api(method, path, body).then(load).catch(() => {});

$("today").textContent = now.toLocaleDateString("es", { weekday: "long", day: "numeric", month: "long" })
  .replace(/^./, (c) => c.toUpperCase());

const fmtTime = (d) => d.toLocaleTimeString("es", { hour: "2-digit", minute: "2-digit", hour12: false });
const dayLabel = (d) => {
  const diff = Math.round((new Date(d).setHours(0, 0, 0, 0) - new Date(now).setHours(0, 0, 0, 0)) / 864e5);
  if (diff === 0) return "Hoy";
  if (diff === 1) return "Mañana";
  return d.toLocaleDateString("es", { weekday: "long", day: "numeric", month: "short" });
};
const esc = (s) => s.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

function row(r) {
  return `<div class="row${r.done ? " done" : ""}" data-id="${r.id}">
    <input type="checkbox" ${r.done ? "checked" : ""}${r.ann ? " disabled" : ""} aria-label="Marcar como hecho: ${esc(r.title)}">
    <div class="time">${fmtTime(r.when)}</div>
    <div class="body"><b>${esc(r.title)}</b><span class="rec">${esc(Cron.describe(r.schedule))}</span>${r.desc ? `<span>${esc(r.desc)}</span>` : ""}</div>
    <div class="tools">
      ${r.ann ? "" : `<button class="edit" aria-label="Editar ${esc(r.title)}">✎</button>`}
      <button class="del" aria-label="Eliminar ${esc(r.title)}">🗑</button>
    </div></div>`;
}

function render() {
  const sorted = [...items].sort((a, b) => a.when - b.when);
  const open = sorted.filter((r) => !r.done && !r.ann), done = sorted.filter((r) => r.done), ann = sorted.filter((r) => r.ann && !r.done);
  let html = "", last = "";
  for (const r of open) {
    const l = dayLabel(r.when);
    if (l !== last) { html += `<div class="day">${l}</div>`; last = l; }
    html += row(r);
  }
  if (!open.length && !done.length && !ann.length) html = `<div class="empty"><img src="../fantasmita.svg" alt=""><p>No tienes recordatorios.<br>Crea el primero arriba.</p></div>`;
  if (done.length) html += `<button class="fold" id="fold">${showDone ? "▾" : "▸"} Hechos (${done.length})</button>` + (showDone ? done.map(row).join("") : "");
  if (ann.length) html += `<button class="fold" id="fold-ann">${showAnn ? "▾" : "▸"} Anunciados (${ann.length})</button>` + (showAnn ? ann.map(row).join("") : "");
  $("list").innerHTML = html;
}

$("new").onclick = () => openForm(null);

function openForm(r) {
  editing = r;
  $("dlg-title").textContent = r ? "Editar recordatorio" : "Nuevo recordatorio";
  $("save").textContent = r ? "Guardar cambios" : "Guardar recordatorio";
  $("f-title").value = r ? r.title : "";
  $("f-desc").value = r ? r.desc : "";
  $("f-action").value = r ? r.action : "";
  $("f-command").value = r ? r.command : "";
  $("f-instruction").value = r ? r.instruction || (r.action === "agent" ? r.desc : "") : "";
  showAction();
  setWhen(r ? Cron.fromCron(r.schedule, r.when) : { kind: "once", ...dt(new Date(now.getTime() + 36e5)) });
  $("dlg").show(); // no modal: así queda dentro de .win y no de la pantalla
  $("f-title").focus();
}
const dt = (d) => ({ date: iso(d).slice(0, 10), time: iso(d).slice(11, 16) });
function showAction() {
  const action = $("f-action").value;
  $("f-command-label").hidden = action !== "command";
  $("f-command").disabled = action !== "command";
  const agent = action === "agent";
  $("f-instr-label").hidden = !agent;
  $("f-instruction").disabled = !agent;
  $("f-desc-label").hidden = agent; $("f-desc").disabled = agent;
}
$("f-action").onchange = showAction;
const KINDS = () => $("dlg").querySelectorAll("[data-k]");
function showKind() {
  const k = $("f-kind").value;
  for (const el of KINDS()) {
    const on = el.dataset.k.split(" ").includes(k);
    el.hidden = !on;
    el.querySelectorAll("input").forEach((i) => { if (i.type !== "checkbox") i.disabled = !on; });
  }
}
$("f-kind").onchange = showKind;
function setWhen(f) {
  $("f-kind").value = f.kind;
  $("f-date").value = f.date || dt(now).date;
  $("f-time").value = f.time || "09:00";
  $("f-n").value = f.n || 1;
  $("f-cron").value = f.cron || "";
  $("dlg").querySelectorAll(".wd input").forEach((c) => (c.checked = (f.days || []).includes(+c.value)));
  showKind();
}
const getSchedule = () => Cron.toCron({
  kind: $("f-kind").value, date: $("f-date").value, time: $("f-time").value, n: +$("f-n").value,
  cron: $("f-cron").value, days: [...document.querySelectorAll(".wd input:checked")].map((c) => +c.value),
});

$("dlg").onkeydown = (e) => { if (e.key === "Escape") $("dlg").close(); };
$("cancel").onclick = () => $("dlg").close();
document.querySelector(".chips").onclick = (e) => {
  const k = e.target.dataset.in; if (!k) return;
  setWhen({ kind: "once", ...dt(k === "tomorrow" ? at(1, 9, 0) : new Date(Date.now() + k * 6e4)) });
};
$("form").onsubmit = (e) => {
  const schedule = getSchedule();
  if (!schedule) { e.preventDefault(); return toast("Completa la repetición (p. ej. elige algún día)", false); }
  const action = $("f-action").value || null;
  const command = action === "command" ? $("f-command").value.trim() : null;
  if (action === "command" && !command) { e.preventDefault(); return toast("Escribe el comando a ejecutar", false); }
  const instruction = action === "agent" ? $("f-instruction").value.trim() : null;
  const data = action === "agent"
    ? { title: $("f-title").value.trim(), description: null, instruction, schedule, action, command }
    : { title: $("f-title").value.trim(), description: $("f-desc").value.trim() || null, instruction: null, schedule, action, command };
  if (editing) save("PATCH", "/reminders/" + editing.id, data);
  else save("POST", "/reminders", { user_id: USER, ...data });
};

$("list").onclick = (e) => {
  if (e.target.id === "fold") { showDone = !showDone; return render(); }
  if (e.target.id === "fold-ann") { showAnn = !showAnn; return render(); }
  const el = e.target.closest(".row"); if (!el) return;
  const r = items.find((x) => x.id == el.dataset.id);
  if (e.target.type === "checkbox") save("PATCH", "/reminders/" + r.id, { status: e.target.checked ? "done" : "pending" });
  else if (e.target.closest(".edit")) openForm(r);
  else if (e.target.closest(".del")) {
    el.classList.add("out");
    // Se borra en la API al instante (cerrar la ventana no lo deja pendiente); Deshacer lo vuelve a crear.
    setTimeout(() => api("DELETE", "/reminders/" + r.id).then(() => { trashed = r; return load(); }).then(() => toast("Recordatorio eliminado")).catch(() => {}), 200);
  }
};

// Clave de Telegram: se guarda hasheada con sal en la tabla `ulu` (PUT /ulu/telegram-password).
$("pw-open").onclick = () => { $("pw-input").value = ""; $("pw").show(); $("pw-input").focus(); };
$("pw-cancel").onclick = () => $("pw").close();
$("pw").onkeydown = (e) => { if (e.key === "Escape") $("pw").close(); };
$("pw-form").onsubmit = () => {
  api("PUT", "/ulu/telegram-password", { password: $("pw-input").value })
    .then(() => toast("Clave actualizada", false)).catch(() => {});
};

// Tools personalizadas: registro en la tabla `tools`; los .sh viven en ulu_tools/.
let toolItems = [], toolEditing = null;
async function loadTools() {
  toolItems = await api("GET", "/tools");
  $("tl-list").innerHTML = toolItems.length
    ? toolItems.map((t) => `<div class="row trow" data-id="${t.id}">
        <div class="body"><b>${esc(t.name)}</b><span>${esc(t.description)}</span><span class="rec">${esc(t.script)}</span>${t.exists ? "" : `<span class="miss">⚠ no encontrado o sin permiso de ejecución</span>`}</div>
        <div class="tools"><button class="edit" aria-label="Editar ${esc(t.name)}">✎</button><button class="del" aria-label="Eliminar ${esc(t.name)}">🗑</button></div></div>`).join("")
    : `<div class="empty"><p>No hay tools registradas.</p></div>`;
}
function toolForm(t) {
  toolEditing = t;
  $("tl-title").textContent = t ? "Editar tool" : "Nueva tool";
  $("tl-save").textContent = t ? "Guardar cambios" : "Registrar tool";
  $("tl-cancel").hidden = !t;
  $("tl-name").value = t ? t.name : "";
  $("tl-desc").value = t ? t.description : "";
  $("tl-script").value = t ? t.script : "";
}
$("tl-open").onclick = () => { toolForm(null); $("tl").show(); loadTools().catch(() => {}); };
$("tl-close").onclick = () => $("tl").close();
$("tl-cancel").onclick = () => toolForm(null);
$("tl").onkeydown = (e) => { if (e.key === "Escape") $("tl").close(); };
$("tl-form").onsubmit = async (e) => {
  e.preventDefault();
  const body = { name: $("tl-name").value.trim(), description: $("tl-desc").value.trim(), script: $("tl-script").value.trim() };
  try {
    const res = await fetch(API + "/tools" + (toolEditing ? "/" + toolEditing.id : ""), {
      method: toolEditing ? "PATCH" : "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    if (res.status === 409) return toast("Ya existe una tool con ese nombre", false);
    if (!res.ok) return toast("Revisa los datos: el script debe ser un .sh sin carpetas", false);
    toolForm(null);
    await loadTools();
    toast("Tool guardada", false);
  } catch { toast("No se pudo conectar con la API", false); }
};
$("tl-list").onclick = (e) => {
  const el = e.target.closest(".row"); if (!el) return;
  const t = toolItems.find((x) => x.id == el.dataset.id);
  if (e.target.closest(".edit")) toolForm(t);
  else if (e.target.closest(".del") && confirm(`¿Borrar la tool "${t.name}"? El script ${t.script} no se borra.`))
    api("DELETE", "/tools/" + t.id).then(loadTools).then(() => toast("Tool eliminada", false)).catch(() => {});
};

// Chat con ULU: POST /chat; después se recarga la lista por si ULU cambió algo.
let updatesTimer = null;
async function pullChatUpdates() {
  try {
    const res = await fetch(API + "/chat/updates");
    if (!res.ok) return;
    const { messages } = await res.json();
    if (!messages.length) return;
    for (const text of messages) bubble("msg", "").innerHTML = Md.render(text);
    load().catch(() => {});
  } catch {}
}
$("chat").addEventListener("close", () => {
  clearInterval(updatesTimer);
  updatesTimer = null;
});
$("ulu-open").onclick = () => {
  $("chat").show();
  $("chat-input").focus();
  if (!updatesTimer) updatesTimer = setInterval(pullChatUpdates, 4000);
};
$("chat-close").onclick = () => $("chat").close();
$("chat").onkeydown = (e) => { if (e.key === "Escape") $("chat").close(); };
// Cerrar la conversación es explícito: la × solo oculta el diálogo.
$("chat-new").onclick = async () => {
  if (!confirm("¿Cerrar esta conversación e iniciar una nueva?")) return;
  $("chat-new").disabled = true;
  $("chat-input").disabled = true;
  try {
    const res = await fetch(API + "/chat/new", { method: "POST" });
    if (!res.ok) throw new Error(res.status);
    $("chat-log").innerHTML = "";
    attach(null);
    toast("Nueva sesión iniciada");
  } catch {
    toast("No se pudo iniciar una sesión nueva", false);
  } finally {
    $("chat-new").disabled = false;
    $("chat-input").disabled = false;
    $("chat-input").focus();
  }
};
function bubble(cls, text) {
  const b = document.createElement("div");
  b.className = "msg " + cls;
  b.textContent = text;
  $("chat-log").append(b); b.scrollIntoView({ block: "end" });
  return b;
}
// Imagen pendiente de enviar, como data URL. Los límites son los de CONFIG.py.
let pendingImage = null;
function attach(dataUrl) {
  pendingImage = dataUrl;
  $("chat-preview").hidden = !dataUrl;
  if (dataUrl) $("chat-thumb").src = dataUrl;
  else $("chat-thumb").removeAttribute("src");
}
function pickImage(file) {
  if (!file) return;
  if (!/^image\/(jpeg|png|webp|gif)$/.test(file.type)) return toast("Solo imágenes JPEG, PNG, WebP o GIF", false);
  if (file.size > 5 * 1024 * 1024) return toast("La imagen supera los 5 MB", false);
  const reader = new FileReader();
  reader.onload = () => attach(reader.result);
  reader.readAsDataURL(file);
}
$("chat-attach").onclick = () => $("chat-file").click();
$("chat-file").onchange = (e) => { pickImage(e.target.files[0]); e.target.value = ""; };
$("chat-unattach").onclick = () => { attach(null); $("chat-input").focus(); };
$("chat-input").onpaste = (e) => {
  const item = [...e.clipboardData.items].find((i) => i.type.startsWith("image/"));
  if (!item) return;
  e.preventDefault();
  pickImage(item.getAsFile());
};
$("chat-form").onsubmit = async (e) => {
  e.preventDefault();
  const input = $("chat-input"), message = input.value.trim();
  const image = pendingImage;
  if (!message && !image) return;
  input.value = ""; input.disabled = true;
  $("chat-new").disabled = true;
  const mine = bubble("me", message);
  if (image) {
    const img = document.createElement("img");
    img.src = image; img.alt = "Imagen enviada";
    img.onload = () => mine.scrollIntoView({ block: "end" });
    mine.prepend(img);
    attach(null);
  }
  const wait = bubble("wait", "ULU está pensando…");
  try {
    const res = await fetch(API + "/chat", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ message, image }),
    });
    if (!res.ok) throw new Error(res.status);
    wait.className = "msg"; wait.innerHTML = Md.render((await res.json()).reply);
    load().catch(() => {});
  } catch {
    wait.className = "msg err"; wait.textContent = "No pude hablar con ULU. ¿Está corriendo main.py?";
    if (image && !pendingImage) { attach(image); input.value = message; } // para reintentar
  }
  input.disabled = false; $("chat-new").disabled = false; input.focus();
};

function toast(msg, undo = true) {
  $("toast-msg").textContent = msg; $("toast").hidden = false; $("undo").hidden = !undo;
  clearTimeout(toastTimer); toastTimer = setTimeout(() => ($("toast").hidden = true), 5000);
}
$("close-toast").onclick = () => ($("toast").hidden = true);
$("undo").onclick = () => {
  $("toast").hidden = true;
  const r = trashed; trashed = null;
  if (r) save("POST", "/reminders", { user_id: USER, title: r.title, description: r.desc || null, schedule: r.schedule, timezone: r.tz, status: r.ann ? "announced" : r.done ? "done" : "pending", notified_at: r.notified, action: r.action || null, command: r.command || null, instruction: r.instruction || null });
};

load().catch(() => {});
