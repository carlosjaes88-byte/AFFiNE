"use strict";

const $ = (s, el = document) => el.querySelector(s);
const form = $("#form");
const out = $("#out");
const errBox = $("#error");
let meta = { sources: [], purposes: {} };
let report = null;
const marks = {}; // índice de hallazgo -> {ok, drop}

const SECTIONS = [
  { title: "Identidad y registros", types: ["entidad", "registro", "enciclopedia", "homonimo"] },
  { title: "Identificación del vehículo", types: ["vehiculo"] },
  { title: "Llamadas a revisión, quejas y seguridad del modelo", types: ["recall"] },
  { title: "Producción académica", types: ["academico"] },
  { title: "Presencia digital", types: ["perfil"] },
  { title: "Infraestructura del dominio", types: ["tecnico"] },
  { title: "Menciones en comunidades", types: ["mencion"] },
];
const KIND = { person: "Persona", company: "Empresa", institution: "Institución", vehicle: "Vehículo" };
const VEHICLE_PURPOSES = ["compra_vehiculo", "flota", "siniestro", "due_diligence", "kyc", "periodismo", "contraparte"];

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const safeUrl = (u) => (/^https?:\/\//i.test(u || "") ? u : "#");
const srcLabel = (id) => meta.sources.find((s) => s.id === id)?.label || id;

async function loadMeta() {
  try {
    meta = await (await fetch("/api/meta")).json();
    fillPurposes();
  } catch { showError("No se pudo conectar con el servidor local. ¿Está ejecutándose server.py?"); }
  loadHistory();
}

async function loadHistory() {
  try {
    const rows = await (await fetch("/api/audit")).json();
    const ol = $("#history");
    if (!rows.length) return;
    ol.innerHTML = rows.slice(0, 12).map((r) => `<li class="${r.result === "ok" ? "" : "rej"}"><span>${esc(r.name)}</span><span>${r.result === "ok" ? (r.findings ?? 0) + " hall." : "rechazada"}</span></li>`).join("");
  } catch { /* el historial es opcional */ }
}

function showError(msg) { errBox.textContent = msg; errBox.hidden = !msg; }

function fillPurposes() {
  const sel = $("#purpose"), prev = sel.value, veh = form.kind.value === "vehicle";
  sel.length = 1;
  for (const [k, v] of Object.entries(meta.purposes))
    if (veh ? VEHICLE_PURPOSES.includes(k) : !["compra_vehiculo", "flota", "siniestro"].includes(k)) sel.add(new Option(v, k));
  sel.value = [...sel.options].some((o) => o.value === prev) ? prev : "";
}

function syncKind() {
  const k = form.kind.value;
  document.body.classList.toggle("is-person", k === "person");
  document.body.classList.toggle("is-vehicle", k === "vehicle");
  fillPurposes();
  if (k === "vehicle") return;
  $("#name").placeholder = { person: "Ej.: nombre y apellidos de un perfil público", company: "Ej.: Telefónica S.A.", institution: "Ej.: Universidad de los Andes" }[k];
}
form.addEventListener("change", (e) => { if (e.target.name === "kind") syncKind(); });

document.querySelectorAll("[data-ex]").forEach((b) => b.addEventListener("click", () => {
  const ex = JSON.parse(b.dataset.ex);
  form.kind.value = ex.kind; syncKind();
  for (const k of ["name", "domain", "country", "purpose", "vin", "plate"]) form[k].value = ex[k] || "";
  form.notes.value = "Ejemplo de demostración";
  $("#ack").focus();
  showError("Marca la casilla de uso lícito y pulsa «Abrir expediente».");
}));

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  showError("");
  const body = {
    kind: form.kind.value, name: form.name.value.trim(), domain: form.domain.value.trim(),
    username: form.username.value.trim(), country: form.country.value.trim(),
    vin: form.vin.value.trim(), plate: form.plate.value.trim(),
    purpose: form.purpose.value, notes: form.notes.value.trim(), ack: $("#ack").checked,
  };
  if (!body.purpose) return showError("Declara una finalidad.");
  if (!body.ack) return showError("Acepta las condiciones de uso lícito.");
  if (body.kind === "vehicle" ? !(body.vin || body.plate) : !body.name)
    return showError(body.kind === "vehicle" ? "Indica el VIN o la placa." : "Escribe un nombre.");
  const btn = $("#go");
  btn.disabled = true; btn.textContent = "Consultando fuentes…";
  out.innerHTML = `<div class="loading" aria-label="Cargando">${'<div class="bar"></div>'.repeat(6)}</div>`;
  try {
    const res = await fetch("/api/investigate", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    const data = await res.json();
    if (!res.ok) { out.innerHTML = ""; showError(data.error || "Error"); return; }
    report = data;
    Object.keys(marks).forEach((k) => delete marks[k]);
    render();
  } catch {
    out.innerHTML = ""; showError("Fallo de red con el servidor local.");
  } finally {
    btn.disabled = false; btn.textContent = "Abrir expediente";
    loadHistory();
  }
});

function findingEl(f, i) {
  const node = $("#tpl-finding").content.firstElementChild.cloneNode(true);
  node.classList.add(f.type);
  const a = $(".f-title", node); a.textContent = f.title || "(sin título)"; a.href = safeUrl(f.url);
  $(".f-src", node).textContent = srcLabel(f.source);
  $(".f-sum", node).textContent = f.summary || "";
  $(".f-facts", node).innerHTML = Object.entries(f.facts || {}).map(([k, v]) => {
    const val = /^https?:\/\//.test(String(v)) ? `<a href="${esc(v)}" target="_blank" rel="noopener noreferrer">${esc(v)}</a>` : esc(v);
    return `<dt>${esc(k)}</dt><dd>${val}</dd>`;
  }).join("");
  const t = $(".f-time", node); t.textContent = "consultado " + f.retrieved_at.slice(0, 16).replace("T", " ") + " UTC"; t.dateTime = f.retrieved_at;
  const ok = $(".f-ok", node), drop = $(".f-drop", node);
  ok.id = `ok-${i}`; drop.id = `drop-${i}`;
  const upd = () => { marks[i] = { ok: ok.checked, drop: drop.checked }; node.classList.toggle("is-ok", ok.checked); node.classList.toggle("is-drop", drop.checked); };
  ok.addEventListener("change", upd); drop.addEventListener("change", upd);
  return node;
}

function render() {
  const r = report;
  const indexed = r.findings.map((f, i) => ({ ...f, i }));
  const okCount = r.sources.filter((s) => s.status === "ok").length;
  out.innerHTML = `
    <section class="dossier">
      <div class="ref"><span>EXP-${esc(r.id.toUpperCase())}</span><span>${esc(r.generated_at.replace("T", " ").replace("Z", " UTC"))}</span><span>Finalidad: ${esc(r.purpose.label)}</span></div>
      <h2>${esc(r.subject.name)}<span class="kind">${KIND[r.subject.kind]}</span></h2>
      <div class="kpis">
        <div><b>${r.findings.length}</b>hallazgos</div>
        <div><b>${okCount}/${r.sources.length}</b>fuentes con datos</div>
        <div><b>${r.elapsed_s}s</b>consulta</div>
        ${r.subject.domain ? `<div><b>${esc(r.subject.domain)}</b>dominio</div>` : ""}
        ${r.subject.plate ? `<div><b>${esc(r.subject.plate)}</b>placa</div>` : ""}
      </div>
      ${r.notice ? `<div class="notice">${esc(r.notice)}</div>` : ""}
      <p class="disclaimer">${esc(r.disclaimer)}</p>
      <div class="tools">
        <button type="button" id="exp-md">Exportar Markdown</button>
        <button type="button" id="exp-json">Exportar JSON</button>
        <button type="button" id="exp-print">Imprimir / PDF</button>
      </div>
    </section>
    <div class="sources">${r.sources.map((s) => `<span class="chip ${s.status === "ok" ? "ok" : s.status}" title="${esc(s.detail || s.status)}"><i></i>${esc(s.label)}${s.count ? " · " + s.count : ""}</span>`).join("")}</div>`;

  for (const sec of SECTIONS) {
    const items = indexed.filter((f) => sec.types.includes(f.type));
    if (!items.length) continue;
    const wrap = document.createElement("section");
    wrap.className = "section";
    wrap.innerHTML = `<h3>${sec.title} <small>${items.length}</small></h3><div class="grid"></div>`;
    items.forEach((f) => $(".grid", wrap).appendChild(findingEl(f, f.i)));
    out.appendChild(wrap);
  }

  const news = indexed.filter((f) => f.type === "noticia").sort((a, b) => (b.date || "").localeCompare(a.date || ""));
  if (news.length) {
    const s = document.createElement("section");
    s.className = "section";
    s.innerHTML = `<h3>Prensa (últimos 12 meses) <small>${news.length}</small></h3><ol class="timeline">${news.map((n) => `<li><time>${esc(n.date || "s/f")}</time><div><a href="${esc(safeUrl(n.url))}" target="_blank" rel="noopener noreferrer">${esc(n.title)}</a><small>${esc(n.summary)}${n.facts["Idioma"] ? " · " + esc(n.facts["Idioma"]) : ""}</small></div></li>`).join("")}</ol>`;
    out.appendChild(s);
  }

  if (!r.findings.length) {
    const p = document.createElement("p");
    p.className = "muted";
    p.textContent = "Ninguna fuente automática devolvió coincidencias. Revisa los enlaces manuales y prueba con la denominación legal completa.";
    out.appendChild(p);
  }

  const l = document.createElement("section");
  l.className = "section";
  l.innerHTML = `<h3>Revisión manual <small>se abren en tu navegador, bajo las condiciones de cada sitio</small></h3><div class="links">${r.manual_links.map((g) => `<div><h4>${esc(g.group)}</h4><ul>${g.links.map((x) => `<li><a href="${esc(safeUrl(x.url))}" target="_blank" rel="noopener noreferrer">${esc(x.label)}</a></li>`).join("")}</ul></div>`).join("")}</div>`;
  out.appendChild(l);

  $("#exp-md").onclick = () => download(`expediente-${r.id}.md`, toMarkdown(), "text/markdown");
  $("#exp-json").onclick = () => download(`expediente-${r.id}.json`, JSON.stringify(withMarks(), null, 2), "application/json");
  $("#exp-print").onclick = () => window.print();
}

function withMarks() {
  return { ...report, findings: report.findings.map((f, i) => ({ ...f, verified: !!marks[i]?.ok, discarded: !!marks[i]?.drop })) };
}

function toMarkdown() {
  const r = withMarks();
  const L = [`# Expediente ${r.id.toUpperCase()}: ${r.subject.name}`, "",
    `- Tipo: ${KIND[r.subject.kind]}`, `- Finalidad: ${r.purpose.label}${r.purpose.notes ? ` (${r.purpose.notes})` : ""}`,
    `- Generado: ${r.generated_at}`, r.subject.domain ? `- Dominio: ${r.subject.domain}` : "",
    r.subject.vin ? `- VIN: ${r.subject.vin}` : "", r.subject.plate ? `- Placa: ${r.subject.plate}` : "", "",
    `> ${r.disclaimer}`, r.notice ? `>\n> ${r.notice}` : "", "", "## Fuentes consultadas", "",
    "| Fuente | Estado | Resultados | Detalle |", "|---|---|---|---|",
    ...r.sources.map((s) => `| ${s.label} | ${s.status} | ${s.count} | ${s.detail || ""} |`), "", "## Hallazgos", ""];
  r.findings.filter((f) => !f.discarded).forEach((f) => {
    L.push(`### ${f.verified ? "[verificado] " : ""}${f.title}`, `Fuente: ${srcLabel(f.source)} · ${f.url} · consultado ${f.retrieved_at}${f.date ? ` · fecha ${f.date}` : ""}`, "");
    if (f.summary) L.push(f.summary, "");
    for (const [k, v] of Object.entries(f.facts || {})) L.push(`- **${k}:** ${v}`);
    L.push("");
  });
  const dropped = r.findings.filter((f) => f.discarded).length;
  if (dropped) L.push(`_${dropped} hallazgo(s) descartados por el analista como homónimos o irrelevantes._`, "");
  L.push("## Enlaces de revisión manual", "");
  r.manual_links.forEach((g) => { L.push(`**${g.group}**`); g.links.forEach((x) => L.push(`- [${x.label}](${x.url})`)); L.push(""); });
  return L.filter((x, i, a) => !(x === "" && a[i - 1] === "")).join("\n");
}

function download(name, text, type) {
  const url = URL.createObjectURL(new Blob([text], { type: type + ";charset=utf-8" }));
  const a = Object.assign(document.createElement("a"), { href: url, download: name });
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

syncKind();
loadMeta();
