"""Atualizador contra um "GitHub de mentira" rodando no PC (127.0.0.1). Não instala nada e não fala com o GitHub.

    .venv\\Scripts\\python.exe tests\\update_test.py
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

T = Path(tempfile.mkdtemp(prefix="katana-upd-"))
os.environ["KATANA_UPDATE_DIR"] = str(T / "update")
os.environ["KATANA_UPDATE_FORCE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

ok = True


def check(name, cond, detail=""):
    global ok
    ok &= bool(cond)
    print(("  ok  " if cond else "FALHOU"), name, ("— " + str(detail)) if detail else "", flush=True)


FILES: dict[str, bytes] = {}
REL: dict = {}
API_DOWN = {"code": 0}          # 403 = API do GitHub com limite estourado


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _body(self):
        if self.path == "/latest":
            if API_DOWN["code"]:
                return API_DOWN["code"], b'{"message": "API rate limit exceeded"}'
            return 200, json.dumps(REL).encode()
        if self.path.startswith("/dl/") and self.path[4:] in FILES:
            return 200, FILES[self.path[4:]]
        if self.path == "/web/latest":                       # página pública: redireciona para a tag
            return 302, None
        if self.path.startswith("/web/tag/"):
            return 200, b"<html>release</html>"
        if self.path.startswith("/web/download/"):
            name = self.path.rsplit("/", 1)[1]
            if name in FILES and self.path.split("/")[3] == REL.get("tag_name"):
                return 200, FILES[name]
        return 404, b""

    def _send(self, head: bool):
        code, body = self._body()
        self.send_response(code)
        if code == 302:
            self.send_header("Location", f"/web/tag/{REL['tag_name']}")
            body = b""
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if not head:
            self.wfile.write(body)

    def do_GET(self):
        self._send(False)

    def do_HEAD(self):
        self._send(True)


srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_port}"
os.environ["KATANA_UPDATE_API"] = base + "/latest"
os.environ["KATANA_UPDATE_WEB"] = base + "/web"

from katana import __version__  # noqa: E402
from katana.core import updater  # noqa: E402

cur = updater.vtuple(__version__)
newer = f"{cur[0]}.{cur[1]}.{cur[2] + 1}"


def release(ver: str, setup: bytes, sums_hash: str | None = None, digest: str | None = None, extra: dict | None = None):
    name = f"Katana-Setup-v{ver}.exe"
    real = hashlib.sha256(setup).hexdigest()
    FILES[name] = setup
    FILES[f"SHA256SUMS-v{ver}.txt"] = (f"{sums_hash or real}  {name}\n{'0' * 64}  Katana-v{ver}-windows.zip\n").encode()
    REL.clear()
    REL.update(tag_name="v" + ver, html_url="https://github.com/samurai-rj/Katana/releases/tag/v" + ver,
               body="## Novidades\n- teste", draft=False, prerelease=False, assets=[
                   {"name": name, "size": len(setup), "digest": "sha256:" + (digest or real),
                    "browser_download_url": f"{base}/dl/{name}"},
                   {"name": f"SHA256SUMS-v{ver}.txt", "size": 1, "browser_download_url": f"{base}/dl/SHA256SUMS-v{ver}.txt"}])
    REL.update(extra or {})


try:
    check("compara versões direito", updater.vtuple("v0.10.0") > updater.vtuple("0.9.9") > updater.vtuple("0.9.1"))
    release(__version__, b"MZ mesma versao")
    check("mesma versão: diz que está atualizado", updater.check()["status"] == "uptodate")
    release(f"{cur[0]}.{cur[1]}.{max(0, cur[2] - 1)}", b"MZ velha")
    check("versão mais velha: não oferece", updater.check()["status"] == "uptodate")
    setup = b"MZ" + os.urandom(3_000_000)
    release(newer, setup)
    st = updater.check()
    check(f"versão nova ({newer}): oferece, com as novidades", st["status"] == "available" and st["version"] == newer
          and "Novidades" in st["notes"], st["status"])
    release(newer, setup, extra={"prerelease": True})
    check("pré-lançamento: não oferece", updater.check()["status"] == "uptodate")
    release(newer, setup, sums_hash="1" * 64)
    st = updater.check()
    check("SHA256SUMS diferente do GitHub: recusa", st["status"] == "error" and "SHA256SUMS" in st["error"], st["error"])
    release(newer, setup)
    REL["assets"] = REL["assets"][:1]
    check("release sem SHA256SUMS: recusa", updater.check()["status"] == "error")
    # arquivo trocado no caminho: hash anunciado ≠ arquivo servido
    release(newer, setup)
    updater.check()
    FILES[f"Katana-Setup-v{newer}.exe"] = b"MZ" + os.urandom(3_000_000)
    try:
        updater.download()
        check("arquivo adulterado no download: recusa", False)
    except RuntimeError as e:
        left = list(Path(os.environ["KATANA_UPDATE_DIR"]).glob("*"))
        check("arquivo adulterado no download: recusa e apaga", "hash" in str(e) and not left, (e, left))
    FILES[f"Katana-Setup-v{newer}.exe"] = setup
    updater.state["status"] = "available"
    p = updater.download()
    check("download certo: arquivo inteiro e conferido", p.read_bytes() == setup and updater.state["pct"] == 100)
    # adulterado DEPOIS de baixar: install recusa antes de abrir
    p.write_bytes(b"MZ trocado")

    class FakeApp:
        visible = True
        quitting = False
        quit_called = False

        def quit(self):
            self.quit_called = True

    fake = FakeApp()
    launched = []
    real_popen = updater.subprocess.Popen
    updater.subprocess.Popen = lambda *a, **k: launched.append(a)
    try:
        try:
            updater.install(fake)
        except RuntimeError:
            pass
        check("instalador mexido depois de baixado: baixa de novo, confere e só então abre",
              len(launched) == 1 and Path(launched[0][0][0]).read_bytes() == setup and fake.quit_called)
        args = launched[0][0] if launched else []
        check("abre o instalador sem janelas, sem VB-Cable e esperando o Katana fechar",
              "/VERYSILENT" in args and "/MERGETASKS=!vbcable" in args and f"/WAITPID={os.getpid()}" in args
              and "/KATANAUPDATE=show" in args, args[1:] if args else args)
    finally:
        updater.subprocess.Popen = real_popen
    # limpeza: instalador da versão atual ou mais velha some
    (Path(os.environ["KATANA_UPDATE_DIR"]) / f"Katana-Setup-v{__version__}.exe").write_bytes(b"x")
    updater.cleanup()
    names = sorted(x.name for x in Path(os.environ["KATANA_UPDATE_DIR"]).glob("*.exe"))
    check("apaga instaladores velhos e guarda o novo", names == [f"Katana-Setup-v{newer}.exe"], names)
    # API do GitHub com limite estourado (403): usa a página pública de releases
    for x in Path(os.environ["KATANA_UPDATE_DIR"]).glob("*"):
        x.unlink()
    API_DOWN["code"] = 403
    release(newer, setup)
    updater.state.update(status="idle")
    st = updater.check()
    check("API recusou (limite do GitHub): acha a versão nova pela página de releases",
          st["status"] == "available" and st["version"] == newer and updater._info["size"] == len(setup)
          and updater._info["sha"] == hashlib.sha256(setup).hexdigest(), (st["status"], st["error"]))
    p = updater.download()
    check("…e baixa conferindo pelo SHA256SUMS", p.read_bytes() == setup)
    p.unlink()
    FILES[f"Katana-Setup-v{newer}.exe"] = b"MZ" + os.urandom(1000)
    updater.state.update(status="available")
    try:
        updater.download()
        check("…e recusa arquivo adulterado também por esse caminho", False)
    except RuntimeError as e:
        check("…e recusa arquivo adulterado também por esse caminho", "hash" in str(e))
    FILES[f"Katana-Setup-v{newer}.exe"] = setup
    release(__version__, b"MZ mesma versao")
    updater.state.update(status="idle")
    check("…e diz 'atualizado' quando a última é a sua", updater.check()["status"] == "uptodate")
    API_DOWN["code"] = 404
    updater.state.update(status="idle")
    st = updater.check()
    check("outro erro da API (404): não inventa, mostra o erro", st["status"] == "error" and "404" in st["error"], st["error"])
    API_DOWN["code"] = 0
    srv.shutdown()
    srv.server_close()
    updater.state.update(status="idle")
    st = updater.check()
    check("sem internet: erro claro, sem travar", st["status"] == "error" and ("conexão" in st["error"] or "respondeu" in st["error"]), st["error"])
finally:
    shutil.rmtree(T, ignore_errors=True)

print("\nRESULTADO:", "OK" if ok else "FALHOU")
sys.exit(0 if ok else 1)
