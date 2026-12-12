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
  clips: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><rect x="3" y="6" width="13" height="12" rx="2"/><path d="M16 10.5l5-3v9l-5-3z"/><circle cx="7.5" cy="10" r="1.3" fill="currentColor" stroke="none"/></svg>',
  profiles: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M4 7h10M18 7h2M4 17h4M12 17h8"/><circle cx="16" cy="7" r="2.2"/><circle cx="10" cy="17" r="2.2"/></svg>',
  flask: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M9.5 3.5h5M10.5 3.5v5.2L5.2 18a1.8 1.8 0 0 0 1.6 2.5h10.4a1.8 1.8 0 0 0 1.6-2.5l-5.3-9.3V3.5"/><path d="M7.5 14.5h9"/></svg>',
};

$$("[data-icon]").forEach((el) => (el.innerHTML = ICONS[el.dataset.icon] || ""));

// ------------------------------------------------------------ navegação
$$("#nav button").forEach((b) =>
  b.addEventListener("click", () => {
    $$("#nav button").forEach((x) => x.classList.toggle("on", x === b));
    $$(".page").forEach((p) => p.classList.toggle("on", p.id === "page-" + b.dataset.page));
    if (b.dataset.page === "library") loadLibrary();
  })
);

// ------------------------------------------------------------ aviso
let toastTimer = null;
// erros do Python chegam como "Error: ValueError: texto" — mostra só o texto
const errText = (e) => String(e).replace(/^(Error:\s*)?(\w+(Error|Exception):\s*)?/, "");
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
    <div class="live" hidden></div>
    <div class="mod-sets" hidden></div>
    <div class="hint" hidden></div>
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
      toast(errText(e));
    } finally {
      sw.disabled = !cards.get(m.id).ready;
    }
  });
  return el;
}

// ------------------------------------------------------------ campos de configuração (vêm do Python)
const fmt = (f, v) => `${f.key === "gain" && v > 0 ? "+" : ""}${v}${f.unit || ""}`;

function makeField(mid, f) {
  // <label> repassa cliques para o 1º botão dentro dele: listas e botões usam <div>
  const el = document.createElement(f.type === "profiles" || f.type === "button" ? "div" : "label");
  el.className = "field " + f.type;
  el.dataset.key = f.key;
  const send = async (v) => {
    try {
      render(await api().set_module_setting(mid, f.key, v));
    } catch (e) {
      toast(errText(e));
    }
  };
  if (f.type === "bool") {
    el.innerHTML = '<span class="switch small"><input type="checkbox"><i></i></span><span class="lab"></span>';
    $("input", el).addEventListener("change", (e) => send(e.target.checked));
  } else if (f.type === "range") {
    el.innerHTML = '<span class="lab"></span><b class="val"></b><input type="range">';
    const r = $("input", el);
    Object.assign(r, { min: f.min, max: f.max, step: f.step || 1 });
    r.addEventListener("input", () => ($(".val", el).textContent = fmt(f, +r.value)));
    r.addEventListener("change", () => send(+r.value));
  } else if (f.type === "select") {
    el.innerHTML = '<span class="lab"></span><select></select>';
    $("select", el).addEventListener("change", (e) => send(e.target.value));
  } else if (f.type === "profiles") {
    el.className = "field profiles";
    el.innerHTML = `<div class="plist"></div>
      <form class="pnew"><input type="text" maxlength="40" placeholder="Nome do perfil (ex.: Fone para call)">
      <button class="btn small" type="submit">Salvar o áudio atual</button></form>`;
    $(".pnew", el).addEventListener("submit", async (e) => {
      e.preventDefault();
      const inp = $(".pnew input", el);
      try {
        render(await api().set_module_setting(mid, "create", inp.value));
        inp.value = "";
      } catch (err) {
        toast(errText(err));
      }
    });
    $(".plist", el).addEventListener("click", async (e) => {
      const b = e.target.closest("button[data-act]");
      if (!b) return;
      e.preventDefault();
      const id = b.closest(".prow").dataset.id;
      const act = b.dataset.act;
      if (act === "delete" && !confirm("Excluir este perfil?")) return;
      let arg = id;
      if (act === "rename") {
        const name = prompt("Novo nome do perfil:", $(".pname", b.closest(".prow")).textContent);
        if (!name) return;
        arg = { id, name };
      } else if (act === "up" || act === "down") {
        arg = { id, delta: act === "up" ? -1 : 1 };
      }
      b.disabled = true;
      try {
        render(await api().set_module_setting(mid, act === "up" || act === "down" ? "move" : act, arg));
      } catch (err) {
        toast(errText(err));
      } finally {
        b.disabled = false;
      }
    });
    return el;
  } else if (f.type === "button") {
    el.innerHTML = '<button class="btn small"><span class="lab"></span></button>';
    $("button", el).addEventListener("click", (e) => {
      e.preventDefault();
      send(true);
    });
  }
  $(".lab", el).textContent = f.label;
  return el;
}

function updateProfiles(el, f) {
  const list = $(".plist", el);
  const sig = JSON.stringify(f.value);
  if (list.dataset.sig === sig) return;
  list.dataset.sig = sig;
  list.innerHTML = "";
  if (!f.value.length) {
    list.innerHTML = '<div class="pempty">Nenhum perfil ainda. Deixe o som do Windows do jeito que quer e salve aqui embaixo.</div>';
  }
  f.value.forEach((p, i) => {
    const row = document.createElement("div");
    row.className = "prow" + (p.active ? " active" : "");
    row.dataset.id = p.id;
    row.innerHTML = `
      <div class="pinfo"><div class="ptop"><b class="pname"></b><span class="pkey"></span><span class="ptag">ATIVO</span></div>
        <div class="psum"></div></div>
      <div class="pbtns">
        <button class="btn small apply" data-act="apply">Usar</button>
        <button class="btn icon" data-act="up" title="Subir">↑</button>
        <button class="btn icon" data-act="down" title="Descer">↓</button>
        <button class="btn icon" data-act="update" title="Trocar pelo áudio atual">⟳</button>
        <button class="btn icon" data-act="rename" title="Renomear">✎</button>
        <button class="btn icon danger" data-act="delete" title="Excluir">✕</button>
      </div>`;
    $(".pname", row).textContent = p.name;
    $(".pkey", row).textContent = p.hotkey || "";
    $(".psum", row).textContent = p.summary;
    $("[data-act=up]", row).disabled = i === 0;
    $("[data-act=down]", row).disabled = i === f.value.length - 1;
    list.appendChild(row);
  });
  $(".pnew", el).hidden = f.value.length >= f.max;
}

function updateField(el, f) {
  if (f.type === "profiles") return updateProfiles(el, f);
  const busy = el.contains(document.activeElement) && document.activeElement.type === "range";
  if (f.type === "bool") $("input", el).checked = !!f.value;
  else if (f.type === "range" && !busy) {
    $("input", el).value = f.value;
    $(".val", el).textContent = fmt(f, f.value);
  } else if (f.type === "select") {
    const s = $("select", el);
    const sig = JSON.stringify(f.options);
    if (s.dataset.sig !== sig) {
      s.dataset.sig = sig;
      s.innerHTML = "";
      for (const o of f.options) {
        const opt = document.createElement("option");
        opt.value = o.value;
        opt.textContent = o.label;
        s.appendChild(opt);
      }
    }
    if (document.activeElement !== s) s.value = f.value;
  }
}

function renderSettings(el, m) {
  const box = $(".mod-sets", el);
  const fields = m.settings || [];
  box.hidden = fields.length === 0;
  const sig = fields.map((f) => f.key + ":" + f.type).join(",");
  if (box.dataset.sig !== sig) {
    box.dataset.sig = sig;
    box.innerHTML = "";
    for (const f of fields) box.appendChild(makeField(m.id, f));
  }
  for (const f of fields) updateField($(`[data-key="${f.key}"]`, box), f);
}

// ------------------------------------------------------------ medidores ao vivo
const DB_MIN = -60;
const pct = (dbv) => Math.max(0, Math.min(100, ((dbv - DB_MIN) / -DB_MIN) * 100));

function meterRow(label) {
  return `<div class="meter"><span>${label}</span><div class="bar"><i></i></div><b>—</b></div>`;
}

const LIVE = {
  clean_mic(box, d) {
    if (!box.dataset.ready) {
      box.dataset.ready = 1;
      box.innerHTML = meterRow("ENTRADA") + meterRow("SAÍDA") +
        '<div class="live-tags"><span class="tag voice"><i></i>VOZ</span><span class="tag gr"></span></div>';
    }
    const rows = $$(".meter", box);
    [[rows[0], d.in], [rows[1], d.out]].forEach(([r, v]) => {
      $(".bar i", r).style.width = pct(v) + "%";
      $(".bar i", r).classList.toggle("hot", v > -3);
      $("b", r).textContent = v <= -119 ? "—" : `${Math.round(v)} dB`;
    });
    $(".tag.voice", box).classList.toggle("on", d.gate && !d.bypass);
    const gr = $(".tag.gr", box);
    gr.textContent = d.bypass ? "COMPARANDO: SOM ORIGINAL" : d.gr > 0.5 ? `COMPRESSÃO −${d.gr.toFixed(0)} dB` : "";
    gr.hidden = !gr.textContent;
  },
};

LIVE.replay = function (box, d) {
  if (!box.dataset.ready) {
    box.dataset.ready = 1;
    box.innerHTML = meterRow("SOM DO PC") + meterRow("SUA VOZ") +
      '<div class="meter mem"><span>MEMÓRIA</span><div class="bar"><i></i></div><b>—</b></div>';
  }
  const rows = $$(".meter", box);
  [[rows[0], d.pc], [rows[1], d.mic]].forEach(([r, v]) => {
    $(".bar i", r).style.width = pct(v) + "%";
    $("b", r).textContent = v <= -119 ? "—" : `${Math.round(v)} dB`;
  });
  rows[1].classList.toggle("off", !d.with_mic);
  if (!d.with_mic) $("b", rows[1]).textContent = "fora";
  const full = Math.min(d.buf, d.secs);
  $(".bar i", rows[2]).style.width = (full / d.secs) * 100 + "%";
  $("b", rows[2]).textContent = `${Math.floor(full)}/${d.secs} s`;
};

// mesmos medidores do Replay: som do PC, sua voz e quanto já está gravado
LIVE.clips = function (box, d) {
  LIVE.replay(box, d);
  const s = $(".meter.mem span", box);
  if (s) s.textContent = "GRAVADO";
};

function live(data) {
  for (const [id, d] of Object.entries(data)) {
    const c = cards.get(id);
    if (!c || !LIVE[id]) continue;
    const box = $(".live", c.el);
    box.hidden = false;
    LIVE[id](box, d);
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
    const hint = $(".hint", el);
    hint.textContent = m.hint || "";
    hint.hidden = !m.hint || !m.ready;
    if (!m.running) {
      const lv = $(".live", el);
      lv.hidden = true;
      lv.innerHTML = "";
      delete lv.dataset.ready;
    }
    el.classList.toggle("wide", m.ready && (m.settings || []).length > 2);
  }
  for (const [id, c] of cards) if (!seen.has(id)) { c.el.remove(); cards.delete(id); }
}


// ------------------------------------------------------------ biblioteca de clipes
const LIB = { rev: null, loaded: false, list: [], thumbs: new Map() };
const libOpen = () => $("#page-library").classList.contains("on");
const fmtDur = (s) => { s = Math.round(s); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; };
const fmtSize = (b) => (b >= 1e9 ? (b / 1e9).toFixed(1).replace(".", ",") + " GB" : b < 1e6 ? "menos de 1 MB" : Math.round(b / 1e6) + " MB");
const fmtDate = (t) => {
  const d = new Date(t * 1000), now = new Date();
  const hm = d.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
  if (d.toDateString() === now.toDateString()) return `Hoje, ${hm}`;
  const y = new Date(now); y.setDate(now.getDate() - 1);
  if (d.toDateString() === y.toDateString()) return `Ontem, ${hm}`;
  return `${d.toLocaleDateString("pt-BR")}, ${hm}`;
};

async function loadLibrary() {
  try {
    const r = await api().list_clips();
    LIB.loaded = true;
    LIB.rev = r.rev;
    LIB.list = r.clips;
    renderLibrary();
  } catch (e) {
    toast(errText(e));
  }
}

function clipCard(c) {
  const el = document.createElement("article");
  el.className = "clip";
  el.dataset.name = c.name;
  el.innerHTML = `
    <div class="thumb"><span class="play"></span><span class="dur"></span></div>
    <div class="body"><div class="name"></div><div class="meta"></div><div class="tracks"></div></div>
    <div class="acts">
      <button class="btn icon" data-act="rename" title="Renomear">✎</button>
      <button class="btn icon" data-act="reveal" title="Mostrar na pasta">📁</button>
      <button class="btn icon danger" data-act="delete" title="Apagar (vai para a Lixeira)">✕</button>
    </div>`;
  $(".dur", el).textContent = fmtDur(c.dur);
  $(".name", el).textContent = c.title;
  $(".name", el).title = c.title;
  const q = c.h ? `${c.h}p${c.fps ? c.fps : ""}` : "";
  $(".meta", el).textContent = [fmtDate(c.mtime), fmtSize(c.size), q].filter(Boolean).join(" · ");
  const tr = $(".tracks", el);
  for (const t of c.tracks) {
    const s = document.createElement("span");
    s.textContent = t;
    tr.appendChild(s);
  }
  const th = $(".thumb", el);
  const key = c.name + "|" + c.size + "|" + c.mtime;
  if (LIB.thumbs.has(key)) th.style.backgroundImage = `url(${LIB.thumbs.get(key)})`;
  else
    api().clip_thumb(c.name).then((u) => {
      LIB.thumbs.set(key, u);
      th.style.backgroundImage = `url(${u})`;
    }).catch(() => {});
  th.addEventListener("click", () => openPlayer(c));
  return el;
}

function renderLibrary() {
  const grid = $("#lib-grid");
  grid.innerHTML = "";
  for (const c of LIB.list) grid.appendChild(clipCard(c));
  $("#lib-empty").hidden = LIB.list.length > 0;
  const total = LIB.list.reduce((a, c) => a + c.size, 0);
  $("#lib-sum").textContent = LIB.list.length
    ? `${LIB.list.length} ${LIB.list.length === 1 ? "clipe" : "clipes"} · ${fmtSize(total)} · só neste PC, nada é enviado para a internet.`
    : "Seus clipes ficam só neste PC. Nada é enviado para a internet.";
}

$("#lib-grid").addEventListener("click", async (e) => {
  const b = e.target.closest("button[data-act]");
  if (!b) return;
  const name = b.closest(".clip").dataset.name;
  const c = LIB.list.find((x) => x.name === name);
  const act = b.dataset.act;
  let arg = null;
  if (act === "delete" && !confirm(`Apagar "${c.title}"?\n\nO clipe vai para a Lixeira (dá para recuperar de lá).`)) return;
  if (act === "rename") {
    arg = prompt("Novo nome do clipe:", c.title);
    if (!arg || arg === c.title) return;
  }
  b.disabled = true;
  try {
    await api().clip_action(name, act, arg);
    if (act !== "reveal") await loadLibrary();
  } catch (err) {
    toast(errText(err));
  } finally {
    b.disabled = false;
  }
});
$("#lib-folder").addEventListener("click", () => api().clip_action("", "folder"));

let playing = null;
function openPlayer(c) {
  playing = c;
  $("#player-title").textContent = c.title;
  $("#player-info").textContent = `${fmtDur(c.dur)} · ${fmtSize(c.size)}` +
    (c.tracks.length > 1 ? ` · tocando a faixa "${c.tracks[0]}" (as separadas ficam para o editor)` : "");
  const v = $("#player-video");
  v.src = c.url;
  $("#player").hidden = false;
  v.play().catch(() => {});
}
function closePlayer() {
  const v = $("#player-video");
  v.pause();
  v.removeAttribute("src");
  v.load();
  $("#player").hidden = true;
  playing = null;
}
$("#player-close").addEventListener("click", closePlayer);
$("#player").addEventListener("click", (e) => { if (e.target.id === "player") closePlayer(); });
$("#player-ext").addEventListener("click", () => {
  const c = playing;
  closePlayer();
  if (c) api().clip_action(c.name, "open").catch((e) => toast(errText(e)));
});
$("#player-video").addEventListener("error", () => {
  if (playing) toast("Não deu para tocar aqui. Use \"Abrir no player do Windows\".");
});
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("#player").hidden) closePlayer(); });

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
  if (st.library && LIB.loaded && st.library.rev !== LIB.rev && libOpen()) loadLibrary();   // clipe novo/apagado
}

window.katana = { render, live };

// sem menu de contexto nem atalhos do navegador (é um app, não um site)
document.addEventListener("contextmenu", (e) => e.preventDefault());
document.addEventListener("keydown", (e) => {
  if ((e.ctrlKey && ["r", "p", "f", "u"].includes(e.key.toLowerCase())) || e.key === "F5") e.preventDefault();
});

window.addEventListener("pywebviewready", async () => render(await api().get_state()));
