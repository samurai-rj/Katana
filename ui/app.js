"use strict";
// Interface do Katana. Conversa com o Python por window.pywebview.api.* (ver katana/app.py → Api).

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const api = () => window.pywebview.api;

const ICONS = {
  grid: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><rect x="3.5" y="3.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="3.5" width="7" height="7" rx="1.5"/><rect x="3.5" y="13.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="13.5" width="7" height="7" rx="1.5"/></svg>',
  gear: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="12" cy="12" r="3.2"/><path d="M12 2.8v2.4M12 18.8v2.4M2.8 12h2.4M18.8 12h2.4M5.5 5.5l1.7 1.7M16.8 16.8l1.7 1.7M5.5 18.5l1.7-1.7M16.8 7.2l1.7-1.7"/></svg>',
  info: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="12" cy="12" r="8.5"/><path d="M12 11v5.5M12 7.6v.4"/></svg>',
  mic: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21"/></svg>',
  replay: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M4 12a8 8 0 1 0 2.4-5.7"/><path d="M4 4.5v4h4"/><path d="M10.5 9.2v5.6l4.5-2.8z" fill="currentColor" stroke="none"/></svg>',
  flask: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M9.5 3.5h5M10.5 3.5v5.2L5.2 18a1.8 1.8 0 0 0 1.6 2.5h10.4a1.8 1.8 0 0 0 1.6-2.5l-5.3-9.3V3.5"/><path d="M7.5 14.5h9"/></svg>',
};

// rótulos das configurações de cada módulo (os módulos novos adicionam aqui)
const SETTING_LABELS = {
  demo: { fail: "Simular falha ao ligar" },
};

$$("[data-icon]").forEach((el) => (el.innerHTML = ICONS[el.dataset.icon] || ""));

// ------------------------------------------------------------ navegação
$$("#nav button").forEach((b) =>
  b.addEventListener("click", () => {
    $$("#nav button").forEach((x) => x.classList.toggle("on", x === b));
    $$(".page").forEach((p) => p.classList.toggle("on", p.id === "page-" + b.dataset.page));
  })
);

// ------------------------------------------------------------ aviso
let toastTimer = null;
function toast(msg) {
  const t = $("#toast");
  t.textContent = msg;
  t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (t.hidden = true), 4500);
}

// ------------------------------------------------------------ módulos
const cards = new Map();

function makeCard(m) {
  const el = document.createElement("article");
  el.className = "mod";
  el.innerHTML = `
    <div class="mod-head">
      <div class="mod-ico"><i></i></div>
      <h3></h3>
      <span class="chip" hidden>EM BREVE</span>
      <span class="switch"><input type="checkbox" aria-label="Ligar"><i></i></span>
    </div>
    <p></p>
    <div class="mod-sets" hidden></div>
    <div class="mod-foot"><span class="led"></span><span class="st"></span></div>`;
  $(".mod-ico i", el).innerHTML = ICONS[m.icon] || ICONS.grid;
  $("h3", el).textContent = m.name;
  $("p", el).textContent = m.desc;
  const sw = $(".switch input", el);
  sw.addEventListener("change", async () => {
    sw.disabled = true;
    try {
      const st = await api().set_module(m.id, sw.checked);
      render(st);
      const now = st.modules.find((x) => x.id === m.id);
      if (sw.checked && now && now.level === "error") toast(`${m.name}: ${now.status}`);
    } catch (e) {
      toast("Erro: " + e);
    } finally {
      sw.disabled = !cards.get(m.id).ready;
    }
  });
  return el;
}

function renderSettings(el, m) {
  const box = $(".mod-sets", el);
  const keys = Object.keys(m.settings || {});
  box.hidden = keys.length === 0;
  if (box.dataset.keys !== keys.join(",")) {
    box.dataset.keys = keys.join(",");
    box.innerHTML = "";
    for (const k of keys) {
      const lab = document.createElement("label");
      lab.innerHTML = '<span class="switch small"><input type="checkbox"><i></i></span><span></span>';
      $("span:last-child", lab).textContent = (SETTING_LABELS[m.id] || {})[k] || k;
      const inp = $("input", lab);
      inp.dataset.key = k;
      inp.addEventListener("change", async () => render(await api().set_module_setting(m.id, k, inp.checked)));
      box.appendChild(lab);
    }
  }
  for (const inp of $$("input", box)) {
    const v = m.settings[inp.dataset.key];
    if (typeof v === "boolean") inp.checked = v;
  }
}

function renderModules(list) {
  const box = $("#mods");
  const seen = new Set();
  for (const m of list) {
    seen.add(m.id);
    let c = cards.get(m.id);
    if (!c) {
      c = { el: makeCard(m) };
      cards.set(m.id, c);
      box.appendChild(c.el);
    }
    c.ready = m.ready;
    const el = c.el;
    el.classList.toggle("soon", !m.ready);
    el.classList.toggle("running", m.running);
    el.classList.toggle("error", m.level === "error");
    $(".chip", el).hidden = m.ready;
    const sw = $(".switch input", el);
    if (document.activeElement !== sw) sw.checked = m.enabled;
    sw.disabled = !m.ready;
    $(".switch", el).hidden = !m.ready;
    $(".led", el).className = "led " + (m.ready ? m.level : "off");
    const st = $(".st", el);
    st.textContent = m.ready ? m.status : "Chega na próxima versão";
    st.className = "st " + m.level;
    renderSettings(el, m);
  }
  for (const [id, c] of cards) if (!seen.has(id)) { c.el.remove(); cards.delete(id); }
}

// ------------------------------------------------------------ configurações
$("#set-startup").addEventListener("change", async (e) => render(await api().set_startup(e.target.checked)));
$("#set-open").addEventListener("change", async (e) => render(await api().set_open_on_start(e.target.checked)));
$$("[data-open]").forEach((b) => b.addEventListener("click", () => api().open_path(b.dataset.open)));
$$("[data-url]").forEach((a) =>
  a.addEventListener("click", (e) => {
    e.preventDefault();
    api().open_url(a.dataset.url);
  })
);
$("#btn-hide").addEventListener("click", () => api().hide());
$("#btn-quit").addEventListener("click", () => api().quit());

// ------------------------------------------------------------ estado
function render(st) {
  if (!st) return;
  $("#ver").textContent = "v" + st.version + (st.dev ? " · dev" : "");
  renderModules(st.modules);
  $("#set-startup").checked = st.app.startup;
  $("#set-open").checked = st.app.open_on_start;
  $("#data-path").textContent = st.paths.data;
}

window.katana = { render };

// sem menu de contexto nem atalhos do navegador (é um app, não um site)
document.addEventListener("contextmenu", (e) => e.preventDefault());
document.addEventListener("keydown", (e) => {
  if ((e.ctrlKey && ["r", "p", "f", "u"].includes(e.key.toLowerCase())) || e.key === "F5") e.preventDefault();
});

window.addEventListener("pywebviewready", async () => render(await api().get_state()));
