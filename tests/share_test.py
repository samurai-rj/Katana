"""Cópia leve para o Discord com clipes de TESTE (imagem e bipes gerados pelo FFmpeg; nada seu).

Confere: cabe em 20 MB, é H.264 + uma faixa de som (a "Tudo junto"), não aumenta a resolução, clipe longo demais
é recusado com explicação, reaproveita a cópia já feita, e o arquivo vai para a área de transferência do jeito do
Explorer. O que estava na sua área de transferência (se for texto) é devolvido no fim.

    .venv\\Scripts\\python.exe tests\\share_test.py
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="katana-share-"))
os.environ["KATANA_CLIPS"] = str(TMP / "clips")
os.environ["KATANA_THUMBS"] = str(TMP / "thumbs")
os.environ["KATANA_SHARE"] = str(TMP / "share")
os.environ["KATANA_DATA"] = str(TMP / "data")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from katana.core import paths  # noqa: E402
from katana.modules.clips import share  # noqa: E402

ok = True


def check(name, cond, detail=""):
    global ok
    ok &= bool(cond)
    print(("  ok  " if cond else "FALHOU"), name, ("— " + str(detail)) if detail else "", flush=True)


def make_clip(name: str, secs: int, size: str = "1920x1080", fps: int = 60) -> str:
    """Clipe com imagem 'pesada' (ruído) e 3 faixas: Tudo junto, Jogo, Microfone."""
    paths.CLIPS.mkdir(parents=True, exist_ok=True)
    out = paths.CLIPS / name
    tones = [440, 660, 880]
    cmd = [str(paths.FFMPEG), "-hide_banner", "-loglevel", "error", "-y",
           "-f", "lavfi", "-i", f"testsrc2=size={size}:rate={fps},noise=alls=40:allf=t",
           *[x for t in tones for x in ("-f", "lavfi", "-i", f"sine=frequency={t}:sample_rate=48000")],
           "-t", str(secs), "-map", "0:v", "-map", "1:a", "-map", "2:a", "-map", "3:a",
           "-c:v", share.pick_encoder() or "h264_mf", "-b:v", "40M", "-c:a", "aac", "-b:a", "160k"]
    for k, n in enumerate(("Tudo junto", "Jogo", "Microfone")):
        cmd += [f"-metadata:s:a:{k}", f"title={n}", f"-metadata:s:a:{k}", f"handler_name={n}"]
    subprocess.run(cmd + [str(out)], check=True, timeout=600, creationflags=0x08000000)
    return name


def probe(path: str) -> dict:
    err = subprocess.run([str(paths.FFMPEG), "-hide_banner", "-i", path], capture_output=True, text=True,
                         encoding="utf-8", errors="replace").stderr
    v = re.search(r"Video: (\w+).*?, (\d+)x(\d+)", err)
    return {"vcodec": v[1] if v else "", "w": int(v[2]) if v else 0, "h": int(v[3]) if v else 0,
            "audio": len(re.findall(r"Stream #0:\d+.*?: Audio:", err)), "acodec": (re.search(r"Audio: (\w+)", err) or ["", ""])[1]}


# ---- contas (sem FFmpeg)
p = share.plan(30, 1080, 60, True)
check("30 s em 1080p60: 720p60 ou melhor, ~4,7 Mbps", p["h"] >= 720 and p["fps"] == 60 and p["vkbps"] > 4000, p)
p = share.plan(60, 1080, 60, True)
check("1 min: 720p30", p["h"] == 720 and p["fps"] == 30, p)
p = share.plan(120, 1080, 60, True)
check("2 min: 480p30 (720p com tão pouco bitrate fica borrado)", p["h"] == 480 and p["fps"] == 30, p)
p = share.plan(30, 480, 30, True)
check("não aumenta resolução de clipe pequeno", p["h"] == 480, p)
try:
    share.plan(600, 1080, 60, True)
    check("10 min é recusado", False)
except ValueError as e:
    check("10 min é recusado, dizendo até quanto cortar", "Corte no ✂ Editar para até" in str(e), e)

saved = None
try:
    import win32clipboard as wc
    wc.OpenClipboard()
    try:
        if wc.IsClipboardFormatAvailable(wc.CF_UNICODETEXT):
            saved = wc.GetClipboardData(wc.CF_UNICODETEXT)
        has_other = not saved and wc.CountClipboardFormats() > 0
    finally:
        wc.CloseClipboard()

    # ---- de verdade
    for name, secs in (("curto 30s.mp4", 30), ("medio 100s.mp4", 100)):
        make_clip(name, secs)
        orig = (paths.CLIPS / name).stat().st_size
        t0 = time.perf_counter()
        r = share.light_copy(name)
        info = probe(r["path"])
        check(f"{name}: {orig / 1e6:.0f} MB viraram {r['size'] / 1e6:.1f} MB (até 19,5) em {time.perf_counter() - t0:.0f} s",
              r["size"] <= share.LIMIT and r["size"] > 3e6, r)
        check(f"{name}: H.264 {info['h']}p com 1 faixa de som AAC", info["vcodec"] == "h264" and info["audio"] == 1
              and info["acodec"] == "aac" and info["h"] == r["h"], info)
        check(f"{name}: o original não mudou", (paths.CLIPS / name).stat().st_size == orig)
    r2 = share.light_copy("medio 100s.mp4")
    check("segunda vez reaproveita a cópia pronta", r2["cached"])
    check("arquivo com o nome do clipe (é o nome que aparece no Discord)", Path(r2["path"]).name == "medio 100s.mp4")

    # o formato do arquivo copiado, conferido pelo próprio Windows sem usar a área de transferência
    import ctypes
    data = share.dropfiles(r2["path"])
    h = share._hglobal(data)
    sh = ctypes.WinDLL("shell32")
    sh.DragQueryFileW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_wchar_p, ctypes.c_uint]
    n = sh.DragQueryFileW(h, 0xFFFFFFFF, None, 0)
    buf = ctypes.create_unicode_buffer(1024)
    sh.DragQueryFileW(h, 0, buf, 1024)
    share._k32.GlobalFree(h)
    check("formato 'arquivo copiado' que o Windows entende (1 arquivo, caminho certo)", n == 1 and buf.value == r2["path"],
          (n, buf.value))
    if has_other:
        check("área de transferência de verdade: pulei (a sua tinha algo que não é texto; não mexi)", True)
    else:
        share.copy_file(r2["path"])
        wc.OpenClipboard()
        try:
            files = wc.GetClipboardData(wc.CF_HDROP)
        finally:
            wc.CloseClipboard()
        check("área de transferência tem o ARQUIVO (Ctrl+V no Discord cola o vídeo)",
              list(files) == [r2["path"]], files)
finally:
    if saved is not None or "has_other" in dir() and not has_other:
        try:
            import win32clipboard as wc
            wc.OpenClipboard()
            wc.EmptyClipboard()
            if saved is not None:
                wc.SetClipboardText(saved, wc.CF_UNICODETEXT)
            wc.CloseClipboard()
            print("  (área de transferência devolvida como estava)")
        except Exception as e:  # noqa: BLE001
            print("  aviso: não devolvi a área de transferência:", e)
    shutil.rmtree(TMP, ignore_errors=True)

print("\nRESULTADO:", "OK" if ok else "FALHOU")
sys.exit(0 if ok else 1)
