"""Atualização: o Katana olha a última release do GitHub e, com um clique seu, baixa o instalador, confere
o SHA-256 e instala por cima: o Katana sai, o instalador instala sem janelas e abre o Katana de novo.
Nada é instalado sem você clicar em "Atualizar".

Segurança: só aceita o instalador da release oficial (github.com/samurai-rj/Katana) cujo SHA-256 bate
com o que o GitHub informa para o arquivo E com o SHA256SUMS da release. O hash é conferido de novo
logo antes de abrir o instalador.

Se a API do GitHub recusar (limite de 60 consultas por hora por endereço de internet, comum quando muita
gente divide o mesmo IP), usa a página pública de releases: descobre a última versão pelo endereço
/releases/latest e confere o instalador pelo SHA256SUMS da própria release.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from .. import __version__
from . import paths, single

log = logging.getLogger("katana.update")

REPO = "samurai-rj/Katana"
API = os.environ.get("KATANA_UPDATE_API") or f"https://api.github.com/repos/{REPO}/releases/latest"
WEB = os.environ.get("KATANA_UPDATE_WEB") or f"https://github.com/{REPO}/releases"
DIR = Path(os.environ.get("KATANA_UPDATE_DIR") or Path(os.environ["LOCALAPPDATA"]) / "Katana" / "update")
EVERY = 6 * 3600            # procura de novo a cada 6 h com o Katana aberto
FIRST = int(os.environ.get("KATANA_UPDATE_FIRST") or 5)    # e 5 s depois de abrir
RETRY = int(os.environ.get("KATANA_UPDATE_RETRY") or 120)  # deu erro (sem internet ainda?): tenta de novo logo
MAX_SIZE = 400_000_000
UA = f"Katana/{__version__}"

state = {"status": "idle", "version": "", "notes": "", "url": "", "size": 0, "pct": 0.0, "error": "",
         "checked": 0.0}
_info: dict = {}
_lock = threading.Lock()


def enabled() -> bool:
    """Só no programa empacotado (rodando do código-fonte não há o que atualizar)."""
    return paths.FROZEN or os.environ.get("KATANA_UPDATE_FORCE") == "1"


def vtuple(v: str) -> tuple[int, ...]:
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", (v or "").strip())
    if not m:
        raise ValueError(f"versão estranha: {v!r}")
    return tuple(int(x) for x in m.groups())


def _get(url: str, timeout: float = 20) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------- procurar
def check() -> dict:
    """Pergunta ao GitHub qual é a última versão. Não baixa nada."""
    with _lock:
        if state["status"] in ("downloading", "installing"):
            return dict(state)
        state.update(status="checking", error="")
    try:
        try:
            rel = json.loads(_get(API).decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code not in (403, 429) and e.code < 500:
                raise
            log.info("API do GitHub recusou (%s); usando a página de releases", e.code)
            return _check_web()
        ver = rel.get("tag_name", "").lstrip("v")
        newer = vtuple(ver) > vtuple(__version__) and not rel.get("draft") and not rel.get("prerelease")
        if not newer:
            state.update(status="uptodate", version=ver, checked=time.time())
            return dict(state)
        assets = {a["name"]: a for a in rel.get("assets", [])}
        setup = assets.get(f"Katana-Setup-v{ver}.exe")
        sums = assets.get(f"SHA256SUMS-v{ver}.txt")
        digest = (setup or {}).get("digest") or ""
        if not setup or not sums or not digest.startswith("sha256:"):
            raise RuntimeError(f"a release v{ver} não tem o instalador com hash conferível")
        listed = _sums(_get(sums["browser_download_url"]).decode("utf-8")).get(setup["name"])
        if listed != digest[7:].lower():
            raise RuntimeError("o hash do instalador não bate com o SHA256SUMS da release")
        if not 0 < setup["size"] <= MAX_SIZE:
            raise RuntimeError("tamanho do instalador fora do normal")
        _info.clear()
        _info.update(name=setup["name"], url=setup["browser_download_url"], sha=listed, size=setup["size"])
        state.update(status="available", version=ver, notes=(rel.get("body") or "")[:6000],
                     url=rel.get("html_url", ""), size=setup["size"], pct=0.0, checked=time.time())
        log.info("versão nova disponível: %s", ver)
    except Exception as e:  # noqa: BLE001
        state.update(status="error", error=_msg(e), checked=time.time())
        log.info("procurar atualização falhou: %s", e)
    return dict(state)


def _check_web() -> dict:
    """Caminho reserva sem a API: /releases/latest redireciona para a tag da última versão publicada
    (nunca rascunho nem pré-lançamento). O hash vem do SHA256SUMS da release."""
    req = urllib.request.Request(WEB + "/latest", headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=20) as r:
        final = r.geturl()
    m = re.search(r"/tag/v?(\d+\.\d+\.\d+)$", final.rstrip("/"))
    if not m:
        raise RuntimeError("não deu para descobrir a última versão")
    ver = m[1]
    if vtuple(ver) <= vtuple(__version__):
        state.update(status="uptodate", version=ver, checked=time.time())
        return dict(state)
    name = f"Katana-Setup-v{ver}.exe"
    url = f"{WEB}/download/v{ver}/{name}"
    listed = _sums(_get(f"{WEB}/download/v{ver}/SHA256SUMS-v{ver}.txt").decode("utf-8")).get(name)
    if not listed:
        raise RuntimeError(f"a release v{ver} não tem o instalador com hash conferível")
    size = 0
    try:
        with urllib.request.urlopen(urllib.request.Request(url, method="HEAD", headers={"User-Agent": UA}), timeout=20) as r:
            size = int(r.headers.get("Content-Length") or 0)
    except Exception:  # noqa: BLE001
        pass                                   # sem tamanho: o download mostra o progresso sem porcentagem exata
    if size > MAX_SIZE:
        raise RuntimeError("tamanho do instalador fora do normal")
    _info.clear()
    _info.update(name=name, url=url, sha=listed, size=size)
    state.update(status="available", version=ver, notes="", url=f"{WEB}/tag/v{ver}", size=size, pct=0.0,
                 checked=time.time())
    log.info("versão nova disponível: %s (pela página de releases)", ver)
    return dict(state)


def _sums(text: str) -> dict[str, str]:
    out = {}
    for line in text.splitlines():
        m = re.fullmatch(r"([0-9a-fA-F]{64})\s+\*?(.+?)\s*", line)
        if m:
            out[m[2]] = m[1].lower()
    return out


def _msg(e: Exception) -> str:
    if isinstance(e, urllib.error.HTTPError):
        return f"o GitHub respondeu {e.code}"
    if isinstance(e, urllib.error.URLError):
        return "sem conexão com o GitHub"
    if isinstance(e, TimeoutError):
        return "o GitHub não respondeu (sem conexão?)"
    return str(e)


# ---------------------------------------------------------------- baixar e instalar
def download() -> Path:
    if not _info:
        raise RuntimeError("Procure a atualização primeiro")
    DIR.mkdir(parents=True, exist_ok=True)
    final = DIR / _info["name"]
    if final.exists() and _sha(final) == _info["sha"]:
        state.update(pct=100.0)
        return final
    part = final.with_suffix(".part")
    state.update(status="downloading", pct=0.0, error="")
    try:
        req = urllib.request.Request(_info["url"], headers={"User-Agent": UA})
        h = hashlib.sha256()
        got = 0
        with urllib.request.urlopen(req, timeout=60) as r, open(part, "wb") as f:
            while True:
                chunk = r.read(1 << 18)
                if not chunk:
                    break
                got += len(chunk)
                if got > MAX_SIZE:
                    raise RuntimeError("o download passou do tamanho esperado")
                h.update(chunk)
                f.write(chunk)
                state["pct"] = min(99.0, got / _info["size"] * 100) if _info["size"] else min(95.0, got / 1e6)
        if h.hexdigest() != _info["sha"]:
            raise RuntimeError("o arquivo baixado não bate com o hash da release (apaguei)")
        os.replace(part, final)
        state["pct"] = 100.0
        return final
    except Exception as e:
        part.unlink(missing_ok=True)
        state.update(status="error", error=_msg(e))
        raise


def install(app) -> None:
    """Baixa (se preciso), confere de novo e entrega para o instalador. O Katana sai em seguida."""
    path = download()
    if _sha(path) != _info["sha"]:                  # mexeram no arquivo entre o download e agora
        path.unlink(missing_ok=True)
        state.update(status="error", error="o instalador mudou depois de baixado (apaguei)")
        raise RuntimeError(state["error"])
    state.update(status="installing")
    mode = "show" if getattr(app, "visible", True) else "tray"
    args = [str(path), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-", "/MERGETASKS=!vbcable",
            f"/KATANAUPDATE={mode}", f"/WAITPID={os.getpid()}", f"/LOG={DIR / 'instalacao.log'}"]
    log.info("atualizando para %s", state["version"])
    single.release()                                # o instalador recusa se o Katana "estiver aberto"
    subprocess.Popen(args, close_fds=True, cwd=str(DIR),
                     creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
    app.quit()


def cleanup() -> None:
    """Apaga instaladores velhos (da versão atual para trás)."""
    try:
        for p in DIR.glob("Katana-Setup-v*.*"):
            m = re.search(r"v(\d+\.\d+\.\d+)", p.name)
            if not m or vtuple(m[1]) <= vtuple(__version__):
                p.unlink(missing_ok=True)
    except OSError:
        pass


def start(app, auto: callable) -> None:
    """Procura sozinho (se ligado em Configurações) e avisa uma vez por versão nova."""
    if not enabled():
        return
    cleanup()

    def loop():
        time.sleep(FIRST)
        fails = 0
        while not app.quitting:
            wait = EVERY
            if auto():
                before = state["status"]
                check()
                if state["status"] == "available" and before != "available":
                    app.update_found(state["version"])
                    if os.environ.get("KATANA_TEST_UPDATE_INSTALL") == "1":   # só o teste de ponta a ponta
                        app.update_install()
                        return
                elif state["status"] == "error":
                    fails += 1
                    if fails <= 5:                  # PC acabou de ligar, internet ainda subindo…
                        wait = RETRY
                    app.push()
                if state["status"] != "error":
                    fails = 0
            for _ in range(wait):
                if app.quitting:
                    return
                time.sleep(1)

    threading.Thread(target=loop, name="update-check", daemon=True).start()
