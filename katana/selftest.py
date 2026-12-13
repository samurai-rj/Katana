"""Autoteste do programa empacotado: Katana.exe --selftest resultado.json

Confere se cada peça que o PyInstaller precisa levar junto veio mesmo (DLLs, interface, worker).
Não abre janela, não toca nem grava som de verdade (o replay usa bipes sintéticos).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path


_OUT: Path | None = None


def _check(results: dict, name: str, fn) -> None:
    if _OUT:   # progresso parcial: se travar, dá para ver em qual passo
        _OUT.write_text(json.dumps({"running": name, "done": results}, ensure_ascii=False, indent=2), encoding="utf-8")
    t0 = time.perf_counter()
    try:
        detail = fn()
        results[name] = {"ok": True, "detail": detail, "ms": round((time.perf_counter() - t0) * 1000)}
    except Exception as e:  # noqa: BLE001
        results[name] = {"ok": False, "detail": f"{e.__class__.__name__}: {e}",
                         "trace": traceback.format_exc()[-800:]}


def run(out: str) -> int:
    global _OUT
    from . import __version__
    from .core import paths
    _OUT = Path(out)
    r: dict = {}

    _check(r, "interface", lambda: [p.name for p in paths.UI.iterdir()] and
           all((paths.UI / f).exists() for f in ("index.html", "app.js", "app.css")))
    _check(r, "icone", lambda: (paths.ASSETS / "katana.ico").exists())

    def webview_ok():
        import webview  # noqa: F401
        import clr_loader  # noqa: F401
        from webview.platforms import winforms  # noqa: F401  (carrega o .NET/WebView2)
        return "pywebview + WinForms ok"
    _check(r, "janela (pywebview/.NET)", webview_ok)

    def rnnoise_ok():
        from .modules.clean_mic import dsp, rnnoise
        if rnnoise.load() is None:
            raise RuntimeError(rnnoise.error())
        c = dsp.Chain()
        import numpy as np
        y = c.process(np.zeros(480, np.float32))
        return f"rnnoise ok, cadeia ok ({len(y)} amostras)"
    _check(r, "RNNoise + filtros", rnnoise_ok)

    def sd_ok():
        from .core import audio
        return {"mics": len(audio.list_mics()), "vb_cable": audio.has_cable()}
    _check(r, "áudio (sounddevice/PortAudio)", sd_ok)

    def mp3_ok():
        import numpy as np
        import soundfile as sf
        p = Path(tempfile.mkdtemp()) / "t.mp3"
        sf.write(p, np.zeros((4800, 2), np.float32), 48000, format="MP3", subtype="MPEG_LAYER_III")
        n = p.stat().st_size
        p.unlink()
        return f"mp3 ok ({n} bytes)"
    _check(r, "MP3 (libsndfile)", mp3_ok)

    def soundcard_ok():
        import warnings
        warnings.filterwarnings("ignore")
        import soundcard as sc
        return sc.default_speaker().name
    _check(r, "captura do som do PC (soundcard)", soundcard_ok)

    def hotkey_ok():
        from .core.hotkeys import hotkeys
        # combinações raras, que nenhum módulo usa (um Katana aberto segura os atalhos dele)
        last = None
        for combo in ("ctrl+alt+shift+f12", "ctrl+alt+shift+f11", "ctrl+alt+shift+f10"):
            try:
                hid = hotkeys.register(combo, lambda: None)
            except RuntimeError as e:
                last = e
                continue
            hotkeys.unregister(hid)
            return f"RegisterHotKey ok ({combo})"
        raise last
    _check(r, "atalho global", hotkey_ok)

    def worker_ok():
        env = dict(os.environ, KATANA_REPLAY_FAKE="1")
        cmd = [sys.executable, "--worker", "replay"] if paths.FROZEN else [sys.executable, "-m", "katana", "--worker", "replay"]
        p = subprocess.Popen(cmd, cwd=str(paths.ROOT), env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL,   # no .exe sem console não há stderr para herdar
                             text=True, bufsize=1, creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            p.stdin.write("mic x\n"); p.stdin.flush()
            time.sleep(2.0)
            f = Path(tempfile.mkdtemp()) / "replay.mp3"
            p.stdin.write(f"dump 1 1 1.00 {f}\n"); p.stdin.flush()
            end = time.time() + 15
            while time.time() < end:
                line = p.stdout.readline().strip()
                if line.startswith(("ok ", "err")):
                    break
            if not line.startswith("ok ") or not f.exists():
                raise RuntimeError(f"worker respondeu: {line!r}")
            size = f.stat().st_size
            f.unlink()
            return f"worker ok: {line} ({size} bytes)"
        finally:
            try:
                p.stdin.write("quit\n"); p.stdin.flush(); p.wait(3)
            except Exception:
                p.kill()
    _check(r, "worker do replay", worker_ok)

    def profiles_ok():
        from .modules.audio_profiles import DevClient   # só LÊ o áudio do Windows; não troca nada
        c = DevClient()
        try:
            st = c.call({"cmd": "state"})
            return {"saidas": len(st["outputs"]), "entradas": len(st["inputs"]), "padrao_ok": bool(st["default_out"])}
        finally:
            c.close()
    _check(r, "perfis de áudio (pycaw/COM)", profiles_ok)

    def clips_ok():
        from .modules.clips.recorder import pick_encoder   # testa o codificador com imagem sintética, sem gravar tela
        if not paths.FFMPEG.exists():
            raise RuntimeError(f"sem {paths.FFMPEG}")
        enc = pick_encoder()
        if not enc:
            raise RuntimeError("nenhum codificador de vídeo funcionou")
        return f"ffmpeg ok, codificador {enc}"
    _check(r, "clipes (FFmpeg + codificador)", clips_ok)

    def procloop_ok():
        import threading
        res: dict = {}

        def run():                      # numa thread própria (COM multithread), como no worker
            try:
                from .core import procloop
                cap = procloop.ProcessCapture(os.getpid(), procloop.INCLUDE)   # o próprio Katana: só silêncio
                time.sleep(0.3)
                x, _ = cap.read(200)
                cap.close()
                res["ok"] = f"captura por programa ok ({0 if x is None else len(x)} amostras)"
            except Exception as e:  # noqa: BLE001
                res["err"] = e

        t = threading.Thread(target=run, daemon=True)
        t.start()
        t.join(10)
        if "err" in res:
            raise res["err"]
        if "ok" not in res:
            raise RuntimeError("não respondeu")
        return res["ok"]

    _check(r, "som do jogo (captura por programa)", procloop_ok)

    def fps_ok():
        from .core import fps
        from .modules.fps_overlay.overlay import render
        img = render([("1% low", "100"), ("CPU", "10%")], "144", 1.0)
        sysr = fps.System().read()
        m = fps.Monitor()
        try:
            m.start()
            etw = "eventos do Windows ok"
        except PermissionError:
            etw = "sem o grupo Usuários de log de desempenho (mostra só CPU/GPU)"
        finally:
            m.stop()
        return {"desenho": list(img.size), "etw": etw, "cpu": sysr.get("cpu") is not None}

    _check(r, "overlay de FPS (ETW + desenho)", fps_ok)

    def cleanup_ok():
        import tempfile
        from .modules.cleanup import scan as sc
        root = Path(tempfile.mkdtemp(prefix="katana-selftest-"))
        base = {k: root / k.lower() for k in ("TEMP", "LOCAL", "ROAMING", "LOCALLOW")}
        (base["TEMP"]).mkdir(parents=True)
        f = base["TEMP"] / "a.tmp"
        f.write_bytes(b"x" * 100)
        old = time.time() - 3 * 86400
        os.utime(f, (old, old))
        items = sc.build(base)
        sc.scan(items)
        temp = next(i for i in items if i.id == "temp")
        sc.recycle_bin()                       # só lê o tamanho da Lixeira
        freed, _, _ = sc.clean(temp, lambda p: None)
        import shutil
        shutil.rmtree(root, ignore_errors=True)
        if freed != 100:
            raise RuntimeError(f"liberou {freed} em vez de 100")
        return f"{len(items)} itens, medir e limpar numa pasta de teste ok"

    _check(r, "faxina (medir e limpar numa pasta de teste)", cleanup_ok)

    summary = {"version": __version__, "frozen": paths.FROZEN, "exe": sys.executable,
               "ok": all(v["ok"] for v in r.values()), "checks": r}
    Path(out).write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if summary["ok"] else 1
