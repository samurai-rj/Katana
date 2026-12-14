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
  fps: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M3.5 16.5a8.5 8.5 0 1 1 17 0"/><path d="M12 16.5l4-5"/><circle cx="12" cy="16.5" r="1.3" fill="currentColor" stroke="none"/><path d="M6.5 16.5h1M16.5 16.5h1M12 9v1"/></svg>',
  gamepad: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M7 8h10a4 4 0 014 4v2.5a2.5 2.5 0 01-4.6 1.4L15 14H9l-1.4 1.9A2.5 2.5 0 013 14.5V12a4 4 0 014-4z"/><path d="M8 10.5v3M6.5 12h3"/><circle cx="15.5" cy="11.5" r=".6" fill="currentColor"/><circle cx="17" cy="13" r=".6" fill="currentColor"/></svg>',
  broom: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M14.5 3.5l-4 8"/><path d="M6.5 11.5h8l2 9h-12z"/><path d="M8.5 15.5v5M12.5 15.5v5"/></svg>',
  tray: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M4 14v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4"/><path d="M12 4v10M8 10l4 4 4-4"/></svg>',
  power: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M12 3.5v8"/><path d="M6.8 6.8a7.5 7.5 0 1 0 10.4 0"/></svg>',
  arrow: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 19V5M6 11l6-6 6 6"/></svg>',
  flask: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M9.5 3.5h5M10.5 3.5v5.2L5.2 18a1.8 1.8 0 0 0 1.6 2.5h10.4a1.8 1.8 0 0 0 1.6-2.5l-5.3-9.3V3.5"/><path d="M7.5 14.5h9"/></svg>',
};

$$("[data-icon]").forEach((el) => (el.innerHTML = ICONS[el.dataset.icon] || ""));

// ------------------------------------------------------------ navegação
function go(page) {
  $$("#nav button").forEach((x) => x.classList.toggle("on", x.dataset.page === page));
  $("#gear").classList.toggle("on", page === "settings");
  gearMenu(false);
  $$(".page").forEach((p) => p.classList.toggle("on", p.id === "page-" + page));
  if (playing) closePlayer();
  if (openId) setOpen(null);
  $("#lib-search").hidden = page !== "library";
  $("main").scrollTop = 0;
  pvSync();
  if (page === "library") loadLibrary();
  if (page === "settings" || page === "library") loadShare();
}
$$("#nav button, #gear [data-page]").forEach((b) => b.addEventListener("click", () => go(b.dataset.page)));

// engrenagem: Ajustes, esconder na bandeja e sair
function gearMenu(open) {
  $("#gear-menu").hidden = !open;
  $("#gear").classList.toggle("open", open);
}
$("#gear-btn").addEventListener("click", (e) => { e.stopPropagation(); gearMenu($("#gear-menu").hidden); });
document.addEventListener("click", (e) => { if (!$("#gear").contains(e.target)) gearMenu(false); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("#gear-menu").hidden) { gearMenu(false); e.stopImmediatePropagation(); } }, true);

// Ajustes: um assunto por vez
$$("#cfg-nav button").forEach((b) =>
  b.addEventListener("click", () => {
    $$("#cfg-nav button").forEach((x) => x.classList.toggle("on", x === b));
    $$(".cfg-sec").forEach((s) => s.classList.toggle("on", s.id === "cfg-" + b.dataset.tab));
    if (b.dataset.tab === "upd") loadUpdate();
  })
);

// ------------------------------------------------------------ aviso
let toastTimer = null;
// erros do Python chegam como "Error: ValueError: texto" — mostra só o texto
const errText = (e) => String(e).replace(/^(Error:\s*)?(\w+(Error|Exception):\s*)?/, "");
let toastFn = null;
function toast(msg, action) {
  const t = $("#toast");
  $("#toast-msg").textContent = msg;
  const b = $("#toast-act");
  toastFn = action ? action.fn : null;
  b.hidden = !action;
  if (action) b.textContent = action.label;
  t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (t.hidden = true), action ? 7000 : 4500);
}
$("#toast-act").addEventListener("click", () => { $("#toast").hidden = true; if (toastFn) toastFn(); });

// ------------------------------------------------------------ módulos
const cards = new Map();

// um cartão aberto por vez (os outros ficam recolhidos, só nome + status); vale enquanto o Katana está aberto
// (a janela roda em modo privado: ao abrir de novo, tudo começa recolhido)
// as opções de uma ferramenta abrem numa gaveta à direita (uma por vez)
let openId = null;

function setOpen(id) {
  openId = id;
  for (const [mid, c] of cards) {
    const on = mid === id;
    c.el.classList.toggle("open", on);
    $(".mod-more", c.el).setAttribute("aria-expanded", on);
    $(".mod-more", c.el).title = on ? "Fechar opções" : "Opções";
    if (on) $(".drw-scroll", c.el).scrollTop = 0;
  }
  $("#scrim").hidden = !id;
  // Modo Jogo aberto: a lista "Escolha um programa aberto" acompanha o que você abrir ou fechar
  clearInterval(appsTimer);
  appsTimer = null;
  if (id === "game_mode") {
    const tick = async () => {
      try { if (openId === "game_mode") render(await api().apps_refresh()); } catch (e) { /* ignora */ }
    };
    tick();
    appsTimer = setInterval(tick, 3000);
  }
}
let appsTimer = null;
$("#scrim").addEventListener("click", () => setOpen(null));

function makeCard(m) {
  const el = document.createElement("article");
  el.className = "mod";
  el.innerHTML = `
    <div class="mod-head">
      <div class="mod-ico"><i></i></div>
      <div class="mod-txt">
        <h3></h3>
        <div class="mod-desc"></div>
        <div class="mod-foot"><span class="led"></span><span class="st"></span></div>
      </div>
      <span class="chip" hidden>EM BREVE</span>
      <span class="switch"><input type="checkbox" aria-label="Ligar"><i></i></span>
      <button class="mod-more" type="button" aria-expanded="false" title="Opções">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M9 6l6 6-6 6"/></svg></button>
    </div>
    <div class="mod-body">
      <div class="drw-head">
        <div class="mod-ico"><i></i></div>
        <div class="drw-txt"><h4></h4><p></p></div>
        <button class="btn icon drw-close" type="button" title="Fechar (Esc)">✕</button>
      </div>
      <div class="drw-scroll">
        <div class="live" hidden></div>
        <div class="mod-sets" hidden></div>
        <div class="hint" hidden></div>
      </div>
    </div>`;
  $$(".mod-ico i", el).forEach((i) => (i.innerHTML = ICONS[m.icon] || ICONS.grid));
  $("h3", el).textContent = m.name;
  $("h4", el).textContent = m.name;
  $(".mod-desc", el).textContent = m.desc;
  $(".drw-txt p", el).textContent = m.desc;
  // clicar no cartão (fora do liga/desliga) abre/fecha as opções
  $(".mod-head", el).addEventListener("click", (e) => {
    if (e.target.closest(".switch")) return;
    setOpen(openId === m.id ? null : m.id);
  });
  $(".drw-close", el).addEventListener("click", () => setOpen(null));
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


// ------------------------------------------------------------ atalho que a pessoa escolhe (grava as teclas)
// nome da tecla (KeyboardEvent.code) -> nome usado no Python (katana/core/hotkeys.py)
function keyName(code) {
  let m;
  if ((m = code.match(/^Key([A-Z])$/))) return m[1].toLowerCase();
  if ((m = code.match(/^Digit(\d)$/))) return m[1];
  if ((m = code.match(/^F(\d{1,2})$/))) return "f" + m[1];
  if ((m = code.match(/^Numpad(\d)$/))) return "num" + m[1];
  return {
    Insert: "insert", Delete: "delete", Home: "home", End: "end", PageUp: "pageup", PageDown: "pagedown",
    Pause: "pause", ScrollLock: "scrolllock", Space: "space", ArrowUp: "up", ArrowDown: "down",
    ArrowLeft: "left", ArrowRight: "right", NumpadAdd: "numadd", NumpadSubtract: "numsub",
    NumpadMultiply: "nummul", NumpadDivide: "numdiv", NumpadDecimal: "numdot",
  }[code] || "";
}
const MOD_CODES = ["ControlLeft", "ControlRight", "AltLeft", "AltRight", "ShiftLeft", "ShiftRight", "MetaLeft", "MetaRight"];
let hkActive = null;   // { el, mid, stop }

function hkStart(el, mid, key = "hotkey") {
  if (hkActive) hkActive.stop(false);
  const btn = $(".hk", el);
  const old = btn.textContent;
  btn.classList.add("rec");
  btn.textContent = "Aperte a combinação…";
  $(".hk-tip", el).textContent = "Esc cancela. Se nada aparecer, a combinação já é de outro programa.";
  try { api().hotkey_capture(true); } catch (e) { /* sem api: só a tela */ }
  const onKey = async (e) => {
    e.preventDefault();
    e.stopPropagation();
    if (e.code === "Escape") return stop(false);
    const mods = [e.ctrlKey && "ctrl", e.altKey && "alt", e.shiftKey && "shift"].filter(Boolean);
    if (MOD_CODES.includes(e.code)) {       // só os modificadores por enquanto: mostra o que já está apertado
      btn.textContent = mods.map((x) => x[0].toUpperCase() + x.slice(1)).join(" + ") + " + …";
      return;
    }
    const k = keyName(e.code);
    if (!k) { $(".hk-tip", el).textContent = "Essa tecla não pode ser usada como atalho. Tente outra."; return; }
    stop(true);
    try {
      render(await api().set_module_setting(mid, key, [...mods, k].join("+")));
      toast("Atalho trocado");
    } catch (err) {
      btn.textContent = old;
      toast(errText(err));
    }
  };
  const onBlur = () => stop(false);
  function stop(keep) {
    window.removeEventListener("keydown", onKey, true);
    window.removeEventListener("blur", onBlur);
    document.removeEventListener("pointerdown", onOut, true);
    btn.classList.remove("rec");
    if (!keep) btn.textContent = old;
    $(".hk-tip", el).textContent = "Clique para trocar";
    hkActive = null;
    try { api().hotkey_capture(false); } catch (e) { /* idem */ }
  }
  const onOut = (e) => { if (!btn.contains(e.target)) stop(false); };
  window.addEventListener("keydown", onKey, true);
  window.addEventListener("blur", onBlur);
  document.addEventListener("pointerdown", onOut, true);
  hkActive = { el, mid, stop };
}

// ------------------------------------------------------------ tempo livre (min + s)
const secsLabel = (s) => (s < 60 ? `${s} s` : `${Math.floor(s / 60)} min${s % 60 ? " " + (s % 60) + " s" : ""}`);

// ------------------------------------------------------------ campos de configuração (vêm do Python)
const fmt = (f, v) => `${f.key === "gain" && v > 0 ? "+" : ""}${v}${f.unit || ""}`;

function makeField(mid, f) {
  // <label> repassa cliques para o 1º botão dentro dele: listas e botões usam <div>
  const el = document.createElement(["profiles", "button", "hotkey", "duration", "cleanup", "games", "apps"].includes(f.type) ? "div" : "label");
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
    el.innerHTML = '<span class="lab"></span><select></select><small class="dur-note sel-note" hidden></small>';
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
  } else if (f.type === "cleanup") {
    return makeCleanup(mid, el);
  } else if (f.type === "games") {
    return makeGames(mid, el);
  } else if (f.type === "apps") {
    return makeApps(mid, el);
  } else if (f.type === "hotkey") {
    el.innerHTML = `<span class="lab"></span><button class="hk" type="button"></button>
      <small class="hk-tip">Clique para trocar</small><small class="hk-warn" hidden></small>`;
    $(".hk", el).addEventListener("click", (e) => { e.preventDefault(); if (!hkActive) hkStart(el, mid, f.key); });
  } else if (f.type === "duration") {
    el.innerHTML = `<span class="lab"></span><b class="val"></b>
      <div class="dur-presets"></div>
      <div class="dur-custom"><input type="number" class="dm" min="0" max="${Math.floor(f.max / 60)}" aria-label="minutos"><span>min</span>
        <input type="number" class="ds" min="0" max="59" aria-label="segundos"><span>s</span>
        <button class="btn small" type="button">Usar</button></div>
      <small class="dur-note"></small>`;
    const pre = $(".dur-presets", el);
    for (const s of f.presets || []) {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "pre";
      b.dataset.s = s;
      b.textContent = secsLabel(s);
      b.addEventListener("click", (e) => { e.preventDefault(); send(s); });
      pre.appendChild(b);
    }
    const commit = () => {
      const m = Math.max(0, parseInt($(".dm", el).value || "0", 10));
      const s = Math.max(0, parseInt($(".ds", el).value || "0", 10));
      send(`${m}:${s}`);
    };
    $(".dur-custom .btn", el).addEventListener("click", (e) => { e.preventDefault(); commit(); });
    $$(".dur-custom input", el).forEach((i) => i.addEventListener("keydown", (e) => { if (e.key === "Enter") commit(); }));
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
        <button class="btn small" data-act="edit" title="Cortar e escolher as faixas">✂ Editar</button>
      <span class="ed-sp"></span>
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

// ------------------------------------------------------------ Modo Jogo: programas pausados durante o jogo
function makeApps(mid, el) {
  el.innerHTML = `<span class="lab">Pausar durante o jogo</span>
    <small class="ap-note">O programa congela e volta de onde parou quando o jogo fecha. Libera a CPU e a placa de vídeo
      que ele usava; a memória dele continua reservada.</small>
    <div class="ap-now" hidden><div class="ap-now-head"><b>Pausado agora</b>
      <button class="btn small ap-resume" type="button">Retomar agora</button></div><div class="ap-now-list"></div></div>
    <div class="ap-fail" hidden></div>
    <div class="ap-list"></div>
    <div class="ap-add"><select><option value="">Escolha um programa aberto…</option></select>
      <button class="btn small" type="button">Adicionar</button></div>`;
  const act = async (key, v) => {
    try {
      render(await api().set_module_setting(mid, key, v));
    } catch (e) {
      toast(errText(e));
    }
  };
  $(".ap-add .btn", el).addEventListener("click", (e) => {
    e.preventDefault();
    const v = $(".ap-add select", el).value;
    if (!v) return toast("Escolha um programa na lista");
    act("app_add", v);
  });
  $(".ap-list", el).addEventListener("click", (e) => {
    const b = e.target.closest("button[data-act=remove]");
    if (!b) return;
    e.preventDefault();
    act("app_remove", b.closest(".ap-row").dataset.exe);
  });
  $(".ap-resume", el).addEventListener("click", (e) => { e.preventDefault(); act("resume_now", true); });
  return el;
}

function updateApps(el, f) {
  const v = f.value;
  el._val = v;
  const sig = JSON.stringify(v);
  if (el.dataset.sig === sig) return;
  el.dataset.sig = sig;
  const now = $(".ap-now", el);
  now.hidden = !v.now.length;
  $(".ap-now-list", el).innerHTML = "";
  for (const n of v.now) {
    const d = document.createElement("div");
    d.innerHTML = "<b></b> <span></span>";
    $("b", d).textContent = n.name;
    $("span", d).textContent = n.text;
    $(".ap-now-list", el).appendChild(d);
  }
  const fail = $(".ap-fail", el);
  fail.hidden = !v.fails.length;
  fail.textContent = v.fails.length ? "Não pausou: " + v.fails.join("; ") : "";
  const list = $(".ap-list", el);
  list.innerHTML = "";
  if (!v.picked.length) {
    list.innerHTML = '<div class="pempty">Nenhum programa escolhido. Adicione aqui embaixo o que você não usa enquanto joga (ex.: navegador, launcher, programa de sincronizar arquivos).</div>';
  }
  for (const a of v.picked) {
    const row = document.createElement("div");
    row.className = "ap-row" + (a.paused ? " paused" : "");
    row.dataset.exe = a.exe;
    row.innerHTML = `<div class="ap-info"><div><b class="ap-name"></b><span class="ap-tag">PAUSADO</span></div>
      <small class="ap-state"></small><small class="ap-warn"></small></div>
      <button class="btn icon danger" data-act="remove" title="Tirar da lista">✕</button>`;
    $(".ap-name", row).textContent = a.name;
    $(".ap-state", row).textContent = a.info;
    $(".ap-warn", row).textContent = a.warn ? "Atenção: " + a.warn : "";
    list.appendChild(row);
  }
  const sel = $(".ap-add select", el);
  if (document.activeElement === sel) { delete el.dataset.sig; return; }   // lista aberta: não mexe agora
  const keep = sel.value;
  sel.innerHTML = '<option value="">Escolha um programa aberto…</option>';
  for (const o of v.options) {
    const opt = document.createElement("option");
    opt.value = o.exe;
    opt.textContent = o.label;
    sel.appendChild(opt);
  }
  if (v.options.some((o) => o.exe === keep)) sel.value = keep;
}

// ------------------------------------------------------------ Modo Jogo: jogos já vistos
function makeGames(mid, el) {
  el.innerHTML = '<span class="lab"></span><div class="gm-list"></div>';
  $(".lab", el).textContent = "Jogos";
  const act = async (key, v) => {
    try {
      render(await api().set_module_setting(mid, key, v));
    } catch (e) {
      toast(errText(e));
    }
  };
  const list = $(".gm-list", el);
  list.addEventListener("change", (e) => {
    const row = e.target.closest(".gm-row");
    if (!row) return;
    if (e.target.matches("input[type=checkbox]")) act("game", { key: row.dataset.key, on: e.target.checked });
    else if (e.target.matches("select")) act("game", { key: row.dataset.key, profile: e.target.value });
  });
  list.addEventListener("click", (e) => {
    const b = e.target.closest("button[data-act=forget]");
    if (!b) return;
    e.preventDefault();
    const row = b.closest(".gm-row");
    if (confirm(`Esquecer "${$(".gm-name", row).textContent}"? Se ele abrir de novo, volta para a lista.`)) act("forget", row.dataset.key);
  });
  return el;
}

function updateGames(el, f) {
  const list = $(".gm-list", el);
  const sig = JSON.stringify([f.value, f.profiles]);
  if (list.dataset.sig === sig) return;
  list.dataset.sig = sig;
  list.innerHTML = "";
  if (!f.value.length) {
    list.innerHTML = '<div class="pempty">Nenhum jogo ainda. Abra um jogo em tela cheia e ele aparece aqui sozinho.</div>';
    return;
  }
  for (const g of f.value) {
    const row = document.createElement("div");
    row.className = "gm-row" + (g.playing ? " playing" : "") + (g.on ? "" : " off");
    row.dataset.key = g.key;
    row.innerHTML = `<label class="switch small" title="Usar o Modo Jogo neste jogo"><input type="checkbox"><i></i></label>
      <b class="gm-name"></b><span class="gm-tag">JOGANDO</span>
      <select title="Perfil de áudio neste jogo"></select>
      <button class="btn icon danger" data-act="forget" title="Esquecer este jogo">✕</button>`;
    $("input", row).checked = g.on;
    $(".gm-name", row).textContent = g.name;
    const sel = $("select", row);
    for (const o of f.profiles) {
      const opt = document.createElement("option");
      opt.value = o.value;
      opt.textContent = o.label;
      sel.appendChild(opt);
    }
    sel.value = g.profile;
    sel.disabled = !g.on;
    $("[data-act=forget]", row).disabled = g.playing;
    list.appendChild(row);
  }
}

// ------------------------------------------------------------ Faxina honesta
function makeCleanup(mid, el) {
  el.innerHTML = `<div class="cl-top"><button class="btn small cl-scan" type="button">Analisar</button>
      <span class="cl-sum"></span><button class="btn small cl-go" type="button">Limpar selecionados</button></div>
    <div class="cl-report" hidden></div>
    <div class="cl-list"></div>
    <details class="cl-nots"><summary>O que a Faxina não faz (e por quê)</summary><div class="cl-nlist"></div></details>`;
  const act = async (key, v) => {
    try {
      render(await api().set_module_setting(mid, key, v));
    } catch (e) {
      toast(errText(e));
    }
  };
  $(".cl-scan", el).addEventListener("click", (e) => { e.preventDefault(); act("scan", true); });
  $(".cl-list", el).addEventListener("change", (e) => {
    const i = e.target.closest("input[data-id]");
    if (!i) return;
    if (i.dataset.logs && i.checked) {
      const name = i.closest(".cl-row").querySelector(".cl-name").textContent;
      const ok = confirm(`Marcar "${name}"?\n\nSão registros do Windows (confirmação 1 de 2). ` +
        "Apagar não muda nada no uso do PC, mas some o histórico que ajuda a descobrir por que algo travou, " +
        "e não dá para recuperar.\n\nVocê vai confirmar de novo na hora de limpar.");
      if (!ok) { i.checked = false; return; }
      return act("toggle", { id: i.dataset.id, on: true, confirmed: true });
    }
    act("toggle", { id: i.dataset.id, on: i.checked });
  });
  $(".cl-go", el).addEventListener("click", (e) => {
    e.preventDefault();
    const v = el._val;
    if (!v) return;
    const sel = v.rows.filter((r) => r.checked && !r.busy && r.count);
    if (!sel.length) return toast("Marque o que quer limpar");
    const lines = sel.map((r) => `• ${r.name}: ${r.size_text}${r.logs ? " (registro do Windows, apaga de vez)" : r.permanent ? " (apaga de vez)" : r.recycle ? " (vai para a Lixeira)" : ""}`);
    const msg = `Limpar agora?\n\n${lines.join("\n")}\n\nTotal: ${v.selected_text}. Arquivos em uso ficam onde estão.`;
    if (!confirm(msg)) return;
    const logs = sel.filter((r) => r.logs);
    if (logs.length) {
      const again = "Confirmação 2 de 2: apagar de vez estes registros do Windows?\n\n" +
        logs.map((r) => `• ${r.name}: ${r.size_text}`).join("\n") + "\n\nNão dá para recuperar depois.";
      if (!confirm(again)) return toast("Nada foi apagado");
      return act("clean", { logs_ok: true });
    }
    act("clean", true);
  });
  return el;
}

function updateCleanup(el, f) {
  const v = f.value;
  el._val = v;
  const busy = v.scanning || v.cleaning;
  const scan = $(".cl-scan", el);
  scan.disabled = busy;
  scan.textContent = v.scanning ? "Analisando…" : v.scanned ? "Analisar de novo" : "Analisar";
  const go = $(".cl-go", el);
  go.disabled = busy || !v.selected;
  go.textContent = v.cleaning ? "Limpando…" : `Limpar selecionados${v.selected ? " (" + v.selected_text + ")" : ""}`;
  go.hidden = !v.scanned && !v.rows.length;
  $(".cl-sum", el).textContent = v.rows.length ? "" : "Mede primeiro, não apaga nada.";
  const rep = $(".cl-report", el);
  rep.textContent = v.report || "";
  rep.hidden = !v.report;
  const nl = $(".cl-nlist", el);
  if (!nl.childElementCount) {
    for (const n of v.nots) {
      const d = document.createElement("div");
      d.className = "cl-not";
      d.innerHTML = "<b></b><span></span>";
      $("b", d).textContent = n.name;
      $("span", d).textContent = n.why;
      nl.appendChild(d);
    }
  }
  const list = $(".cl-list", el);
  const sig = JSON.stringify(v.rows) + busy;
  if (list.dataset.sig === sig) return;
  list.dataset.sig = sig;
  list.innerHTML = "";
  for (const r of v.rows) {
    const row = document.createElement("label");
    const off = !!r.busy || !r.count || busy;
    row.className = "cl-row" + (off ? " off" : "") + (r.permanent || r.logs ? " perm" : "");
    row.innerHTML = `<span class="switch small"><input type="checkbox"><i></i></span>
      <div class="cl-info"><div class="cl-head"><b class="cl-name"></b><span class="cl-size"></span></div>
      <div class="cl-what"></div><div class="cl-after"></div><div class="cl-busy"></div></div>`;
    const cb = $("input", row);
    cb.dataset.id = r.id;
    if (r.logs) {
      cb.dataset.logs = 1;
      const tag = document.createElement("span");
      tag.className = "cl-tag";
      tag.textContent = "REGISTRO DO WINDOWS";
      $(".cl-head", row).insertBefore(tag, $(".cl-size", row));
    }
    cb.checked = r.checked;
    cb.disabled = off;
    $(".cl-name", row).textContent = r.name;
    $(".cl-size", row).textContent = r.count ? r.size_text : "vazio";
    $(".cl-what", row).textContent = r.what;
    $(".cl-after", row).textContent = r.after;
    $(".cl-busy", row).textContent = r.busy || "";
    list.appendChild(row);
  }
}

function updateField(el, f) {
  if (f.type === "profiles") return updateProfiles(el, f);
  if (f.type === "cleanup") return updateCleanup(el, f);
  if (f.type === "games") return updateGames(el, f);
  if (f.type === "apps") return updateApps(el, f);
  const busy = el.contains(document.activeElement) && document.activeElement.type === "range";
  if (f.type === "bool") $("input", el).checked = !!f.value;
  else if (f.type === "hotkey") {
    if (!$(".hk", el).classList.contains("rec")) $(".hk", el).textContent = f.text;
    const w = $(".hk-warn", el);
    w.textContent = f.warn || "";
    w.hidden = !f.warn;
  } else if (f.type === "duration") {
    $(".val", el).textContent = secsLabel(f.value);
    $$(".pre", el).forEach((b) => b.classList.toggle("on", +b.dataset.s === f.value));
    if (!el.contains(document.activeElement)) {
      $(".dm", el).value = Math.floor(f.value / 60);
      $(".ds", el).value = f.value % 60;
    }
    $(".dur-note", el).textContent = `De ${f.min} s até ${f.max / 60} min. ${f.note || ""}`;
  } else if (f.type === "range" && !busy) {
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
    const n = $(".sel-note", el);
    n.textContent = f.note || "";
    n.hidden = !f.note;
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
  if (data.clips) liveNow(data.clips);
  for (const [id, d] of Object.entries(data)) {
    const c = cards.get(id);
    if (!c || !LIVE[id]) continue;
    const box = $(".live", c.el);
    box.hidden = false;
    LIVE[id](box, d);
  }
}

function catBox(cats, id) {
  let sec = $(`#mods .cat[data-cat="${id}"]`);
  if (!sec) {
    const info = (cats || []).find((c) => c.id === id) || { id, name: id, desc: "" };
    sec = document.createElement("section");
    sec.className = "cat";
    sec.dataset.cat = id;
    sec.innerHTML = '<header class="cat-head"><h2></h2><p></p></header><div class="mods"></div>';
    $("h2", sec).textContent = info.name;
    $("p", sec).textContent = info.desc;
    // na ordem das categorias
    const order = (cats || []).map((c) => c.id);
    const after = $$("#mods .cat").find((x) => order.indexOf(x.dataset.cat) > order.indexOf(id));
    $("#mods").insertBefore(sec, after || null);
  }
  return $(".mods", sec);
}

function renderModules(list, cats) {
  const seen = new Set();
  for (const m of list) {
    seen.add(m.id);
    let c = cards.get(m.id);
    if (!c) {
      c = { el: makeCard(m) };
      cards.set(m.id, c);
      catBox(cats, m.category || "other").appendChild(c.el);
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
    $(".st", el).title = st.textContent;
  }
  for (const [id, c] of cards) if (!seen.has(id)) { c.el.remove(); cards.delete(id); }
  $$("#mods .cat").forEach((s) => (s.hidden = !$(".mod", s)));
}


// ------------------------------------------------------------ biblioteca de clipes (galeria)
const LIB = { rev: null, loaded: false, list: [], thumbs: new Map(), view: { type: "kind", v: "all" }, q: "", sort: "new",
  disk: null, sel: new Set(), picking: false, anchor: null };
const GAMEICON = {};                     // nome do jogo -> ícone (vem do jogo aberto na barra do topo)
const fmtDur = (s) => { s = Math.round(s); const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
  return h ? `${h}:${String(m).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}` : `${m}:${String(s % 60).padStart(2, "0")}`; };
const fmtSize = (b) => (b >= 1e9 ? (b / 1e9).toFixed(1).replace(".", ",") + " GB" : b < 1e6 ? "menos de 1 MB" : Math.round(b / 1e6) + " MB");
const fmtHM = (t) => new Date(t * 1000).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
function fmtDay(t) {
  const d = new Date(t * 1000), now = new Date();
  if (d.toDateString() === now.toDateString()) return "Hoje";
  const y = new Date(now); y.setDate(now.getDate() - 1);
  if (d.toDateString() === y.toDateString()) return "Ontem";
  const s = d.toLocaleDateString("pt-BR", { weekday: "long", day: "numeric", month: "long" });
  return s[0].toUpperCase() + s.slice(1);
}
const fmtDate = (t) => `${fmtDay(t)}, ${fmtHM(t)}`;
function fmtAgo(t) {
  const m = Math.round((Date.now() / 1000 - t) / 60);
  if (m < 1) return "agora";
  if (m < 60) return `há ${m} min`;
  const h = Math.round(m / 60);
  if (h < 24) return `há ${h} ${h === 1 ? "hora" : "horas"}`;
  const d = Math.round(h / 24);
  return d < 30 ? `há ${d} ${d === 1 ? "dia" : "dias"}` : new Date(t * 1000).toLocaleDateString("pt-BR");
}
const fold = (s) => s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
const quality = (c) => (c.h ? `${c.h}p${c.fps ? c.fps : ""}` : "");
const andList = (xs) => (xs.length < 2 ? xs.join("") : xs.slice(0, -1).join(", ") + " e " + xs[xs.length - 1]);
const KINDS = [["all", "Tudo"], ["clip", "Clipes"], ["rec", "Gravações"], ["edit", "Editados"], ["link", "Com link"]];
const KIND_LABEL = { rec: "Gravação", edit: "Editado" };
const GICO = {
  all: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><rect x="3.5" y="3.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="3.5" width="7" height="7" rx="1.5"/><rect x="3.5" y="13.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="13.5" width="7" height="7" rx="1.5"/></svg>',
  clip: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><rect x="3" y="6" width="13" height="12" rx="2"/><path d="M16 10.5l5-3v9l-5-3"/></svg>',
  rec: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="3.5" fill="currentColor"/></svg>',
  edit: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="6.5" cy="7" r="2.5"/><circle cx="6.5" cy="17" r="2.5"/><path d="M8.5 8.5L20 18M8.5 15.5L20 6"/></svg>',
  link: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/></svg>',
  game: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M7 8h10a4 4 0 0 1 4 4v1.5a3 3 0 0 1-5.3 1.9L14.5 14h-5l-1.2 1.4A3 3 0 0 1 3 13.5V12a4 4 0 0 1 4-4z"/><path d="M7.5 11v3M6 12.5h3"/></svg>',
  discord: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M19.3 5.3A16.6 16.6 0 0 0 15.2 4l-.5 1a15.4 15.4 0 0 0-5.4 0L8.8 4a16.6 16.6 0 0 0-4.1 1.3C2.1 9.2 1.4 13 1.7 16.8a16.8 16.8 0 0 0 5 2.5l1.1-1.7a10.8 10.8 0 0 1-1.7-.8l.4-.3a11.9 11.9 0 0 0 11 0l.4.3c-.5.3-1.1.6-1.7.8l1.1 1.7a16.7 16.7 0 0 0 5-2.5c.4-4.4-.7-8.2-3-11.5zM8.7 14.5c-1 0-1.8-.9-1.8-2s.8-2 1.8-2 1.8.9 1.8 2-.8 2-1.8 2zm6.6 0c-1 0-1.8-.9-1.8-2s.8-2 1.8-2 1.8.9 1.8 2-.8 2-1.8 2z"/></svg>',
  folder: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M3.5 7.5a2 2 0 0 1 2-2h4l2 2h7a2 2 0 0 1 2 2v7.5a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/></svg>',
};

// a assinatura do Katana: só quando clipes NOVOS chegam (nunca ao filtrar ou recarregar a lista)
function katanaCut(list) {
  window.__lastCut = true;
  const t = $("#toast");
  t.classList.remove("cut");
  void t.offsetWidth;                          // reinicia a animação se dois clipes chegarem em seguida
  t.classList.add("cut");
  setTimeout(() => t.classList.remove("cut"), 900);
  const names = new Set(list.map((c) => c.name));
  for (const card of $$("#lib-grid .clip").filter((el) => names.has(el.dataset.name))) {
    card.classList.add("drop");
    card.addEventListener("animationend", () => card.classList.remove("drop"), { once: true });
  }
}

// clipes novos: os salvos depois do último que a pessoa viu (o Python guarda esse horário na config).
// Salvos jogando, com a janela escondida, entram com "Novo" e o corte quando a janela abre.
const NEWS = { at: null, set: new Set(), told: new Set() };
function newsAnnounce() {
  if (PV.visible !== true || !LIB.loaded) return;
  const fresh = LIB.list.filter((c) => NEWS.set.has(c.name) && !NEWS.told.has(c.name)).sort((a, b) => b.mtime - a.mtime);
  if (!fresh.length) return;
  fresh.forEach((c) => NEWS.told.add(c.name));
  const top = fresh[0];
  toast(fresh.length === 1 ? `${top.kind === "rec" ? "Gravação salva" : "Clipe salvo"}: ${top.title}`
    : `${fresh.length} clipes novos enquanto a janela estava fechada`,
    { label: "Ver", fn: () => { go("library"); if (fresh.length === 1) openPlayer(top); } });
  katanaCut(fresh);
  newsSeen(top.mtime);
}
function newsSeen(m) {
  if (!(m > (NEWS.at || 0))) return;
  NEWS.at = m;
  api().clips_seen(m).catch(() => {});
}
function newsClear() {                             // a janela escondeu: quem já foi visto deixa de ser "Novo"
  NEWS.set.clear();
  $$("#lib-grid .clip.new").forEach((el) => { el.classList.remove("new"); $(".new-tag", el)?.remove(); });
}

// notify: a lista mudou sozinha (clipe salvo pelo atalho), não por uma ação na tela
async function loadLibrary(notify = false) {
  try {
    const r = await api().list_clips();
    const first = !LIB.loaded;
    if (first) {
      NEWS.at = await api().clips_seen().catch(() => null);
      if (NEWS.at == null) {                       // primeira vez: o que já existe não é "novo"
        NEWS.at = Math.max(0, ...r.clips.map((c) => c.mtime));
        if (NEWS.at) api().clips_seen(NEWS.at).catch(() => {});
      }
    }
    // clipe que surgiu por ação na tela (editar, renomear) com a janela à vista: só conta como visto
    const quiet = !notify && !first && PV.visible === true;
    for (const c of r.clips) {
      if (c.mtime <= (NEWS.at || 0) || NEWS.set.has(c.name) || NEWS.told.has(c.name)) continue;
      if (quiet) { NEWS.told.add(c.name); newsSeen(c.mtime); } else NEWS.set.add(c.name);
    }
    LIB.loaded = true;
    LIB.rev = r.rev;
    LIB.list = r.clips;
    LIB.disk = r.disk || null;
    renderLibrary();
    if (playing) {                                   // o clipe aberto pode ter mudado (nome, link)
      const now = LIB.list.find((x) => x.name === playing.name);
      if (now) { playing = now; paintPlayer(now); }
    }
    newsAnnounce();
  } catch (e) {
    toast(errText(e));
  }
}

function clipCard(c) {
  const el = document.createElement("article");
  el.className = "clip" + (NEWS.set.has(c.name) ? " new" : "");
  el.dataset.name = c.name;
  el.tabIndex = 0;
  el.innerHTML = `
    <div class="thumb"><button class="pick" type="button" data-act="pick" title="Selecionar"></button><span class="play"></span><span class="kind" hidden></span><span class="lk" hidden>Link no ar</span><span class="dur"></span></div>
    <div class="body"><div class="name"></div><div class="meta"></div></div>
    <div class="foot"><button class="cf-main" type="button"></button><span class="sp"></span>
      <button class="cf-ico" type="button" data-act="discord" title="Copiar para o Discord (Ctrl+V na conversa)">${GICO.discord}</button>
      <button class="cf-ico" type="button" data-act="reveal" title="Mostrar na pasta">${GICO.folder}</button></div>`;
  if (NEWS.set.has(c.name)) $(".thumb", el).append(Object.assign(document.createElement("span"), { className: "new-tag", textContent: "Novo" }));
  $(".dur", el).textContent = fmtDur(c.dur);
  $(".name", el).textContent = c.title;
  $(".name", el).title = c.title;
  const meta = $(".meta", el);
  if (c.game) {
    const g = document.createElement("span");
    g.className = "g";
    g.innerHTML = GAMEICON[c.game] ? `<img alt="" src="${GAMEICON[c.game]}">` : GICO.game;
    g.append(c.game);
    meta.append(g);
  }
  for (const t of [fmtSize(c.size), fmtAgo(c.mtime)]) {
    const s = document.createElement("span");
    s.textContent = t;
    meta.append(s);
  }
  meta.title = [fmtDate(c.mtime), quality(c), c.tracks.length > 1 ? `${c.tracks.length} faixas de som` : ""].filter(Boolean).join(" · ");
  const kd = $(".kind", el);
  kd.hidden = !KIND_LABEL[c.kind];
  kd.textContent = KIND_LABEL[c.kind] || "";
  kd.className = "kind k-" + (c.kind || "clip");
  const lk = $(".lk", el);
  lk.hidden = !(SHARE.on && c.link);
  if (c.link) lk.title = `${c.link} · ${fmtLeft(c.link_expires)}`;
  const main = $(".cf-main", el);
  if (SHARE.on) {
    main.dataset.act = "share";
    main.innerHTML = GICO.link + `<span>${c.link ? "Copiar link" : "Criar link"}</span>`;
    main.classList.toggle("has", !!c.link);
  } else {
    main.dataset.act = "discord";
    main.innerHTML = GICO.discord + "<span>Copiar para o Discord</span>";
    $('[data-act="discord"].cf-ico', el).remove();
  }
  el.classList.toggle("sel", LIB.sel.has(c.name));
  const th = $(".thumb", el);
  const key = c.name + "|" + c.size + "|" + c.mtime;
  if (LIB.thumbs.has(key)) th.style.backgroundImage = `url("${LIB.thumbs.get(key)}")`;
  else
    api().clip_thumb(c.name).then((u) => {
      LIB.thumbs.set(key, u);
      th.style.backgroundImage = `url("${u}")`;
    }).catch(() => {});
  return el;
}

function inView(c, v = LIB.view) {
  if (v.type === "game") return c.game === v.v;
  if (v.v === "link") return !!c.link;
  return v.v === "all" || (c.kind || "clip") === v.v;
}

function navBtn(label, count, ico, on, onClick) {
  const b = document.createElement("button");
  b.type = "button";
  b.className = "gchip" + (on ? " on" : "");
  b.innerHTML = `<i></i><span class="t"></span><span class="n"></span>`;
  if (ico.startsWith("data:")) { const im = document.createElement("img"); im.src = ico; im.alt = ""; $("i", b).append(im); }
  else $("i", b).innerHTML = ico;
  $(".t", b).textContent = label;
  $(".n", b).textContent = count;
  b.addEventListener("click", onClick);
  return b;
}

// chips que não cabem: some em degradê no fim (e rolam com a roda do mouse)
function chipsFade() {
  const n = $("#gal-chips");
  n.classList.toggle("more", n.scrollWidth - n.scrollLeft - n.clientWidth > 4);
}
$("#gal-chips").addEventListener("scroll", chipsFade);
$("#gal-chips").addEventListener("wheel", (e) => {
  const n = e.currentTarget;
  if (n.scrollWidth > n.clientWidth && Math.abs(e.deltaY) > Math.abs(e.deltaX)) { n.scrollLeft += e.deltaY; e.preventDefault(); }
}, { passive: false });
window.addEventListener("resize", chipsFade);

// filtros em chips (tipo e jogo) + o rodapé com o espaço em disco
function renderChips() {
  const nav = $("#gal-chips");
  nav.innerHTML = "";
  for (const [k, label] of KINDS) {
    const n = LIB.list.filter((c) => inView(c, { type: "kind", v: k })).length;
    if (k === "link" && !(SHARE.on && n)) continue;
    if ((k === "rec" || k === "edit") && !n) continue;
    nav.append(navBtn(label, n, GICO[k], LIB.view.type === "kind" && LIB.view.v === k,
      () => { LIB.view = { type: "kind", v: k }; renderLibrary(); }));
  }
  const games = new Map();
  for (const c of LIB.list) if (c.game) games.set(c.game, (games.get(c.game) || 0) + 1);
  const gs = [...games.entries()].sort((a, b) => b[1] - a[1]);
  if (gs.length) nav.append(Object.assign(document.createElement("span"), { className: "gsep" }));
  for (const [g, n] of gs)
    nav.append(navBtn(g, n, GAMEICON[g] || GICO.game, LIB.view.type === "game" && LIB.view.v === g,
      () => { LIB.view = { type: "game", v: g }; renderLibrary(); }));
  chipsFade();
  const total = LIB.list.reduce((a, c) => a + c.size, 0);
  const d = LIB.disk;
  $("#disk-bar").style.width = d && d.total ? Math.min(100, ((d.total - d.free) / d.total) * 100) + "%" : "0%";
  $("#disk-bar").classList.toggle("low", !!d && d.free < 10e9);
  $("#lib-sum").textContent = LIB.list.length
    ? `${fmtSize(total)} em ${LIB.list.length} ${LIB.list.length === 1 ? "arquivo" : "arquivos"}` +
      (d ? ` · ${fmtSize(d.free)} livres no disco` : "")
    : "Seus clipes ficam só neste PC. Nada é enviado para a internet.";
}

// destaque: o clipe mais novo da biblioteca, grande, com as ações principais
const HERO = { c: null, key: "" };
function thumbOf(c) {
  const key = c.name + "|" + c.size + "|" + c.mtime;
  if (LIB.thumbs.has(key)) return Promise.resolve(LIB.thumbs.get(key));
  return api().clip_thumb(c.name).then((u) => { LIB.thumbs.set(key, u); return u; });
}
function renderHero() {
  const c = Arena.hero(LIB.list);
  $("#lib-hero").hidden = !c;
  HERO.c = c;
  if (!c) { HERO.key = ""; heroAccent(null); return; }
  const key = c.name + "|" + c.size + "|" + c.mtime + "|" + (c.link || "") + "|" + SHARE.on;
  if (key === HERO.key) return;
  const sameClip = HERO.key.startsWith(c.name + "|" + c.size + "|" + c.mtime + "|");
  HERO.key = key;
  $("#hero-kind").textContent = c.kind === "rec" ? "Última gravação" : c.kind === "edit" ? "Último editado" : "Último clipe";
  $("#hero-when").textContent = fmtAgo(c.mtime);
  $("#hero-title").textContent = c.title;
  $("#hero-title").title = c.title;
  const meta = $("#hero-meta");
  meta.innerHTML = "";
  for (const t of [c.game, fmtDur(c.dur), quality(c), fmtSize(c.size)].filter(Boolean)) {
    const s = document.createElement("span");
    s.textContent = t;
    meta.append(s);
  }
  const sh = $("#hero-share");
  sh.innerHTML = SHARE.on ? GICO.link + `<span>${c.link ? "Copiar link" : "Compartilhar link"}</span>`
    : GICO.discord + "<span>Copiar para o Discord</span>";
  sh.classList.toggle("has", SHARE.on && !!c.link);
  if (sameClip) return;
  const media = $("#hero-media");
  media.style.backgroundImage = "";
  thumbOf(c).then((u) => { if (HERO.c === c) { media.style.backgroundImage = `url("${u}")`; heroAccent(u); } })
    .catch(() => heroAccent(""));
  heroMedia(c);
}
// cor por jogo: vem da miniatura do clipe em destaque (ou do ícone do jogo); escura/cinza → vermelho do Katana
function heroAccent(src) {
  const c = HERO.c;
  const set = (x) => { if (HERO.c === c) document.body.style.setProperty("--accent", x || Arena.DEFAULT_ACCENT); };
  if (!c) return set(null);
  Arena.accentFromImage(src)
    .then((x) => (x || !GAMEICON[c.game] ? x : Arena.accentFromImage(GAMEICON[c.game])))
    .then(set, () => set(null));
}

// ------------------------------------------------------------ prévia viva (sem som; uma por vez; nada com a janela escondida)
const PV = { visible: true, hoverEl: null, hoverTimer: 0 };
function pvKill(v) {
  if (!v) return;
  v.pause();
  v.removeAttribute("src");
  v.load();                                   // solta o arquivo e a memória do vídeo
  v.remove();
}
function pvMake(url) {
  const v = document.createElement("video");
  v.className = "pv";
  v.muted = true;
  v.loop = true;
  v.playsInline = true;
  v.preload = "metadata";
  v.disablePictureInPicture = true;
  v.addEventListener("error", () => pvKill(v));   // não carregou: fica a miniatura parada
  v.src = url;
  return v;
}
// o destaque só toca com a janela à vista, na tela Clipes, sem clipe aberto, sem prévia de miniatura e fora do modo seleção
function pvSync() {
  if (PV.hoverEl && !PV.hoverEl.isConnected) { clearTimeout(PV.hoverTimer); PV.hoverEl = null; }
  const v = $("#hero-media video.pv");
  if (!v) return;
  const on = PV.visible && $("#page-library").classList.contains("on") && $("#player").hidden && !PV.hoverEl && !LIB.picking
    && !matchMedia("(prefers-reduced-motion: reduce)").matches;   // "reduzir movimento" do Windows: destaque fica parado
  if (on) v.play().catch(() => {}); else v.pause();
}
function heroMedia(c) {
  const media = $("#hero-media");
  pvKill($("video.pv", media));
  if (!c || !c.url || !PV.visible) return;
  media.append(pvMake(c.url));
  pvSync();
}
function pvHoverEnd() {
  clearTimeout(PV.hoverTimer);
  if (PV.hoverEl) pvKill($("video.pv", PV.hoverEl));
  PV.hoverEl = null;
  pvSync();
}
$("#lib-grid").addEventListener("mouseover", (e) => {
  const th = e.target.closest(".clip .thumb");
  if (!th || th === PV.hoverEl) return;
  pvHoverEnd();
  if (LIB.picking || !PV.visible) return;
  PV.hoverEl = th;
  pvSync();
  PV.hoverTimer = setTimeout(() => {
    const c = LIB.list.find((x) => x.name === th.closest(".clip").dataset.name);
    if (!c || !c.url || PV.hoverEl !== th) return;
    const v = pvMake(c.url);
    th.append(v);
    v.play().catch(() => {});
  }, 250);
});
$("#lib-grid").addEventListener("mouseout", (e) => {
  if (!PV.hoverEl || (e.relatedTarget && PV.hoverEl.contains(e.relatedTarget))) return;
  if (e.target.closest(".thumb") === PV.hoverEl) pvHoverEnd();
});
// antes de apagar/renomear: as prévias soltam os arquivos (o vídeo tocando segura o arquivo e o Windows não deixa).
// O próximo loadLibrary() redesenha o destaque e a prévia dele volta.
function pvFree() {
  pvHoverEnd();
  $$("video.pv").forEach(pvKill);
  HERO.key = "";
}
// o Python avisa quando a janela some (bandeja/minimizada) ou volta
window.katanaVisible = (on) => {
  PV.visible = !!on;
  if (!on) { pvHoverEnd(); $$("video.pv").forEach(pvKill); newsClear(); }
  else { if (HERO.c) heroMedia(HERO.c); newsAnnounce(); }
};
$("#hero-play").addEventListener("click", () => HERO.c && openPlayer(HERO.c));
$("#hero-edit").addEventListener("click", () => HERO.c && openPlayer(HERO.c));
$("#hero-share").addEventListener("click", (e) => {
  if (!HERO.c) return;
  if (SHARE.on) shareClip(HERO.c, e.currentTarget); else copyForDiscord(HERO.c, e.currentTarget);
});
$("#lib-hero").addEventListener("dblclick", (e) => { if (HERO.c && !e.target.closest("button")) openPlayer(HERO.c); });
$("#lib-empty-on").addEventListener("click", () => $("#rec-on").click());

function renderLibrary() {
  const grid = $("#lib-grid");
  grid.innerHTML = "";
  if (LIB.view.type === "game" && !LIB.list.some((c) => c.game === LIB.view.v)) LIB.view = { type: "kind", v: "all" };
  if (LIB.view.v === "link" && !(SHARE.on && LIB.list.some((c) => c.link))) LIB.view = { type: "kind", v: "all" };
  renderChips();
  renderHero();
  const q = fold(LIB.q.trim());
  const by = { new: (a, b) => b.mtime - a.mtime, old: (a, b) => a.mtime - b.mtime, big: (a, b) => b.size - a.size,
    long: (a, b) => b.dur - a.dur }[LIB.sort] || ((a, b) => b.mtime - a.mtime);
  const shown = LIB.list
    .filter((c) => inView(c))
    .filter((c) => !q || fold(c.title).includes(q) || fold(c.game || "").includes(q))
    .sort(by);
  LIB.shown = shown;                       // a ordem da tela: anterior/próximo no clipe aberto
  const byDay = LIB.sort === "new" || LIB.sort === "old";
  let day = null, box = null, head = null, dayGames = null;
  const closeDay = () => { if (head && dayGames.size) $("span", head).textContent = andList([...dayGames]); };
  for (const c of shown) {
    const d = byDay ? fmtDay(c.mtime) : "";
    if (!box || d !== day) {
      closeDay();
      day = d;
      dayGames = new Set();
      box = document.createElement("div");
      box.className = "lib-grid";
      if (byDay) {
        head = document.createElement("div");
        head.className = "day";
        head.innerHTML = "<b></b><span></span>";
        $("b", head).textContent = d;
        grid.append(head);
      } else head = null;
      grid.append(box);
    }
    if (c.game) dayGames.add(c.game);
    box.appendChild(clipCard(c));
  }
  closeDay();
  $("#lib-empty").hidden = LIB.list.length > 0;
  $("#lib-none").hidden = !LIB.list.length || shown.length > 0;
  $(".gal-tools").hidden = !LIB.list.length;
  $("#lib-foot").hidden = !LIB.list.length;
  paintSel();
}

// ------------------------------------------------------------ selecionar vários (para apagar de uma vez)
function paintSel() {
  for (const n of [...LIB.sel]) if (!LIB.list.some((c) => c.name === n)) LIB.sel.delete(n);   // apagados por fora
  const on = LIB.picking || LIB.sel.size > 0;
  $("#page-library").classList.toggle("picking", on);
  $("#sel-bar").hidden = !on;
  $("#sel-start").hidden = on;
  const n = LIB.sel.size;
  $("#sel-count").textContent = n ? `${n} ${n === 1 ? "selecionado" : "selecionados"}` : "Clique nos clipes";
  $("#sel-delete").disabled = !n;
  $("#sel-delete").textContent = n ? `Apagar ${n}` : "Apagar";
  const shown = LIB.shown || [];
  $("#sel-all").textContent = shown.length && shown.every((c) => LIB.sel.has(c.name)) ? "Tirar todos" : "Selecionar todos";
  $$("#lib-grid .clip").forEach((el) => el.classList.toggle("sel", LIB.sel.has(el.dataset.name)));
  if (on && PV.hoverEl) pvHoverEnd(); else pvSync();
}

function togglePick(c, range) {
  const shown = LIB.shown || [];
  if (range && LIB.anchor) {                       // Shift+clique: do último marcado até este
    const a = shown.findIndex((x) => x.name === LIB.anchor), b = shown.findIndex((x) => x.name === c.name);
    if (a >= 0 && b >= 0) {
      for (let i = Math.min(a, b); i <= Math.max(a, b); i++) LIB.sel.add(shown[i].name);
      return paintSel();
    }
  }
  if (LIB.sel.has(c.name)) LIB.sel.delete(c.name);
  else LIB.sel.add(c.name);
  LIB.anchor = c.name;
  paintSel();
}

function endPick() {
  LIB.sel.clear();
  LIB.picking = false;
  LIB.anchor = null;
  paintSel();
}

$("#sel-start").addEventListener("click", () => { LIB.picking = true; paintSel(); });
document.addEventListener("keydown", (e) => {             // Esc: sai da seleção (se não tiver pergunta ou clipe aberto)
  if (e.key !== "Escape" || !$("#dlg").hidden || playing || !(LIB.picking || LIB.sel.size)) return;
  if (!$("#page-library").classList.contains("on")) return;
  e.preventDefault();
  endPick();
});
$("#sel-cancel").addEventListener("click", endPick);
$("#sel-all").addEventListener("click", () => {
  const shown = LIB.shown || [];
  if (shown.every((c) => LIB.sel.has(c.name))) shown.forEach((c) => LIB.sel.delete(c.name));
  else shown.forEach((c) => LIB.sel.add(c.name));
  paintSel();
});
$("#sel-delete").addEventListener("click", async () => {
  const pick = LIB.list.filter((c) => LIB.sel.has(c.name));
  if (!pick.length) return;
  const n = pick.length, links = pick.filter((c) => c.link).length;
  const size = pick.reduce((a, c) => a + c.size, 0);
  const what = n === 1 ? `"${pick[0].title}"` : `${n} clipes`;
  const ok = await ask(`Apagar ${what}?`,
    `${n === 1 ? "Ele vai" : "Eles vão"} para a Lixeira do Windows (${fmtSize(size)}; dá para recuperar de lá).` +
    (links ? ` ${links === 1 ? (n === 1 ? "O link dele" : "1 deles tem link no ar: o link") : `${links} deles têm link no ar: os links`}` +
      ` ${links === 1 ? "para" : "param"} de funcionar na hora.` : ""),
    [{ label: "Cancelar", value: "" }, { label: n === 1 ? "Apagar" : `Apagar ${n}`, value: "del", cls: "danger-solid" }]);
  if (ok !== "del") return;
  const btn = $("#sel-delete");
  btn.disabled = true;
  try {
    pvFree();
    const r = await api().clips_delete(pick.map((c) => c.name));
    if (playing && pick.some((c) => c.name === playing.name)) closePlayer();
    endPick();
    await loadLibrary();
    toast(`${r.deleted} ${r.deleted === 1 ? "clipe foi" : "clipes foram"} para a Lixeira` +
      (r.links ? ` · ${r.links === 1 ? "1 link apagado" : r.links + " links apagados"}` : "") +
      (r.errors.length ? ` · ${r.errors.length} não ${r.errors.length === 1 ? "deu" : "deram"} (aberto em outro programa?)` : ""));
  } catch (err) {
    toast(errText(err));
  } finally {
    btn.disabled = false;
  }
});

$("#lib-grid").addEventListener("click", (e) => {
  const el = e.target.closest(".clip");
  const c = el && LIB.list.find((x) => x.name === el.dataset.name);
  if (!c) return;
  const act = e.target.closest("[data-act]");
  if ((act && act.dataset.act === "pick") || e.ctrlKey || e.shiftKey || ((LIB.picking || LIB.sel.size) && !act)) {
    e.stopPropagation();
    return togglePick(c, e.shiftKey);
  }
  if (act) {
    e.stopPropagation();
    if (act.dataset.act === "share") shareClip(c, act);
    else if (act.dataset.act === "discord") copyForDiscord(c, act);
    else if (act.dataset.act === "reveal") api().clip_action(c.name, "reveal").catch((err) => toast(errText(err)));
    return;
  }
  openPlayer(c);
});
$("#lib-grid").addEventListener("keydown", (e) => {
  if (e.key !== "Enter" || e.target.closest("[data-act]")) return;
  const el = e.target.closest(".clip");
  const c = el && LIB.list.find((x) => x.name === el.dataset.name);
  if (c) openPlayer(c);
});
$("#lib-folder").addEventListener("click", () => api().clip_action("", "folder"));
$("#lib-sort").addEventListener("change", (e) => { LIB.sort = e.target.value; renderLibrary(); });
$("#lib-search").addEventListener("input", (e) => { LIB.q = e.target.value; if (LIB.loaded) renderLibrary(); });

// ------------------------------------------------------------ pergunta (no lugar do confirm do navegador)
function ask(title, text, buttons) {
  return new Promise((resolve) => {
    const box = $("#dlg"), row = $("#dlg-btns");
    $("#dlg-title").textContent = title;
    $("#dlg-text").textContent = text;
    row.innerHTML = "";
    const done = (v) => { box.hidden = true; document.removeEventListener("keydown", onKey, true); resolve(v); };
    const onKey = (e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); done(null); } };
    for (const b of buttons) {
      const el = document.createElement("button");
      el.className = "btn " + (b.cls || "");
      el.textContent = b.label;
      el.addEventListener("click", () => done(b.value));
      row.append(el);
    }
    document.addEventListener("keydown", onKey, true);
    box.hidden = false;
    $(".btn", row).focus();
  });
}

// ------------------------------------------------------------ clipe aberto: ver e editar na mesma tela
// O vídeo grande no centro, a linha do tempo com régua e zoom embaixo, os detalhes à direita. Arrastar as bordas
// vermelhas ou desligar uma faixa de som transforma o "ver" em "editar": aparece "Salvar clipe editado".
let playing = null;
const ED = { info: null, a: 0, b: 0, on: new Set(), drag: null, prevKey: "", busy: false, zoom: 1, muted: false,
  vol: 1, mode: "mix", seq: 0 };
const edV = () => $("#player-video");
const edA = () => $("#ed-audio");
const fmtT = (t) => { t = Math.max(0, t); const m = Math.floor(t / 60); const s = t - m * 60; return `${m}:${s.toFixed(1).padStart(4, "0")}`; };
const SVG = {
  folder: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M3.5 7.5a2 2 0 0 1 2-2h4l2 2h7a2 2 0 0 1 2 2v7.5a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/></svg>',
  ext: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M14 4.5h5.5V10M19.5 4.5l-8 8M17 14v4.5a1 1 0 0 1-1 1H5.5a1 1 0 0 1-1-1V8a1 1 0 0 1 1-1H10"/></svg>',
  vol: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M4 9.5h3.5L12 5.5v13l-4.5-4H4z"/><path d="M15.5 9a4 4 0 0 1 0 6M18 6.5a7.5 7.5 0 0 1 0 11"/></svg>',
  mute: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M4 9.5h3.5L12 5.5v13l-4.5-4H4z"/><path d="M16 9.5l5 5M21 9.5l-5 5"/></svg>',
};
$("#player-reveal").innerHTML = SVG.folder;
$("#player-ext").innerHTML = SVG.ext;

function paintPlayer(c) {
  $("#player-title").textContent = c.title;
  $("#player-title").title = c.title;
  if (document.activeElement !== $("#player-name")) $("#player-name").value = c.title;
  $("#player-when").textContent = [fmtDate(c.mtime), fmtDur(c.dur), quality(c), fmtSize(c.size)].filter(Boolean).join(" · ");
  $("#player-info").textContent = c.tracks.length > 1 ? `${c.tracks.length} faixas de som` : "";
  const L = LIB.shown || LIB.list, i = L.findIndex((x) => x.name === c.name);
  $("#pl-prev").disabled = i <= 0;
  $("#pl-next").disabled = i < 0 || i >= L.length - 1;
  paintShare(c);
}
function paintShare(c) {
  $("#pl-share-box").hidden = !SHARE.on;
  const btn = $("#player-share");
  if (!btn.disabled) btn.textContent = c.link ? "Copiar link" : "Criar link";
  btn.classList.toggle("has", !!c.link);
  btn.title = c.link ? "Copia o link de novo (não manda o vídeo outra vez)" : "Manda uma cópia leve para o servidor de links e copia o link";
  $("#pl-link").hidden = !c.link;
  $("#pl-url").textContent = c.link || "";
  $("#player-unshare").hidden = !c.link;
  $("#pl-left").textContent = c.link
    ? `No ar · ${fmtLeft(c.link_expires)}`
    : `Quem tiver o link assiste no navegador, sem baixar nada. Some sozinho em ${SHARE.days === 1 ? "1 dia" : SHARE.days + " dias"}.`;
}

async function openPlayer(c) {
  if (ED.busy) return toast("Espere terminar de salvar o clipe editado.");
  if (openId) setOpen(null);
  playing = c;
  pvHoverEnd();
  const hv = $("#hero-media video.pv");
  if (hv) hv.pause();                          // o clipe aberto toca sozinho
  const seq = ++ED.seq;
  Object.assign(ED, { info: { name: c.name, title: c.title, dur: c.dur || 0, tracks: [], has_mix: false },
    a: 0, b: c.dur || 0, on: new Set(), prevKey: "", mode: "mix", drag: null });
  paintPlayer(c);
  $("#ed-tracks").innerHTML = "";
  $("#ed-note").textContent = "";
  $("#pl-tracks-box").hidden = true;
  $("#ed-strip").style.backgroundImage = "";
  $("#ed-prog").hidden = true;
  const v = edV(), a = edA();
  a.pause(); a.removeAttribute("src"); a.load();
  v.src = c.url;
  edApplyVol();
  $("#player").hidden = false;
  edZoom(1);
  edDirty();
  edDraw();
  v.play().catch(() => {});
  let inf;
  try {
    inf = await api().edit_info(c.name);
  } catch (e) {
    return;                                       // sem informação de edição: o clipe ainda toca
  }
  if (seq !== ED.seq) return;                      // trocou de clipe enquanto carregava
  Object.assign(ED, { info: inf, b: inf.dur, on: new Set(inf.tracks.map((t) => t.idx)) });
  $("#ed-title").value = `${inf.title} (editado)`;
  edTracks();
  api().edit_strip(c.name).then((u) => { if (seq === ED.seq) $("#ed-strip").style.backgroundImage = `url("${u}")`; }).catch(() => {});
  edRuler();
  edDirty();
  edDraw();
}

function closePlayer() {
  if (ED.busy) { toast("Espere terminar de salvar o clipe editado."); return false; }
  ED.seq++;
  const v = edV(), a = edA();
  v.pause(); a.pause();
  v.removeAttribute("src"); a.removeAttribute("src");
  v.load(); a.load();
  $("#player").hidden = true;
  playing = null;
  ED.info = null;
  pvSync();
  return true;
}

function plStep(dir) {
  if (!playing) return;
  const L = LIB.shown || LIB.list, i = L.findIndex((x) => x.name === playing.name);
  const n = L[i + dir];
  if (n) openPlayer(n);
}

function edTracks() {
  const inf = ED.info, box = $("#ed-tracks");
  box.innerHTML = "";
  for (const t of inf.tracks) {
    const row = document.createElement("label");
    row.className = "ed-track";
    row.innerHTML = '<span class="nm"></span><span class="switch small"><input type="checkbox" checked><i></i></span>';
    $(".nm", row).textContent = t.name;
    $("input", row).addEventListener("change", (e) => {
      e.target.checked ? ED.on.add(t.idx) : ED.on.delete(t.idx);
      row.classList.toggle("off", !e.target.checked);
      edPreview();
      edDirty();
    });
    box.appendChild(row);
  }
  $("#pl-tracks-box").hidden = !inf.tracks.length;
  $("#ed-note").textContent = inf.tracks.length
    ? (inf.has_mix ? 'Desligue uma faixa para ouvir sem ela. "Tudo junto" é refeita só com as faixas ligadas.'
      : 'Desligue uma faixa para ouvir sem ela.')
    : "";
}

// o vídeo toca a mistura dele; com alguma faixa desligada, o som vem de uma prévia à parte (o vídeo fica mudo)
async function edPreview() {
  const inf = ED.info;
  if (!inf) return;
  const on = [...ED.on].sort((x, y) => x - y);
  const key = on.join(",");
  if (key === ED.prevKey) return;
  ED.prevKey = key;
  const v = edV(), a = edA();
  const wasPlaying = !v.paused;
  const stopA = () => { a.pause(); a.removeAttribute("src"); a.load(); };
  if (!inf.tracks.length || (inf.has_mix && on.length === inf.tracks.length)) { stopA(); ED.mode = "mix"; return edApplyVol(); }
  if (!on.length) { stopA(); ED.mode = "none"; return edApplyVol(); }
  try {
    const url = await api().edit_preview(inf.name, on);
    if (ED.prevKey !== key || !ED.info) return;            // mudou de novo enquanto preparava
    a.src = url;
    ED.mode = "sep";
    edApplyVol();
    a.currentTime = v.currentTime;
    if (wasPlaying || !v.paused) a.play().catch(() => {});
  } catch (e) {
    toast(errText(e));
  }
}
const edHasAudio = () => ED.mode === "sep" && !!edA().getAttribute("src");
function edApplyVol() {
  const v = edV(), a = edA();
  v.volume = a.volume = ED.vol;
  v.muted = ED.mode !== "mix" || ED.muted;
  a.muted = ED.muted;
  const off = ED.muted || ED.vol === 0;
  $("#ed-mute").innerHTML = off ? SVG.mute : SVG.vol;
  $("#ed-mute").classList.toggle("off", off);
  $("#ed-vol").value = String(ED.muted ? 0 : ED.vol);
}

// editado = cortou ou desligou alguma faixa: só aí aparece "Salvar clipe editado"
function edDirty() {
  const inf = ED.info;
  const d = (inf && inf.dur) || 0;
  const trimmed = !!d && (ED.a > 0.05 || ED.b < d - 0.05);
  const tracks = !!inf && inf.tracks.length > 0 && ED.on.size < inf.tracks.length;
  $("#pl-edit").hidden = $("#ed-export").hidden = !(trimmed || tracks);
  $("#ed-reset").hidden = !trimmed;
  $("#player").classList.toggle("editing", trimmed || tracks);
}

function edDraw() {
  const inf = ED.info;
  if (!inf) return;
  const d = inf.dur || 1, v = edV();
  const pa = (ED.a / d) * 100, pb = (ED.b / d) * 100;
  Object.assign($("#ed-sel").style, { left: pa + "%", width: pb - pa + "%" });
  $("#ed-dim-l").style.width = pa + "%";
  $("#ed-dim-r").style.width = 100 - pb + "%";
  $("#ed-head").style.left = (v.currentTime / d) * 100 + "%";
  $("#ed-time").textContent = `${fmtT(v.currentTime)} / ${fmtT(inf.dur || 0)}`;
  const len = `${(ED.b - ED.a).toFixed(1).replace(".", ",")} s`;
  $("#ed-range").innerHTML = $("#ed-reset").hidden
    ? `Para cortar, arraste as bordas vermelhas da linha do tempo · <b>${len}</b>`
    : `Trecho: <b>${fmtT(ED.a)}</b> até <b>${fmtT(ED.b)}</b> · <b>${len}</b>`;
  $("#ed-play").classList.toggle("on", !v.paused);
  $("#pl-big").hidden = !v.paused;
}

// régua de tempo: marcas que nunca ficam apertadas, seja qual for o zoom
function edRuler() {
  const box = $("#ed-ruler"), d = ED.info && ED.info.dur;
  box.innerHTML = "";
  if (!d) return;
  const pps = ($("#ed-tlin").clientWidth || 800) / d;
  const step = [0.5, 1, 2, 5, 10, 15, 30, 60, 120].find((s) => s * pps >= 64) || 120;
  const minor = step / 5;
  const lab = (t) => { const m = Math.floor(t / 60), s = t - m * 60;
    return `${m}:${(step < 1 ? s.toFixed(1) : Math.round(s).toString()).padStart(step < 1 ? 4 : 2, "0")}`; };
  let html = "";
  for (let k = 0; k * minor <= d + 1e-6; k++) {
    const t = k * minor, major = k % 5 === 0;
    html += `<i class="${major ? "M" : ""}" style="left:${(t / d) * 100}%">${major ? `<span>${lab(t)}</span>` : ""}</i>`;
  }
  box.innerHTML = html;
}
const ZOOMS = [1, 2, 4, 8, 16];
function edZoom(z) {
  ED.zoom = Math.max(1, Math.min(16, z));
  $("#ed-tlin").style.width = ED.zoom * 100 + "%";
  $("#ed-zout").disabled = ED.zoom <= 1;
  $("#ed-zin").disabled = ED.zoom >= 16;
  edRuler();
  edFollow(true);
}
function edFollow(center) {
  const inf = ED.info, sc = $("#ed-scroll");
  if (!inf || !inf.dur || ED.zoom <= 1) return;
  const x = (edV().currentTime / inf.dur) * $("#ed-tlin").clientWidth;
  if (center) sc.scrollLeft = x - sc.clientWidth / 2;
  else if (x < sc.scrollLeft + 20 || x > sc.scrollLeft + sc.clientWidth - 40) sc.scrollLeft = x - sc.clientWidth * 0.15;
}

function edSeek(t) {
  if (!ED.info) return;
  const v = edV();
  v.currentTime = Math.max(0, Math.min(ED.info.dur || v.duration || 0, t));
  if (edHasAudio()) edA().currentTime = v.currentTime;
  edDraw();
}
function edToggle() {
  const v = edV(), a = edA();
  if (!ED.info) return;
  if (v.paused) {
    if (v.currentTime < ED.a || v.currentTime >= ED.b - 0.05) edSeek(ED.a);
    v.play().catch(() => {});
    if (edHasAudio()) { a.currentTime = v.currentTime; a.play().catch(() => {}); }
  } else {
    v.pause(); a.pause();
  }
  edDraw();
}

const edTimeAt = (e) => {
  const r = $("#ed-tlin").getBoundingClientRect();
  return Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)) * (ED.info.dur || 0);
};
const MIN_LEN = 0.5;
$("#ed-tlin").addEventListener("pointerdown", (e) => {
  if (!ED.info || !ED.info.dur) return;
  const h = e.target.dataset && e.target.dataset.h;
  ED.drag = h || "seek";
  $("#ed-tlin").setPointerCapture(e.pointerId);
  if (!h) edSeek(edTimeAt(e));
});
$("#ed-tlin").addEventListener("pointermove", (e) => {
  if (!ED.drag || !ED.info) return;
  const t = edTimeAt(e);
  if (ED.drag === "in") { ED.a = Math.min(t, ED.b - MIN_LEN); edSeek(ED.a); edDirty(); }
  else if (ED.drag === "out") { ED.b = Math.max(t, ED.a + MIN_LEN); edSeek(ED.b); edDirty(); }
  else edSeek(t);
  edDraw();
});
$("#ed-tlin").addEventListener("pointerup", () => (ED.drag = null));
$("#ed-scroll").addEventListener("wheel", (e) => {
  if (!e.ctrlKey) return;                            // Ctrl + rodinha: zoom na linha do tempo
  e.preventDefault();
  const i = ZOOMS.indexOf(ED.zoom);
  edZoom(ZOOMS[Math.max(0, Math.min(ZOOMS.length - 1, i + (e.deltaY < 0 ? 1 : -1)))]);
}, { passive: false });
$("#ed-zin").addEventListener("click", () => edZoom(ZOOMS[Math.min(ZOOMS.length - 1, ZOOMS.indexOf(ED.zoom) + 1)]));
$("#ed-zout").addEventListener("click", () => edZoom(ZOOMS[Math.max(0, ZOOMS.indexOf(ED.zoom) - 1)]));
window.addEventListener("resize", () => { if (!$("#player").hidden) edRuler(); });

$("#ed-play").addEventListener("click", edToggle);
$("#pl-big").addEventListener("click", edToggle);
$("#player-video").addEventListener("click", edToggle);
$("#ed-back").addEventListener("click", () => edSeek(edV().currentTime - 5));
$("#ed-fwd").addEventListener("click", () => edSeek(edV().currentTime + 5));
$("#ed-mute").addEventListener("click", () => { ED.muted = !ED.muted; if (!ED.muted && ED.vol === 0) ED.vol = 1; edApplyVol(); });
$("#ed-vol").addEventListener("input", (e) => { ED.vol = Number(e.target.value); ED.muted = false; edApplyVol(); });
$("#ed-set-in").addEventListener("click", () => { ED.a = Math.min(edV().currentTime, ED.b - MIN_LEN); edDirty(); edDraw(); });
$("#ed-set-out").addEventListener("click", () => { ED.b = Math.max(edV().currentTime, ED.a + MIN_LEN); edDirty(); edDraw(); });
$("#ed-reset").addEventListener("click", () => { if (ED.info) { ED.a = 0; ED.b = ED.info.dur; edDirty(); edDraw(); } });
$("#pl-prev").addEventListener("click", () => plStep(-1));
$("#pl-next").addEventListener("click", () => plStep(1));
edV().addEventListener("timeupdate", () => {
  const v = edV(), a = edA();
  if (!ED.info) return;
  if (!v.paused && v.currentTime >= ED.b - 0.02 && !$("#ed-reset").hidden) { v.pause(); a.pause(); edSeek(ED.b); }
  if (!v.paused && edHasAudio() && Math.abs(a.currentTime - v.currentTime) > 0.08) a.currentTime = v.currentTime;
  if (!v.paused) edFollow(false);
  edDraw();
});
edV().addEventListener("pause", () => { edA().pause(); edDraw(); });
edV().addEventListener("play", edDraw);
edV().addEventListener("loadedmetadata", () => {
  // clipe sem duração no índice: usa a do próprio vídeo
  if (ED.info && !ED.info.dur && isFinite(edV().duration)) { ED.info.dur = ED.b = edV().duration; edRuler(); edDraw(); }
});
edV().addEventListener("error", () => {
  if (playing && edV().getAttribute("src")) toast("Não deu para tocar aqui. Use \"Abrir fora\" (botão ↗ embaixo, à direita).");
});

async function clipAct(c, act, btn) {
  let arg = null;
  if (act === "delete" && await ask(`Apagar "${c.title}"?`, "O clipe vai para a Lixeira do Windows (dá para recuperar de lá)." +
    (c.link ? " O link dele para de funcionar na hora." : ""),
    [{ label: "Cancelar", value: "" }, { label: "Apagar", value: "del", cls: "danger-solid" }]) !== "del") return;
  if (btn) btn.disabled = true;
  try {
    if (act === "delete") pvFree();
    await api().clip_action(c.name, act, arg);
    if (act === "delete") { closePlayer(); toast("Clipe enviado para a Lixeira" + (c.link ? " · link apagado" : "")); }
    if (act !== "reveal") await loadLibrary();
  } catch (err) {
    toast(errText(err));
  } finally {
    if (btn) btn.disabled = false;
  }
}

// renomear: o arquivo muda de nome, então o vídeo solta o arquivo antes e volta a tocar do mesmo ponto
$("#player-name").addEventListener("keydown", (e) => {
  if (e.key === "Enter") e.target.blur();
  if (e.key === "Escape") { e.target.value = playing ? playing.title : ""; e.target.blur(); }
});
$("#player-name").addEventListener("change", async (e) => {
  const c = playing, t = e.target.value.trim();
  if (!c || !t || t === c.title) { e.target.value = c ? c.title : ""; return; }
  if (ED.busy) { e.target.value = c.title; return toast("Espere terminar de salvar o clipe editado."); }
  const v = edV(), at = v.currentTime, was = !v.paused;
  v.pause(); edA().pause();
  v.removeAttribute("src"); v.load();
  let nn = null;
  try {
    pvFree();
    nn = await api().clip_action(c.name, "rename", t);
    toast("Nome trocado");
  } catch (err) {
    toast(errText(err));
  }
  await loadLibrary();
  const n = LIB.list.find((x) => x.name === (nn || c.name)) || c;
  playing = n;
  if (ED.info) { ED.info.name = n.name; ED.info.title = n.title; ED.prevKey = ""; }
  paintPlayer(n);
  e.target.value = n.title;
  v.src = n.url;
  v.addEventListener("loadedmetadata", () => { v.currentTime = at; if (was) v.play().catch(() => {}); }, { once: true });
  edPreview();
});

$("#player-close").addEventListener("click", closePlayer);
$("#player-discord").addEventListener("click", (e) => { if (playing) copyForDiscord(playing, e.currentTarget); });
$("#player-share").addEventListener("click", (e) => { if (playing) shareClip(playing, e.currentTarget); });
$("#player-unshare").addEventListener("click", (e) => { if (playing) unshareClip(playing, e.currentTarget); });
$("#player-reveal").addEventListener("click", (e) => { if (playing) clipAct(playing, "reveal", e.currentTarget); });
$("#player-delete").addEventListener("click", (e) => { if (playing) clipAct(playing, "delete", e.currentTarget); });
$("#player-ext").addEventListener("click", () => {
  const c = playing;
  if (!c || !closePlayer()) return;
  api().clip_action(c.name, "open").catch((e) => toast(errText(e)));
});

$("#ed-export").addEventListener("click", async () => {
  if (!ED.info || ED.busy) return;
  const v = edV(), a = edA();
  v.pause(); a.pause();
  ED.busy = true;
  const orig = playing;
  const btn = $("#ed-export");
  btn.disabled = true;
  btn.textContent = "Salvando…";
  const bar = $("#ed-prog");
  bar.hidden = false;
  $("i", bar).style.width = "0%";
  const timer = setInterval(async () => {
    try { const p = await api().edit_progress(); $("i", bar).style.width = p.pct + "%"; } catch (e) { /* ignora */ }
  }, 300);
  let out = null;
  try {
    out = await api().edit_export(ED.info.name, ED.a, ED.b, [...ED.on], $("#ed-title").value);
    $("i", bar).style.width = "100%";
  } catch (e) {
    toast(errText(e));
  } finally {
    clearInterval(timer);
    ED.busy = false;
    bar.hidden = true;
    btn.disabled = false;
    btn.textContent = "Salvar clipe editado";
  }
  if (!out) return;
  await loadLibrary();
  const fresh = LIB.list.find((x) => x.name === out);
  if (fresh) openPlayer(fresh);            // a tela passa a mostrar o clipe cortado
  if (!orig) return;
  const what = await ask("Clipe editado salvo",
    `"${fresh ? fresh.title : out}" está aberto agora. O que fazer com o original, "${orig.title}"?`,
    [{ label: "Manter o original", value: "keep" }, { label: "Apagar o original", value: "delete", cls: "danger-solid" }]);
  if (what !== "delete") return toast("Clipe editado salvo. O original continua na biblioteca");
  try {
    pvFree();
    await api().clip_action(orig.name, "delete");
    toast("Original enviado para a Lixeira (dá para recuperar de lá)");
  } catch (e) {
    toast(errText(e));
  }
  await loadLibrary();
});

document.addEventListener("keydown", (e) => {
  if ($("#player").hidden) {
    if (e.key === "Escape" && openId && !hkActive) setOpen(null);
    return;
  }
  if (!$("#dlg").hidden) return;                  // pergunta aberta: as teclas são dela
  if (e.target.matches && e.target.matches("input[type=text], input[type=search], textarea, select")) return;
  const k = e.key.toLowerCase();
  if (e.key === "Escape") closePlayer();
  else if (e.key === " ") { e.preventDefault(); edToggle(); }
  else if (k === "i") $("#ed-set-in").click();
  else if (k === "o") $("#ed-set-out").click();
  else if (k === "m") $("#ed-mute").click();
  else if (e.target.type === "range") return;
  else if (e.key === "ArrowLeft") { e.preventDefault(); edSeek(edV().currentTime - (e.shiftKey ? 1 / 30 : 5)); }
  else if (e.key === "ArrowRight") { e.preventDefault(); edSeek(edV().currentTime + (e.shiftKey ? 1 / 30 : 5)); }
});

// ------------------------------------------------------------ links (ligar/desligar em Ajustes)
let SHARE = { on: false, terms: "", days: 7, agreed: false };
async function loadShare() {
  try {
    applyShare(await api().share_info());
  } catch (e) { /* sem servidor: nada */ }
}
function relabelShare(c) {
  for (const x of LIB.list) if (x.name === c.name) { x.link = c.link; x.link_expires = c.link_expires; }
  if (playing && playing.name === c.name) { playing.link = c.link; playing.link_expires = c.link_expires; paintShare(playing); }
  if (LIB.loaded) renderLibrary();
}
async function unshareClip(c, btn) {
  if (!c.link) return;
  if (!confirm(`Apagar o link de "${c.title}"?\n\nO vídeo sai da internet agora e quem abrir o link vai ver "não encontrado". O clipe no seu PC continua.`)) return;
  btn.disabled = true;
  try {
    await api().clip_unshare(c.name);
    c.link = null;
    c.link_expires = null;
    relabelShare(c);
    toast("Link apagado. O vídeo não está mais na internet");
  } catch (e) {
    toast(errText(e));
  } finally {
    btn.disabled = false;
  }
}
function applyShare(s) {
  const before = SHARE.on;
  SHARE = s;
  $("#share-on").checked = s.on;
  $("#share-opts").hidden = !s.on;
  $("#share-days").value = String(s.days);
  $("#player-share").hidden = !s.on;
  if (playing) paintShare(playing);
  if (before !== s.on && LIB.loaded) renderLibrary();
}
$("#share-on").addEventListener("change", async (e) => {
  try { applyShare(await api().share_set("on", e.target.checked)); } catch (err) { toast(errText(err)); }
});
$("#share-days").addEventListener("change", async (e) => {
  try { applyShare(await api().share_set("days", Number(e.target.value))); } catch (err) { toast(errText(err)); }
});
$("#share-terms").addEventListener("click", (e) => {
  e.preventDefault();
  if (SHARE.terms) api().open_url(SHARE.terms);
});

let shareBusy = false;
async function shareClip(c, btn) {
  if (shareBusy || discordBusy) return toast("Espere a cópia que está sendo preparada terminar");
  if (!SHARE.agreed) {
    const ok = confirm(
      "Compartilhar por link\n\n" +
      `Uma cópia leve do clipe (até 20 MB) vai para o servidor de links, e quem tiver o link pode assistir por ${SHARE.days === 1 ? "1 dia" : SHARE.days + " dias"}. ` +
      "Depois disso o vídeo é apagado sozinho.\n\n" +
      "É proibido compartilhar: conteúdo ilegal, nudez ou conteúdo sexual, violência real, ódio ou assédio, " +
      "e o que não é seu. Qualquer pessoa pode denunciar um clipe, e o que quebrar as regras é apagado.\n\n" +
      `Termos completos: ${SHARE.terms}\n\nConcordo com os termos e quero compartilhar?`);
    if (!ok) return;
    applyShare(await api().share_set("agreed", true));
  }
  if (c.link) {                                 // já está no ar: só copia de novo, não manda outra vez
    try {
      const r = await api().clip_share(c.name);
      toast(`Link copiado! Cole no Discord (Ctrl+V) · ${fmtLeft(r.expires)}`);
    } catch (e) { toast(errText(e)); }
    return;
  }
  shareBusy = true;
  btn.disabled = true;
  btn.textContent = "Preparando…";
  const timer = setInterval(async () => {
    try {
      const p = await api().share_progress();
      if (p.busy) btn.textContent = `${p.stage} ${Math.round(p.pct)}%`;
    } catch (e) { /* ignora */ }
  }, 400);
  try {
    const r = await api().clip_share(c.name);
    c.link = r.url;
    c.link_expires = r.expires;
    toast(`Link copiado! Cole no Discord (Ctrl+V) · ${fmtLeft(r.expires)}`);
  } catch (e) {
    toast(errText(e));
  } finally {
    clearInterval(timer);
    btn.disabled = false;
    shareBusy = false;
    relabelShare(c);    // o botão vira "Copiar link" e o cartão ganha "Link no ar"
  }
}
function fmtLeft(t) {
  if (!t) return "";
  const h = Math.max(0, (t - Date.now() / 1000) / 3600);
  return h < 24 ? `some em ${Math.max(1, Math.round(h))} h` : `some em ${Math.round(h / 24)} ${Math.round(h / 24) === 1 ? "dia" : "dias"}`;
}

// Cópia leve (até 20 MB) que vai para a área de transferência como arquivo. Nada sai do PC aqui.
let discordBusy = false;
async function copyForDiscord(c, btn) {
  if (discordBusy) return toast("Já tem uma cópia sendo preparada; espere terminar");
  discordBusy = true;
  const label = btn.innerHTML;             // o botão pode ter ícone: volta igualzinho no fim
  btn.disabled = true;
  btn.textContent = "Preparando…";
  const timer = setInterval(async () => {
    try {
      const p = await api().share_progress();
      if (p.busy) btn.textContent = `Preparando ${Math.round(p.pct)}%`;
    } catch (e) { /* ignora */ }
  }, 400);
  try {
    const r = await api().clip_discord(c.name);
    toast(`Copiado! No Discord ou no WhatsApp, é só Ctrl+V · ${fmtSize(r.size)} · ${r.h}p${r.fps}`);
  } catch (e) {
    toast(errText(e));
  } finally {
    clearInterval(timer);
    btn.innerHTML = label;
    btn.disabled = false;
    discordBusy = false;
  }
}
// ------------------------------------------------------------ barra do topo: o jogo de agora e os atalhos
const NOW = { on: false, level: "off", status: "", game: { exe: "", name: "", icon: "" }, rec: 0, asked: "" };
const keysHtml = (t) => t.split(" + ").map((k) => `<kbd>${k.replace(/[<&]/g, "")}</kbd>`).join("");
function fmtClock(s) { s = Math.floor(s); const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
  return (h ? h + ":" + String(m).padStart(2, "0") : m) + ":" + String(s % 60).padStart(2, "0"); }

function paintNow() {
  const pill = $("#rec"), sub = $("#now-sub"), text = $("#rec-text"), ico = $("#now-icon");
  const g = NOW.game;
  ico.hidden = !(NOW.on && g.icon);
  if (g.icon) ico.src = g.icon;
  $("#now-art").style.setProperty("--art", NOW.on && g.icon ? `url("${g.icon}")` : "none");
  pill.classList.toggle("has-game", NOW.on && !!g.name);
  if (!NOW.on) return;
  const busy = !/^Gravando|^Gravação longa rodando|^Salvo às/.test(NOW.status);
  if (NOW.rec > 0) { sub.textContent = "Gravando agora"; pill.className = "now rec-long" + (g.name ? " has-game" : ""); }
  else { sub.textContent = "Clipando agora"; pill.className = "now " + (NOW.level === "warn" ? "warn" : "on") + (g.name ? " has-game" : ""); }
  text.textContent = busy ? NOW.status : g.name || "Tela inteira";
  text.title = NOW.status;
  const long = $("#rec-long");
  long.classList.toggle("on", NOW.rec > 0);
  long.disabled = NOW.rec < 0;
  $("#hk-rec-lbl").textContent = NOW.rec > 0 ? `● ${fmtClock(NOW.rec)} · terminar` : NOW.rec < 0 ? "Salvando…" : "Gravação longa";
}

function renderRec(st) {
  const m = st.modules.find((x) => x.id === "clips");
  const pill = $("#rec"), text = $("#rec-text");
  $("#rec-on").hidden = true;
  $("#hk-chips").hidden = true;
  $("#now-sub").textContent = "Clipes";
  $("#rec-meter").hidden = true;                    // desligado ou com erro: sem barra do replay
  $("#rec-fill").style.width = "0%";
  $("#lib-empty-on").hidden = !(m && m.ready && !m.running);
  NOW.on = false;
  if (!m || !m.ready) { pill.className = "now off"; text.textContent = "Clipes não disponível"; return paintNow(); }
  const f = (k) => (m.settings || []).find((x) => x.key === k);
  const hk = f("hotkey"), rhk = f("rec_hotkey"), dur = (m.settings || []).find((x) => x.type === "duration");
  if (!m.running) {
    pill.className = "now " + (m.level === "error" ? "error" : "off");
    text.textContent = m.level === "error" ? m.status : "Gravação desligada";
    $("#rec-on").hidden = false;
    NOW.rec = 0;
    return paintNow();
  }
  NOW.on = true;
  NOW.level = m.level;
  NOW.status = m.status;
  $("#hk-chips").hidden = false;
  $("#hk-clip").innerHTML = hk ? keysHtml(hk.text) : "";
  $("#hk-clip-lbl").textContent = dur ? `Clipe ${secsLabel(dur.value)}` : "Clipe";
  $("#hk-rec").innerHTML = rhk ? keysHtml(rhk.text) : "";
  $("#lib-empty-how").innerHTML = hk
    ? `Durante o jogo, aperte <b>${hk.text.replace(/[<&]/g, "")}</b>: os últimos minutos viram um clipe e ele aparece aqui.`
    : $("#lib-empty-how").innerHTML;
  paintNow();
}

// a cada instante (com a janela aberta): o jogo de agora e o relógio da gravação longa
function liveNow(d) {
  NOW.rec = d.rec || 0;
  const f = Arena.fill(d.buf, d.secs);
  $("#rec-meter").hidden = !f.label;
  $("#rec-fill").style.width = f.pct + "%";
  $("#rec-time").textContent = f.label;
  const exe = d.game || "";
  if (exe !== NOW.game.exe && exe !== NOW.asked) {
    NOW.asked = exe;
    if (!exe) NOW.game = { exe: "", name: "", icon: "" };
    else api().game_info(exe).then((g) => {
      if (NOW.asked !== exe) return;
      NOW.game = g;
      const had = GAMEICON[g.name];
      if (g.name && g.icon) GAMEICON[g.name] = g.icon;
      if (!had && g.icon && LIB.loaded) renderLibrary();
      paintNow();
    }).catch(() => {});
  }
  paintNow();
}

// clicar na pílula do replay (gravando) salva o clipe na hora, igual ao atalho
$("#rec").addEventListener("click", () => { if (NOW.on && NOW.rec >= 0 && !$("#rec-save").disabled) $("#rec-save").click(); });
$("#rec-save").addEventListener("click", async (e) => {
  const b = e.currentTarget;
  b.disabled = true;
  try { render(await api().set_module_setting("clips", "save_now", true)); } catch (err) { toast(errText(err)); }
  finally { b.disabled = false; }
});
$("#rec-long").addEventListener("click", async (e) => {
  const b = e.currentTarget;
  b.disabled = true;
  try { render(await api().set_module_setting("clips", "rec_toggle", true)); } catch (err) { toast(errText(err)); }
  finally { b.disabled = NOW.rec < 0; }
});
$("#rec-on").addEventListener("click", async (e) => {
  const b = e.currentTarget;
  b.disabled = true;
  try {
    const st = await api().set_module("clips", true);
    render(st);
    const m = st.modules.find((x) => x.id === "clips");
    if (m && m.level === "error") toast(`Clipes: ${m.status}`);
  } catch (err) { toast(errText(err)); }
  finally { b.disabled = false; }
});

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
$("#lib-search").addEventListener("keydown", (e) => { if (e.key === "Escape") { e.target.value = ""; LIB.q = ""; renderLibrary(); } });
$("#btn-quit").addEventListener("click", () => api().quit());

// ------------------------------------------------------------ estado
function render(st) {
  if (!st) return;
  $("#ver").textContent = "v" + st.version + (st.dev ? " · dev" : "");
  renderModules(st.modules, st.categories);
  $("#set-startup").checked = st.app.startup;
  $("#set-open").checked = st.app.open_on_start;
  $("#data-path").textContent = st.paths.data;
  renderRec(st);
  if (st.library && LIB.loaded && st.library.rev !== LIB.rev) loadLibrary(true);   // clipe novo/apagado
  if (st.update && (st.update.status !== UPD.status || st.update.version !== UPD.version)) loadUpdate();
}

// ------------------------------------------------------------ atualização
let UPD = { status: "idle" };
let updTimer = null;
function fmtWhen(t) {
  if (!t) return "";
  const m = Math.round((Date.now() / 1000 - t) / 60);
  return m < 1 ? "agora há pouco" : m < 60 ? `há ${m} min` : `há ${Math.round(m / 60)} h`;
}
function applyUpdate(u) {
  UPD = u;
  const box = $("#upd");
  const busy = u.status === "downloading" || u.status === "installing";
  box.hidden = !(u.status === "available" || busy || (u.status === "error" && u.version && u.url));
  $("#upd-title").textContent = `Versão ${u.version} disponível`;
  $("#upd-sub").textContent = u.status === "downloading" ? `Baixando ${Math.round(u.pct || 0)}%…`
    : u.status === "installing" ? "Instalando… o Katana fecha e abre de novo sozinho"
    : u.status === "error" ? `Não deu: ${u.error}` : `Você está na v${u.current || ""}`;
  $("#upd-go").disabled = busy;
  $("#upd-go").textContent = u.status === "error" ? "Tentar de novo" : busy ? "Aguarde…" : "Atualizar";
  if ("auto" in u) $("#upd-auto").checked = u.auto;
  const st = $("#upd-status");
  if (!u.enabled) st.textContent = "Rodando do código-fonte: atualize pelo Git.";
  else if (u.status === "checking") st.textContent = "Procurando…";
  else if (u.status === "uptodate") st.textContent = `Você está na versão mais nova (v${u.current}) · conferido ${fmtWhen(u.checked)}.`;
  else if (u.status === "available" || busy) st.textContent = `Versão ${u.version} disponível. Use o botão Atualizar no aviso verde lá em cima.`;
  else if (u.status === "error") st.textContent = `Não deu para procurar: ${u.error}.`;
  $("#upd-check").disabled = !u.enabled || busy || u.status === "checking";
  if (busy && !updTimer) updTimer = setInterval(async () => applyUpdate(await api().update_state()), 500);
  if (!busy && updTimer) { clearInterval(updTimer); updTimer = null; }
}
$("#upd-go").addEventListener("click", async () => {
  if (!confirm(`Atualizar o Katana para a v${UPD.version}?\n\nEle baixa o instalador oficial do GitHub, confere o arquivo, fecha, instala e abre de novo sozinho. Suas configurações, replays e clipes ficam.`)) return;
  applyUpdate(await api().update_install());
  applyUpdate({ ...UPD, status: UPD.status === "available" ? "downloading" : UPD.status });
});
$("#upd-notes").addEventListener("click", (e) => { e.preventDefault(); if (UPD.url) api().open_url(UPD.url); });
$("#upd-check").addEventListener("click", async () => {
  applyUpdate({ ...UPD, status: "checking" });
  applyUpdate(await api().update_check());
});
$("#upd-auto").addEventListener("change", async (e) => applyUpdate(await api().update_auto(e.target.checked)));
async function loadUpdate() { try { applyUpdate(await api().update_state()); } catch (e) { /* ignora */ } }

window.katana = { render, live };

// sem menu de contexto nem atalhos do navegador (é um app, não um site)
document.addEventListener("contextmenu", (e) => e.preventDefault());
document.addEventListener("keydown", (e) => {
  if ((e.ctrlKey && ["r", "p", "f", "u"].includes(e.key.toLowerCase())) || e.key === "F5") e.preventDefault();
});

window.addEventListener("pywebviewready", async () => {
  if (await api().page_ready()) return location.reload();   // 1ª vez: liga o player dos clipes e recarrega
  const st = await api().get_state();
  PV.visible = !!st.app.visible;                 // abriu escondido (início com o Windows): nada toca nem é anunciado
  render(st);
  loadUpdate();
  await loadShare();
  loadLibrary();
});
