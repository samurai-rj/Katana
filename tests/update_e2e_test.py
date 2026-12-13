"""Atualização de verdade, numa pasta de teste: instala o Katana desta versão, um "GitHub de mentira" (127.0.0.1)
anuncia a v9.9.9, e o Katana instalado baixa, confere, fecha, instala por cima e abre de novo sozinho.

Não mexe no seu Katana: trava de "aberto" com outro nome, dados, clipes e caches em pastas temporárias.
O ícone de teste aparece por alguns segundos perto do relógio e some no fim.

    .venv\\Scripts\\python.exe tests\\update_e2e_test.py [dist\\v053\\Katana]
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import winreg
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ISCC = ROOT / "tools" / "InnoSetup7" / "ISCC.exe"
UNKEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\{BF83D8F8-7EB1-4342-8D2F-54B7A124016C}_is1"
APPDATA = Path(os.environ["APPDATA"])
STARTUP = APPDATA / r"Microsoft\Windows\Start Menu\Programs\Startup\Katana.lnk"
MENU = APPDATA / r"Microsoft\Windows\Start Menu\Programs\Katana"
NEW = "9.9.9"

ok = True


def check(name, cond, detail=""):
    global ok
    ok &= bool(cond)
    print(("  ok  " if cond else "FALHOU"), name, ("— " + str(detail)) if detail else "", flush=True)


def reg(name: str):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNKEY) as k:
            return winreg.QueryValueEx(k, name)[0]
    except OSError:
        return None


def procs_in(folder: Path) -> list[tuple[int, str]]:
    out = subprocess.run(["powershell", "-NoProfile", "-Command",
                          "Get-CimInstance Win32_Process -Filter \"Name='Katana.exe'\" | "
                          "ForEach-Object { \"$($_.ProcessId)|$($_.CommandLine)\" }"],
                         capture_output=True, text=True, creationflags=0x08000000).stdout
    res = []
    for line in out.splitlines():
        pid, _, cmd = line.partition("|")
        if str(folder).lower() in cmd.lower():
            res.append((int(pid), cmd))
    return res


ver = re.search(r'__version__ = "([^"]+)"', (ROOT / "katana" / "__init__.py").read_text(encoding="utf-8"))[1]
src = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "dist" / ("v" + ver.replace(".", "")) / "Katana"
assert (src / "Katana.exe").exists(), src
pre = {"atalho de iniciar com o Windows": STARTUP.exists(), "pasta no Menu Iniciar": MENU.exists(),
       "Katana instalado": reg("DisplayName") is not None}
if any(pre.values()):
    sys.exit("Parei: já existe " + ", ".join(k for k, v in pre.items() if v) + ". O teste apagaria isso.")

T = Path(tempfile.mkdtemp(prefix="katana-upd2e-"))
app, cache, data = T / "app", T / "cache", T / "data"
FILES: dict[str, bytes] = {}
REL: dict = {}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        body = json.dumps(REL).encode() if self.path == "/latest" else FILES.get(self.path[4:])
        if body is None:
            self.send_response(404); self.end_headers(); return
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_port}"
try:
    def build(appver: str, out: str) -> Path:
        r = subprocess.run([str(ISCC), "/Q", f"/DAppVer={appver}", f"/DSrc={src}", r"/DMutex=Local\KatanaAppTESTE",
                            f"/DOutName={out}", f"/DCache={cache}", f"/O{T}", str(ROOT / "installer" / "katana.iss")])
        assert r.returncode == 0, out
        return T / f"{out}.exe"

    first = build(ver, "teste-atual")
    nova = build(NEW, f"Katana-Setup-v{NEW}")
    check(f"instaladores de teste gerados (v{ver} e v{NEW})", first.exists() and nova.exists())
    r = subprocess.run([str(first), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", f"/DIR={app}", "/TASKS=",
                        f"/LOG={T / 'inst1.log'}"])
    check(f"v{ver} instalada na pasta de teste", r.returncode == 0 and reg("DisplayVersion") == ver)

    blob = nova.read_bytes()
    sha = hashlib.sha256(blob).hexdigest()
    FILES[nova.name] = blob
    FILES[f"SHA256SUMS-v{NEW}.txt"] = f"{sha}  {nova.name}\n".encode()
    REL.update(tag_name="v" + NEW, html_url=base, body="teste", draft=False, prerelease=False, assets=[
        {"name": nova.name, "size": len(blob), "digest": "sha256:" + sha, "browser_download_url": f"{base}/dl/{nova.name}"},
        {"name": f"SHA256SUMS-v{NEW}.txt", "size": 1, "browser_download_url": f"{base}/dl/SHA256SUMS-v{NEW}.txt"}])

    data.mkdir()
    (data / "config.json").write_text(json.dumps({"app": {"first_run": False, "open_on_start": False}}), encoding="utf-8")
    env = {**os.environ, "KATANA_INSTANCE": "TESTE", "KATANA_DATA": str(data), "KATANA_UPDATE_API": base + "/latest",
           "KATANA_UPDATE_DIR": str(T / "update"), "KATANA_UPDATE_FIRST": "3", "KATANA_TEST_UPDATE_INSTALL": "1",
           "KATANA_CLIPS": str(T / "clips"), "KATANA_REPLAYS": str(T / "replays"), "KATANA_CLIPBUF": str(cache / "clipbuf"),
           "KATANA_STARTUP_DIR": str(T / "startup")}
    old = subprocess.Popen([str(app / "Katana.exe"), "--tray"], env=env)
    t0 = time.time()
    while time.time() - t0 < 180 and reg("DisplayVersion") != NEW:
        time.sleep(1)
    check(f"o Katana achou a v{NEW}, baixou, conferiu e instalou sozinho", reg("DisplayVersion") == NEW,
          f"{time.time() - t0:.0f} s")
    check("o Katana antigo fechou antes do instalador copiar", old.poll() is not None)
    inst = (T / "update" / "instalacao.log").read_text(encoding="utf-8", errors="replace") \
        if (T / "update" / "instalacao.log").exists() else ""
    check("instalação sem erro de arquivo em uso", "Installation process succeeded" in inst
          and "DeleteFile" not in inst.split("Installation process succeeded")[0][-2000:], inst[-300:])
    again = []
    for _ in range(30):
        again = procs_in(app)
        if again:
            break
        time.sleep(1)
    check("abriu de novo sozinho, na bandeja, avisando que atualizou",
          len(again) == 1 and "--tray" in again[0][1] and "--updated" in again[0][1], again)
    logtxt = "".join(p.read_text(encoding="utf-8", errors="replace") for p in (data / "logs").glob("*.log"))
    check("o log registra a atualização", f"atualizando para {NEW}" in logtxt, logtxt[-300:])
    check("não rodou o instalador do VB-Cable", "VBCABLE_Setup" not in inst)
finally:
    for pid, _ in procs_in(app):
        subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True)
    time.sleep(1)
    unins = app / "unins000.exe"
    if unins.exists():
        subprocess.run([str(unins), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"])
        for _ in range(60):
            if reg("DisplayName") is None and not (app / "Katana.exe").exists():
                break
            time.sleep(0.5)
    srv.shutdown()
    srv.server_close()
    time.sleep(1)
    shutil.rmtree(T, ignore_errors=True)

check("limpo: desinstalado, sem processo e sem atalho de teste", reg("DisplayName") is None and not procs_in(T)
      and not MENU.exists() and not STARTUP.exists())
print("\nRESULTADO:", "OK" if ok else "FALHOU")
sys.exit(0 if ok else 1)
