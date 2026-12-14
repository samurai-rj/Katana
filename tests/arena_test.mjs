// Contas da interface Arena (ui/arena.js): enchimento do replay, cor de destaque e clipe em destaque.
//   node tests/arena_test.mjs
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const Arena = require("../ui/arena.js");

let bad = 0;
function check(name, ok, detail = "") {
  console.log(`${ok ? "OK     " : "FALHOU "} ${name}${!ok && detail !== "" ? "  ->  " + JSON.stringify(detail) : ""}`);
  if (!ok) bad++;
}

const px = (rgba, n = 576) => { const a = new Uint8ClampedArray(n * 4); for (let i = 0; i < n; i++) a.set(rgba, i * 4); return a; };
const lum = (hex) => {
  const c = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
  return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
};
const contrast = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };

let f = Arena.fill(12, 30);
check("replay: 12 de 30 s = 40% e '0:12 / 0:30'", f.pct === 40 && f.label === "0:12 / 0:30", f);
f = Arena.fill(45, 30);
check("replay: passou do total fica em 100% e '0:30 / 0:30'", f.pct === 100 && f.label === "0:30 / 0:30", f);
f = Arena.fill(5, 0);
check("replay: sem tamanho (0 s) não estoura", f.pct === 0 && f.label === "", f);
f = Arena.fill(NaN, 30);
check("replay: valor inválido vira 0%", f.pct === 0, f);
f = Arena.fill(90, 120);
check("replay: minutos no rótulo ('1:30 / 2:00')", f.label === "1:30 / 2:00", f);

const pink = Arena.accentFromPixels(px([200, 30, 120, 255]));
check("cor: clipe colorido vira cor legível", typeof pink === "string" && /^#[0-9a-f]{6}$/.test(pink) && contrast(pink, "#0b0c0e") >= 4.5,
  [pink, pink && contrast(pink, "#0b0c0e")]);
check("cor: clipe escuro não serve (volta ao vermelho)", Arena.accentFromPixels(px([20, 20, 22, 255])) === null);
check("cor: clipe cinza não serve", Arena.accentFromPixels(px([128, 128, 128, 255])) === null);
check("cor: clipe quase branco não serve", Arena.accentFromPixels(px([250, 250, 250, 255])) === null);
const navy = Arena.accentFromPixels(px([20, 30, 140, 255]));
check("cor: azul escuro é clareado até ficar legível", typeof navy === "string" && contrast(navy, "#0b0c0e") >= 4.5,
  [navy, navy && contrast(navy, "#0b0c0e")]);
check("cor padrão é o vermelho do Katana", Arena.DEFAULT_ACCENT === "#e5322d");

check("destaque: lista vazia não tem destaque", Arena.hero([]) === null);
check("destaque: é o clipe mais novo", (Arena.hero([{ mtime: 1 }, { mtime: 3 }, { mtime: 2 }]) || {}).mtime === 3);

console.log(bad ? `\n${bad} falha(s)` : "\nTudo OK");
process.exit(bad ? 1 : 0);
