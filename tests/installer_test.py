"""Instalador de verdade, numa pasta de teste: instala, confere, atualiza por cima, desinstala.

Gera uma cópia de teste do instalador com três diferenças, para não mexer no seu Katana:
- trava de "Katana aberto" com outro nome (o seu pode ficar aberto);
- pasta de caches de teste (a do seu Katana não é apagada na desinstalação);
- vai para uma pasta temporária.
O VB-Cable NÃO é instalado aqui (se já estiver no PC a opção nem aparece; se não estiver, o teste desmarca).

    .venv\\Scripts\\python.exe tests\\installer_test.py [dist\\v050\\Katana]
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
import time
import winreg
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ISCC = ROOT / "tools" / "InnoSetup7" / "ISCC.exe"
APPID = "{BF83D8F8-7EB1-4342-8D2F-54B7A124016C}_is1"
UNKEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall" + "\\" + APPID
APPDATA = Path(os.environ["APPDATA"])
STARTUP = APPDATA / r"Microsoft\Windows\Start Menu\Programs\Startup\Katana.lnk"
MENU = APPDATA / r"Microsoft\Windows\Start Menu\Programs\Katana"

ok = True


def check(name, cond, detail=""):
    global ok
    ok &= bool(cond)
    print(("  ok  " if cond else "FALHOU"), name, ("— " + str(detail)) if detail else "", flush=True)


def h(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def tree(d: Path) -> dict[str, str]:
    return {f.relative_to(d).as_posix(): h(f) for f in d.rglob("*") if f.is_file()}


def reg_exists() -> bool:
    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNKEY))
        return True
    except OSError:
        return False


def shortcut(p: Path) -> tuple[str, str]:
    import win32com.client
    s = win32com.client.Dispatch("WScript.Shell").CreateShortcut(str(p))
    return s.TargetPath, s.Arguments


ver = re.search(r'__version__ = "([^"]+)"', (ROOT / "katana" / "__init__.py").read_text(encoding="utf-8"))[1]
src = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "dist" / ("v" + ver.replace(".", "")) / "Katana"
assert (src / "Katana.exe").exists(), src

# nada disso pode existir antes: o teste cria e apaga, e não pode apagar algo seu
pre = {"atalho de iniciar com o Windows": STARTUP.exists(), "pasta no Menu Iniciar": MENU.exists(),
       "Katana instalado": reg_exists()}
if any(pre.values()):
    sys.exit("Parei: já existe " + ", ".join(k for k, v in pre.items() if v) + ". O teste apagaria isso.")

T = Path(tempfile.mkdtemp(prefix="katana-inst-"))
app, cache = T / "app", T / "cache"
try:
    r = subprocess.run([str(ISCC), "/Q", f"/DAppVer={ver}", f"/DSrc={src}", r"/DMutex=Local\KatanaAppTESTE",
                        "/DOutName=teste-setup", f"/DCache={cache}", f"/O{T}", str(ROOT / "installer" / "katana.iss")])
    check("instalador de teste gerado", r.returncode == 0)
    setup = T / "teste-setup.exe"

    def install(log: str) -> int:
        return subprocess.run([str(setup), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", f"/DIR={app}",
                               "/TASKS=", f"/LOG={T / log}"]).returncode

    # quem usava "abrir com o Windows" na versão do zip
    old = T / "zip-antigo" / "Katana"
    old.mkdir(parents=True)
    import win32com.client
    lnk = win32com.client.Dispatch("WScript.Shell").CreateShortcut(str(STARTUP))
    lnk.TargetPath, lnk.Arguments = str(old / "Katana.exe"), "--tray"
    lnk.Save()

    check("instala sem pedir administrador (saída 0)", install("log1.txt") == 0)
    log1 = (T / "log1.txt").read_text(encoding="utf-8", errors="replace")
    check("todos os arquivos iguais aos do build", tree(src).items() <= tree(app).items(),
          f"{len(tree(src))} arquivos")
    check("atalho no Menu Iniciar", (MENU / "Katana.lnk").exists() and shortcut(MENU / "Katana.lnk")[0].lower()
          == str(app / "Katana.exe").lower())
    t, a = shortcut(STARTUP)
    check("'abrir com o Windows' passa a apontar para a pasta nova", t.lower() == str(app / "Katana.exe").lower()
          and a == "--tray", (t, a))
    check("aparece em 'Adicionar ou remover programas'", reg_exists())
    k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNKEY)
    check("com nome e versão", winreg.QueryValueEx(k, "DisplayName")[0] == "Katana"
          and winreg.QueryValueEx(k, "DisplayVersion")[0] == ver)
    winreg.CloseKey(k)
    check("não rodou o instalador do VB-Cable", "VBCABLE_Setup" not in log1)

    sj = T / "self.json"
    subprocess.run([str(app / "Katana.exe"), "--selftest", str(sj)], timeout=300)
    d = json.loads(sj.read_text(encoding="utf-8-sig"))
    n = sum(v["ok"] for v in d["checks"].values())
    check("Katana instalado passa no selftest", n == len(d["checks"]), f"{n}/{len(d['checks'])}")

    # atualizar por cima: sobra de versão antiga some, nada duplica
    stray = app / "_internal" / "biblioteca_que_saiu.dll"
    stray.write_bytes(b"x")
    (cache / "clipbuf").mkdir(parents=True)
    (cache / "clipbuf" / "pedaco.ts").write_bytes(b"x")
    check("atualizar por cima funciona", install("log2.txt") == 0)
    check("sobra da versão antiga foi limpa", not stray.exists())
    check("e o resto continua igual ao build", tree(src).items() <= tree(app).items())
    check("um único desinstalador", len(list(app.glob("unins*.exe"))) == 1)

    # desinstalar
    cfg_before = (APPDATA / "Katana" / "config.json").stat().st_mtime if (APPDATA / "Katana" / "config.json").exists() else None
    r = subprocess.run([str(app / "unins000.exe"), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"])
    for _ in range(60):                      # o desinstalador termina num processo à parte
        if not (app / "Katana.exe").exists() and not reg_exists():
            break
        time.sleep(0.5)
    time.sleep(1.5)
    check("desinstalar tira o programa", not (app / "Katana.exe").exists() and not (app / "_internal").exists())
    check("tira o atalho do Menu Iniciar e o de abrir com o Windows", not MENU.exists() and not STARTUP.exists())
    check("some de 'Adicionar ou remover programas'", not reg_exists())
    check("apaga os caches (pedaços de vídeo)", not cache.exists())
    cfg_after = (APPDATA / "Katana" / "config.json").stat().st_mtime if (APPDATA / "Katana" / "config.json").exists() else None
    check("suas configurações ficam como estavam", cfg_before == cfg_after)
finally:
    if STARTUP.exists() and "zip-antigo" in shortcut(STARTUP)[0] or (STARTUP.exists() and str(T) in shortcut(STARTUP)[0]):
        STARTUP.unlink()
    shutil.rmtree(T, ignore_errors=True)

print("\nRESULTADO:", "OK" if ok else "FALHOU")
sys.exit(0 if ok else 1)
