// Contas da interface "Arena" (sem mexer na tela): o replay ao vivo, a cor de destaque e o clipe em destaque.
// Roda na janela (window.Arena) e no Node (tests/arena_test.mjs).
(function (g) {
  const DEFAULT_ACCENT = "#e5322d";
  const BG = [11, 12, 14];                       // #0b0c0e, o fundo do app
  const MIN_CONTRAST = 4.5;

  const clock = (s) => { s = Math.max(0, Math.floor(s)); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; };

  // quanto do replay já está guardado: buf = segundos gravados, secs = tamanho do replay
  function fill(buf, secs) {
    if (!(secs > 0)) return { pct: 0, label: "" };
    const b = Number.isFinite(buf) ? Math.min(Math.max(buf, 0), secs) : 0;
    return { pct: Math.round((b / secs) * 1000) / 10, label: `${clock(b)} / ${clock(secs)}` };
  }

  function rgb2hsl(r, gr, b) {
    r /= 255; gr /= 255; b /= 255;
    const mx = Math.max(r, gr, b), mn = Math.min(r, gr, b), l = (mx + mn) / 2;
    if (mx === mn) return [0, 0, l];
    const d = mx - mn, s = l > 0.5 ? d / (2 - mx - mn) : d / (mx + mn);
    const h = mx === r ? (gr - b) / d + (gr < b ? 6 : 0) : mx === gr ? (b - r) / d + 2 : (r - gr) / d + 4;
    return [h / 6, s, l];
  }
  function hsl2rgb(h, s, l) {
    if (!s) return [l, l, l].map((v) => Math.round(v * 255));
    const q = l < 0.5 ? l * (1 + s) : l + s - l * s, p = 2 * l - q;
    const t = (x) => { x = (x + 1) % 1; return x < 1 / 6 ? p + (q - p) * 6 * x : x < 0.5 ? q : x < 2 / 3 ? p + (q - p) * (2 / 3 - x) * 6 : p; };
    return [t(h + 1 / 3), t(h), t(h - 1 / 3)].map((v) => Math.round(v * 255));
  }
  const lin = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; };
  const lum = ([r, gr, b]) => 0.2126 * lin(r) + 0.7152 * lin(gr) + 0.0722 * lin(b);
  const contrast = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
  const hex = (c) => "#" + c.map((v) => v.toString(16).padStart(2, "0")).join("");

  // pixels RGBA → cor viva e legível sobre o fundo, ou null (escuro, claro ou cinza demais)
  function accentFromPixels(data) {
    let n = 0, used = 0, r = 0, gr = 0, b = 0;
    for (let i = 0; i + 3 < data.length; i += 4) {
      if (data[i + 3] < 128) continue;
      n++;
      const [, s, l] = rgb2hsl(data[i], data[i + 1], data[i + 2]);
      if (s < 0.35 || l < 0.2 || l > 0.8) continue;
      used++; r += data[i]; gr += data[i + 1]; b += data[i + 2];
    }
    if (!n || used / n < 0.08) return null;
    let [h, s, l] = rgb2hsl(r / used, gr / used, b / used);
    let c = hsl2rgb(h, s, l);
    while (contrast(c, BG) < MIN_CONTRAST && l < 0.95) { l = Math.min(0.95, l + 0.04); c = hsl2rgb(h, s, l); }
    return contrast(c, BG) >= MIN_CONTRAST ? hex(c) : null;
  }

  // desenha a imagem num quadradinho 24×24 e tira a cor dali
  function accentFromImage(src) {
    return new Promise((done) => {
      if (!src || typeof Image === "undefined") return done(null);
      const im = new Image();
      im.onload = () => {
        try {
          const cv = document.createElement("canvas");
          cv.width = cv.height = 24;
          const cx = cv.getContext("2d", { willReadFrequently: true });
          cx.drawImage(im, 0, 0, 24, 24);
          done(accentFromPixels(cx.getImageData(0, 0, 24, 24).data));
        } catch (e) { done(null); }
      };
      im.onerror = () => done(null);
      im.src = src;
    });
  }

  const hero = (list) => (list && list.length ? list.reduce((a, c) => (c.mtime > a.mtime ? c : a)) : null);

  const A = { DEFAULT_ACCENT, fill, accentFromPixels, accentFromImage, hero };
  g.Arena = A;
  if (typeof module !== "undefined" && module.exports) module.exports = A;
})(globalThis);
