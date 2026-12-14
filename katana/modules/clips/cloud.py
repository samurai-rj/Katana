"""Compartilhar por link: manda a cópia leve (share.py) para o servidor de links do Katana e devolve um link que
o Discord mostra tocando.

Só acontece quando você clica em "Link" e aceitou os termos. Em Configurações dá para desligar o botão. O Katana guarda, em config.json, os links que você criou e a senha de apagar de cada um
(o servidor guarda só um resumo embaralhado dela).
"""
from __future__ import annotations

import base64
import http.client
import json
import logging
import os
import secrets
import ssl
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from ...core import paths
from ...core.config import Config
from . import library, share

log = logging.getLogger("katana.clips")
DAYS = (1, 3, 7, 15)
DEFAULT_SERVER = "https://katana-clips.katana-clips.workers.dev"
CHUNK = 256 * 1024
UA = "Katana"

progress = {"busy": False, "stage": "", "pct": 0.0, "error": ""}


def cfg(config: Config) -> dict:
    s = config.data.setdefault("share", {})
    s.setdefault("server", DEFAULT_SERVER)
    s.setdefault("days", 7)
    s.setdefault("agreed", False)
    s.setdefault("links", [])
    if not s.get("install"):
        s["install"] = secrets.token_urlsafe(24)
        config.save()
    return s


def server(config: Config) -> str:
    """Vazio = links desligados em Configurações. KATANA_SHARE_SERVER troca o servidor (só para testes)."""
    if not cfg(config).get("enabled", True):
        return ""
    return (os.environ.get("KATANA_SHARE_SERVER") or cfg(config)["server"] or "").rstrip("/")


def set_server(config: Config, url: str) -> None:
    url = (url or "").strip().rstrip("/")
    if url:
        u = urlsplit(url)
        local = u.hostname in ("127.0.0.1", "localhost")
        if u.scheme not in ("https", "http") or (u.scheme == "http" and not local) or not u.hostname or u.path:
            raise ValueError("Endereço de servidor inválido (use https://)")
    cfg(config)["server"] = url
    config.save()


def clip_key(p) -> str:
    """O mesmo vídeo = mesmo tamanho e mesma data de modificação (renomear não muda; cortar no ✂ muda)."""
    st = p.stat()
    return f"{st.st_size}:{st.st_mtime_ns}"


def live(config: Config, key: str) -> dict | None:
    srv = server(config)
    return next((x for x in reversed(cfg(config)["links"]) if x.get("key") == key and x.get("done")
                 and not x.get("gone") and x.get("server") == srv and x.get("expires", 0) > time.time() + 60), None)


def mark(config: Config, clips: list[dict]) -> None:
    for c in clips:
        try:
            rec = live(config, clip_key(library._clip(c["name"])))
        except (OSError, ValueError):
            rec = None
        if rec:
            c["link"] = rec["url"]
            c["link_expires"] = rec["expires"]


def links(config: Config) -> list[dict]:
    """Seus links que ainda valem (os vencidos saem da lista)."""
    s = cfg(config)
    now = time.time()
    alive = [x for x in s["links"] if x.get("expires", 0) > now]
    if len(alive) != len(s["links"]):
        s["links"] = alive
        config.save()
    return [{k: x[k] for k in ("id", "url", "title", "expires", "created", "size")} for x in reversed(alive)
            if not x.get("gone")]


# ---------------------------------------------------------------- HTTP
def _err(body: bytes, status: int) -> str:
    try:
        return json.loads(body.decode("utf-8")).get("error") or f"erro {status}"
    except Exception:  # noqa: BLE001
        return f"o servidor respondeu {status}"


def _json(method: str, url: str, data: dict | None = None, headers: dict | None = None) -> dict:
    req = urllib.request.Request(url, method=method, data=json.dumps(data).encode() if data is not None else None,
                                 headers={"Content-Type": "application/json", "User-Agent": UA, **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        raise RuntimeError(_err(e.read(), e.code)) from None
    except urllib.error.URLError as e:
        raise RuntimeError(f"Não deu para falar com o servidor de links ({e.reason}). Confira a internet.") from None


def _put(url: str, data: bytes, ctype: str, token: str, on_pct=None) -> None:
    u = urlsplit(url)
    conn = (http.client.HTTPSConnection(u.hostname, u.port or 443, timeout=60, context=ssl.create_default_context())
            if u.scheme == "https" else http.client.HTTPConnection(u.hostname, u.port or 80, timeout=60))
    try:
        conn.putrequest("PUT", u.path)
        for k, v in (("Content-Type", ctype), ("Content-Length", str(len(data))), ("Authorization", "Bearer " + token),
                     ("User-Agent", UA)):
            conn.putheader(k, v)
        conn.endheaders()
        for i in range(0, len(data), CHUNK):
            conn.send(data[i:i + CHUNK])
            if on_pct:
                on_pct(min(100.0, (i + CHUNK) / len(data) * 100))
        r = conn.getresponse()
        body = r.read()
        if r.status >= 300:
            raise RuntimeError(_err(body, r.status))
    except (OSError, http.client.HTTPException) as e:
        raise RuntimeError(f"O envio caiu no meio ({e}). Tente de novo.") from None
    finally:
        conn.close()


# ---------------------------------------------------------------- compartilhar
def share_clip(config: Config, name: str) -> dict:
    srv = server(config)
    if not srv:
        raise RuntimeError("Falta o endereço do servidor de links (Configurações)")
    s = cfg(config)
    if not s["agreed"]:
        raise PermissionError("Aceite os termos de uso antes de compartilhar")
    if progress["busy"]:
        raise RuntimeError("Já tem um clipe sendo compartilhado; espere terminar")
    progress.update(busy=True, stage="Preparando", pct=0.0, error="")
    try:
        p = library._clip(name)
        key = clip_key(p)
        old = live(config, key)
        if old:                                       # esse vídeo já está no ar: devolve o mesmo link
            return {"url": old["url"], "id": old["id"], "expires": old["expires"], "size": old["size"], "again": True}
        r = share.light_copy(name)                    # o share.progress mostra o "Preparando x%"
        data = open(r["path"], "rb").read()
        meta = library._meta(p)
        progress.update(stage="Enviando", pct=0.0)
        days = s["days"] if s["days"] in DAYS else 7
        made = _json("POST", srv + "/api/clips", {
            "title": p.stem, "size": len(data), "w": int(r["h"] * 16 / 9) // 2 * 2, "h": r["h"],
            "dur": meta.get("dur", 0), "days": days}, {"X-Katana-Install": s["install"]})
        # anota antes de enviar: se cair no meio, dá para apagar depois
        rec = {"id": made["id"], "url": made["url"], "title": p.stem, "expires": made["expires"], "created": time.time(),
               "size": len(data), "delete_token": made["delete_token"], "server": srv, "key": key, "done": False,
               "ino": p.stat().st_ino, "file": p.name}
        s["links"].append(rec)
        config.flush()
        try:
            _put(made["video"], data, "video/mp4", made["upload_token"], lambda x: progress.__setitem__("pct", x * 0.97))
        except Exception:                             # caiu no meio: apaga o que ficou pela metade
            try:
                delete_link(config, made["id"])
            except Exception:  # noqa: BLE001
                log.debug("não deu para apagar o envio pela metade", exc_info=True)
            raise
        rec["done"] = True
        config.flush()
        try:
            thumb = base64.b64decode(library.thumb(name).split(",", 1)[1])
            _put(made["thumb"], thumb, "image/jpeg", made["upload_token"])
        except Exception:                             # sem miniatura o link funciona igual
            log.debug("miniatura do link não foi", exc_info=True)
        progress["pct"] = 100.0
        log.info("link criado: %s (%s, %.1f MB, %d dias)", made["url"], p.name, len(data) / 1e6, days)
        return {"url": made["url"], "id": made["id"], "expires": made["expires"], "days": days, "size": len(data)}
    except Exception as e:
        progress["error"] = str(e)
        raise
    finally:
        progress["busy"] = False


def unshare(config: Config, name: str) -> None:
    """Apaga o link deste clipe: o vídeo sai do servidor e o link para de funcionar. O clipe no PC fica."""
    rec = live(config, clip_key(library._clip(name)))
    if not rec:
        raise ValueError("Esse clipe não tem link no ar")
    delete_link(config, rec["id"])


def delete_link(config: Config, lid: str) -> None:
    s = cfg(config)
    rec = next((x for x in s["links"] if x["id"] == lid), None)
    if not rec:
        raise ValueError("Esse link não está na sua lista")
    try:
        _json("DELETE", rec["server"] + "/api/clips/" + lid, None, {"Authorization": "Bearer " + rec["delete_token"]})
    except RuntimeError as e:
        if "Não autorizado" not in str(e) and "404" not in str(e):   # já não existe lá: só tira da lista
            raise
    s["links"] = [x for x in s["links"] if x["id"] != lid]
    config.flush()


# ---------------------------------------------------------------- clipe apagado = link apagado
# Igual ao Medal: o link vive enquanto o clipe existe no PC. Apagou pelo Katana -> o link sai na hora.
# Apagou pelo Explorer (ou tirou da pasta) -> sai quando o Katana notar que o arquivo sumiu há 10 min.
# Ficar sem internet ou desligar o PC NUNCA apaga link: só a falta do arquivo apaga. E na dúvida, o link fica:
# - o clipe é reconhecido por 3 jeitos (número do arquivo no disco, nome, tamanho+data): renomear, mudar a data
#   ou o tamanho (programa de sincronizar) não fazem o link sumir; só some se NENHUM bater;
# - pasta de clipes sumida (disco desligado) ou sem nenhum clipe: não mexe em nada.
MISSING_GRACE = 600.0
_sweep_lock = threading.Lock()


def _alive_recs(s: dict) -> list[dict]:
    now = time.time()
    return [x for x in s["links"] if x.get("expires", 0) > now]


def forget(config: Config, keys: set[str]) -> int:
    """O clipe destas chaves foi apagado: marca os links dele para sumir e apaga no servidor (em segundo plano).
    Devolve quantos links estavam no ar."""
    s = cfg(config)
    hit = [x for x in _alive_recs(s) if x.get("key") in keys]
    if not hit:
        return 0
    for x in hit:
        x["gone"] = True                        # se a internet falhar agora, a faxina tenta de novo depois
    config.flush()
    threading.Thread(target=_drop, args=(config, [x["id"] for x in hit]), name="links-drop", daemon=True).start()
    return sum(1 for x in hit if x.get("done"))


def _drop(config: Config, ids: list[str]) -> None:
    for lid in ids:
        try:
            delete_link(config, lid)
            log.info("link apagado junto com o clipe: %s", lid)
        except ValueError:
            pass                                 # já saiu da lista
        except Exception as e:  # noqa: BLE001
            log.warning("não deu para apagar o link %s agora (tenta de novo depois): %s", lid, e)


def sweep(config: Config) -> None:
    """Confere os links contra os arquivos da pasta: link de clipe que sumiu do PC é apagado (ver acima)."""
    if not _sweep_lock.acquire(blocking=False):
        return
    try:
        s = cfg(config)
        recs = _alive_recs(s)
        if not recs or not paths.CLIPS.is_dir():     # pasta fora do lugar (disco desligado?): não mexe em nada
            return
        keys, inos, names = {}, {}, {}
        for p in paths.CLIPS.iterdir():
            if p.suffix.lower() == ".mp4" and not p.name.startswith("~"):
                try:
                    st = p.stat()
                except OSError:
                    continue
                keys[f"{st.st_size}:{st.st_mtime_ns}"] = p
                if st.st_ino:
                    inos[st.st_ino] = p
                names[p.name.lower()] = p
        if not keys:                                 # nenhum clipe na pasta: estranho demais para apagar algo
            return
        now, drop, changed = time.time(), [], False
        for x in recs:
            p = keys.get(x.get("key")) or (inos.get(x["ino"]) if x.get("ino") else None) or \
                names.get(str(x.get("file") or "").lower())
            if p is not None:
                if x.pop("missing_since", None) is not None or x.pop("gone", None) is not None:
                    changed = True               # voltou (da Lixeira, por exemplo): o link fica
                try:                             # guarda o jeito atual de reconhecer (links antigos não tinham)
                    st = p.stat()
                    cur = {"key": f"{st.st_size}:{st.st_mtime_ns}", "ino": st.st_ino, "file": p.name}
                except OSError:
                    continue
                if any(x.get(k) != v for k, v in cur.items()):
                    x.update(cur)
                    changed = True
                continue
            if x.get("gone") or now - x.setdefault("missing_since", now) >= MISSING_GRACE:
                drop.append(x["id"])
            changed = True
        if changed:
            config.flush()
        if drop:
            _drop(config, drop)
    except Exception:  # noqa: BLE001
        log.debug("faxina dos links", exc_info=True)
    finally:
        _sweep_lock.release()


def sweep_soon(config: Config) -> None:
    threading.Thread(target=sweep, args=(config,), name="links-sweep", daemon=True).start()


def copy_text(text: str) -> None:
    import win32clipboard as wc
    for _ in range(10):
        try:
            wc.OpenClipboard()
            break
        except Exception:  # noqa: BLE001
            time.sleep(0.05)
    else:
        raise OSError("a área de transferência está ocupada; tente de novo")
    try:
        wc.EmptyClipboard()
        wc.SetClipboardText(text, wc.CF_UNICODETEXT)
    finally:
        wc.CloseClipboard()
