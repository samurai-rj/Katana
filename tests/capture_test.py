"""O que os Clipes gravam: monitores, "só o jogo" e "uma janela" (core/capture.py + VideoRing).

Abre uma janela de TESTE (ffplay com imagem gerada, sem som, 640x360) e confere:
- os monitores do Windows batem com os números do ddagrab (cada um abre com o tamanho certo);
- a janela de teste é achada e gravada pelo gfxcapture, no tamanho do monitor (não no da janela);
- fechar a janela: a captura volta para o monitor, a resolução não muda e o replay junta as duas partes;
- minimizada conta como fechada.
Os pedaços gravados ficam numa pasta temporária e são apagados no fim; ninguém olha a imagem (só números).

    .venv\\Scripts\\python.exe tests\\capture_test.py
"""
from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="katana-capture-"))
os.environ["KATANA_CLIPBUF"] = str(TMP / "clipbuf")
os.environ["KATANA_DATA"] = str(TMP / "data")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from katana.core import capture, paths  # noqa: E402
from katana.modules.clips.recorder import VideoRing  # noqa: E402

ok = True
TITLE = "katana-teste-captura"


def check(name, cond, detail=""):
    global ok
    ok &= bool(cond)
    print(("  ok  " if cond else "FALHOU"), name, ("— " + str(detail)) if detail else "", flush=True)


def probe(src: str) -> str:
    r = subprocess.run([str(paths.FFMPEG), "-hide_banner", "-f", "lavfi", "-i", src, "-frames:v", "3", "-f", "null", "-"],
                       capture_output=True, text=True, timeout=30, creationflags=subprocess.CREATE_NO_WINDOW)
    import re
    m = re.search(r"Video: .*?, (\d{2,5}x\d{2,5})", r.stderr)
    return m.group(1) if m else "erro: " + r.stderr.strip()[-150:]


def wait_segs(v: VideoRing, run: int, n: int, timeout: float = 15) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        if sum(1 for s in v.segs if s.run == run) >= n:
            return True
        time.sleep(0.2)
    return False


player = None
v = VideoRing()
try:
    mons = capture.monitors()
    check("achou os monitores", mons, [capture.monitor_label(m) for m in mons])
    check("o principal vem primeiro", mons and mons[0].primary)
    for m in mons:
        size = probe(capture.monitor_source(m, 30))
        check(f"{capture.monitor_label(m)}: a captura abre com o tamanho dele", size == f"{m.w}x{m.h}", size)

    # ---- janela de teste
    ffplay = paths.FFMPEG.with_name("ffplay.exe")
    if not ffplay.exists():
        ffplay = ROOT / "vendor" / "ffmpeg" / "bin" / "ffplay.exe"
    player = subprocess.Popen([str(ffplay), "-hide_banner", "-loglevel", "error", "-an", "-noborder", "-x", "640", "-y", "360",
                               "-left", "60", "-top", "60", "-window_title", TITLE, "-f", "lavfi", "-i",
                               "testsrc2=size=640x360:rate=60"])
    w = None
    for _ in range(50):
        w = capture.find_window("ffplay.exe")
        if w:
            break
        time.sleep(0.1)
    check("achou a janela de teste", w is not None, w and f"{w.title} ({w.exe})")
    ws = capture.windows()
    check("a lista de janelas tem a de teste e não tem a do próprio processo nem a do Katana",
          any(x.exe == "ffplay.exe" for x in ws) and not any(x.pid == os.getpid() or x.exe.lower() == "katana.exe"
                                                             for x in ws))

    dev = mons[0].device
    t = capture.resolve("window", "ffplay.exe", "", dev, 60)
    check("modo janela: grava a janela", t and t.kind == "window", t and t.src)
    tg = capture.resolve("game", "", "ffplay.exe", dev, 60)
    check("modo jogo: grava a janela do jogo detectado", tg and tg.kind == "window")
    ts = capture.resolve("screen", "ffplay.exe", "ffplay.exe", dev, 60)
    check("modo tela inteira: ignora janelas", ts and ts.kind == "monitor")
    tn = capture.resolve("game", "", "", dev, 60)
    check("modo jogo sem jogo: grava o monitor", tn and tn.kind == "monitor")

    wm = capture.window_monitor(w.hwnd, mons)
    v.start(fps=60, quality="leve", keep_secs=30, source=t.src)
    r1 = v.run
    check("gravando a janela", wait_segs(v, r1, 3), f"{sum(1 for s in v.segs if s.run == r1)} pedaços")
    check("o vídeo da janela sai do tamanho do monitor (não 640x360)", v.run_size.get(r1) == f"{wm.w}x{wm.h}",
          v.run_size.get(r1))

    # ---- minimizar conta como fechada
    u = ctypes.WinDLL("user32")
    u.ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
    u.ShowWindow(w.hwnd, 6)                                    # SW_MINIMIZE
    time.sleep(0.5)
    tmin = capture.resolve("window", "ffplay.exe", "", dev, 60)
    check("janela minimizada: continua sendo o alvo (marcada como minimizada)",
          tmin and tmin.kind == "window" and tmin.minimized)
    u.ShowWindow(w.hwnd, 9)                                    # SW_RESTORE
    time.sleep(0.5)
    check("janela de volta: grava ela de novo", (capture.resolve("window", "ffplay.exe", "", dev, 60) or t).kind == "window")

    # ---- fechar a janela: troca para o monitor sem perder o replay
    player.kill()
    player.wait(5)
    player = None
    time.sleep(0.5)
    t2 = capture.resolve("window", "ffplay.exe", "", dev, 60)
    check("janela fechada: o alvo vira o monitor", t2 and t2.kind == "monitor", t2 and t2.label)
    v.start(fps=60, quality="leve", keep_secs=30, keep_old=True, source=t2.src)
    r2 = v.run
    check("gravando o monitor depois", wait_segs(v, r2, 3))
    check("mesma resolução antes e depois da troca", v.run_size.get(r1) == v.run_size.get(r2),
          f"{v.run_size.get(r1)} / {v.run_size.get(r2)}")
    got = v.take(time.time(), 30)
    runs = {s.run for s in got}
    check("o replay junta a parte da janela e a do monitor", {r1, r2} <= runs, f"{len(got)} pedaços, rodadas {sorted(runs)}")
    gaps = [b.t0 - a.t1 for a, b in zip(got, got[1:])]
    check("sem buraco grande na troca (< 1,5 s)", gaps and max(gaps) < 1.5, f"maior {max(gaps):.2f} s" if gaps else "")
    v.stop()

    # ---- o módulo de verdade (com a vigia): minimizar = última imagem; voltar = janela; parada = última imagem
    import threading
    from katana.core.config import Config
    from katana.modules import clips as C
    C.STALL_SECS, C.RETRY_SECS = 3.0, 6.0
    m = C.Clips(Config(), lambda: None)
    m.cfg.update(capture="window:ffplay.exe", monitor=dev, fps=60, quality="leve", secs=60)

    def until(cond, timeout=12.0):
        end = time.time() + timeout
        while time.time() < end:
            if cond():
                return True
            time.sleep(0.2)
        return False

    def open_player(rate, title):
        p = subprocess.Popen([str(ffplay), "-hide_banner", "-loglevel", "error", "-an", "-noborder", "-x", "640", "-y",
                              "360", "-left", "60", "-top", "60", "-window_title", title, "-f", "lavfi", "-i",
                              f"testsrc2=size=640x360:rate={rate}"])
        until(lambda: capture.find_window("ffplay.exe") is not None, 5)
        return p

    player = open_player(60, TITLE)
    m._stopping = False
    m._start_video()
    threading.Thread(target=m._watchdog, daemon=True).start()
    kind = lambda: m.target.kind if m.target else "?"
    check("módulo: grava a janela", kind() == "window" and until(lambda: m.video.segs), m.target and m.target.label)
    hw = m.target.hwnd
    until(lambda: len([s for s in m.video.segs if s.run == m.video.run]) >= 2)
    u.ShowWindow(hw, 6)
    check("minimizou: segue com a última imagem da janela (não a área de trabalho)",
          until(lambda: kind() == "freeze" and m.target.why == "min", 6), kind())
    check("a última imagem foi tirada da janela", (paths.CLIPBUF / "still.png").exists())
    fr = m.video.run
    check("a imagem parada grava pedaços do mesmo tamanho",
          until(lambda: len([s for s in m.video.segs if s.run == fr]) >= 2) and
          len({m.video.run_size.get(s.run) for s in m.video.segs}) == 1, sorted(set(m.video.run_size.values())))
    u.ShowWindow(hw, 9)
    check("voltou da bandeja: grava a janela de novo", until(lambda: kind() == "window", 6), kind())
    player.kill()
    player.wait(5)
    check("fechou: grava o monitor", until(lambda: kind() == "monitor", 6), kind())

    player = open_player(0.2, "katana-teste-parada")              # uma imagem nova a cada 5 s
    check("janela nova aberta: grava ela", until(lambda: kind() == "window", 6), kind())
    check("janela parou de mandar quadros: segue com a última imagem", until(lambda: kind() == "freeze" and
          m.target.why == "stall", 12), kind())
    check("depois de um tempo tenta a janela de novo", until(lambda: kind() == "window", 10), kind())
    got = m.video.take(time.time(), 60)
    check("o replay tem tudo junto, sem corte (mesma resolução)", len({m.video.run_size.get(s.run) for s in got}) == 1
          and got[-1].t1 - got[0].t0 > 20, f"{got[-1].t1 - got[0].t0:.0f} s, rodadas {sorted({s.run for s in got})}")
    m._stopping = True
    with m._vlock:
        m.video.stop()
finally:
    if player:
        player.kill()
    v.stop()
    shutil.rmtree(TMP, ignore_errors=True)
    left = subprocess.run(["tasklist", "/fi", "imagename eq ffplay.exe"], capture_output=True, text=True).stdout
    check("nenhuma janela de teste sobrou", "ffplay.exe" not in left)

print("\nRESULTADO:", "OK" if ok else "FALHOU")
sys.exit(0 if ok else 1)
