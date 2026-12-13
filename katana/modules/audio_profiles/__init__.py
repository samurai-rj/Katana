"""Perfis de Áudio: um clique (ou atalho, ou o menu da bandeja) troca a saída, a entrada e os volumes."""
from __future__ import annotations

import json
import logging
import subprocess
import sys
import threading
import time
import uuid

from ...core import notify, paths
from ...core.hotkeys import hotkeys
from ...core.modules import Module, ui_visible

log = logging.getLogger("katana.profiles")
MAX_PROFILES = 9


class DevClient:
    """Fala com o processo auxiliar (devworker). Abre quando precisa; ele fecha sozinho se ficar parado."""

    def __init__(self) -> None:
        self.proc: subprocess.Popen | None = None
        self.lock = threading.Lock()

    def _spawn(self) -> None:
        cmd = [sys.executable, "--worker", "audiodev"] if paths.FROZEN else \
            [sys.executable, "-m", "katana", "--worker", "audiodev"]
        self.proc = subprocess.Popen(cmd, cwd=str(paths.ROOT), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, text=True, encoding="utf-8", bufsize=1,
                                     creationflags=subprocess.CREATE_NO_WINDOW)

    def _exchange(self, msg: dict, timeout: float) -> str:
        """Manda um comando e espera a resposta. Devolve '' se o processo não respondeu."""
        if not self.proc or self.proc.poll() is not None:
            self._spawn()
        proc = self.proc
        try:
            proc.stdin.write(json.dumps(msg) + "\n")
            proc.stdin.flush()
        except OSError:
            return ""
        box: list = []
        t = threading.Thread(target=lambda: box.append(proc.stdout.readline()), daemon=True)
        t.start()
        t.join(timeout)
        return box[0] if box else ""

    def call(self, msg: dict, timeout: float = 10.0) -> dict:
        with self.lock:
            line = self._exchange(msg, timeout)
            if not line:   # o auxiliar tinha acabado de fechar por ociosidade (ou travou): abre outro e tenta 1x
                if self.proc:
                    self.proc.kill()
                self.proc = None
                line = self._exchange(msg, timeout)
            if not line:
                if self.proc:
                    self.proc.kill()
                self.proc = None
                raise RuntimeError("o Windows não respondeu")
            r = json.loads(line)
            if not r.get("ok"):
                raise RuntimeError(r.get("error") or "falhou")
            return r

    def close(self) -> None:
        p, self.proc = self.proc, None
        if p and p.poll() is None:
            try:
                p.stdin.write('{"cmd": "quit"}\n')
                p.stdin.flush()
                p.wait(2)
            except Exception:
                p.kill()


class AudioProfiles(Module):
    id = "audio_profiles"
    name = "Perfis de Áudio"
    desc = ("Salve combinações de saída, microfone e volumes (ex.: “Fone para call”, “Caixa para filme”) "
            "e troque com um clique, pelo menu perto do relógio ou com Ctrl+Alt+1, 2, 3…")
    icon = "profiles"
    tray_label = "Trocar perfil de áudio"
    hint = "Ajuste o som do Windows do jeito que quer, dê um nome e clique em “Salvar o áudio atual”."

    def __init__(self, *a) -> None:
        super().__init__(*a)
        self.dev = DevClient()
        self.state: dict = {}
        self.state_at = 0.0
        self._hids: list[int] = []
        self._hk_skipped: list[str] = []
        self._stop = threading.Event()
        self.busy = False
        self.last_error = ""

    # ------------------------------------------------------------ dados
    @property
    def profiles(self) -> list[dict]:
        return self.cfg.setdefault("profiles", [])

    def _opt(self, key, default):
        return self.cfg.get(key, default)

    def refresh(self) -> dict:
        try:
            self.state = self.dev.call({"cmd": "state"})
            self.state_at = time.monotonic()
            self.last_error = ""
        except Exception as e:  # noqa: BLE001
            self.last_error = f"Não consegui ler o áudio do Windows: {e}"
            log.warning(self.last_error)
        return self.state

    def _fresh(self, max_age: float = 3.0) -> dict:
        if time.monotonic() - self.state_at > max_age:
            self.refresh()
        return self.state

    def _name(self, kind: str, dev_id: str | None) -> str:
        for d in self.state.get("outputs" if kind == "out" else "inputs", []):
            if d["id"] == dev_id:
                return d["name"]
        return ""

    def _resolve(self, kind: str, saved: dict | None) -> str | None:
        """Acha o dispositivo do perfil: pelo id; se mudou (plugou em outra porta), pelo nome."""
        if not saved:
            return None
        devs = self.state.get("outputs" if kind == "out" else "inputs", [])
        for d in devs:
            if d["id"] == saved.get("id"):
                return d["id"]
        for d in devs:
            if d["name"] == saved.get("name"):
                return d["id"]
        what = "Saída" if kind == "out" else "Microfone"
        raise RuntimeError(f"{what} “{saved.get('name')}” não está conectado")

    def active(self) -> dict | None:
        st = self.state
        if not st:
            return None
        for p in self.profiles:
            if p.get("out", {}).get("id") and p["out"]["id"] != st.get("default_out") and \
                    p["out"].get("name") != self._name("out", st.get("default_out")):
                continue
            if p.get("in", {}).get("id") and p["in"]["id"] != st.get("default_in") and \
                    p["in"].get("name") != self._name("in", st.get("default_in")):
                continue
            if p.get("vol_out") is not None and st.get("vol_out") is not None and abs(p["vol_out"] - st["vol_out"]) > 2:
                continue
            if p.get("vol_in") is not None and st.get("vol_in") is not None and abs(p["vol_in"] - st["vol_in"]) > 2:
                continue
            return p
        return None

    # ------------------------------------------------------------ ações
    def create(self, name: str) -> dict:
        name = (name or "").strip()[:40]
        if not name:
            raise ValueError("Dê um nome para o perfil")
        if len(self.profiles) >= MAX_PROFILES:
            raise ValueError(f"No máximo {MAX_PROFILES} perfis")
        if any(p["name"].lower() == name.lower() for p in self.profiles):
            raise ValueError("Já existe um perfil com esse nome")
        st = self.refresh()
        if not st:
            raise RuntimeError(self.last_error or "não consegui ler o áudio")
        p = {"id": uuid.uuid4().hex[:8], "name": name}
        self._fill(p, st)
        self.profiles.append(p)
        self._rebind_hotkeys()
        return p

    def _fill(self, p: dict, st: dict) -> None:
        p["out"] = {"id": st.get("default_out"), "name": self._name("out", st.get("default_out"))}
        p["in"] = {"id": st.get("default_in"), "name": self._name("in", st.get("default_in"))}
        vols = self._opt("volumes", True)
        p["vol_out"] = st.get("vol_out") if vols else None
        p["vol_in"] = st.get("vol_in") if vols else None

    def apply(self, pid: str, quiet: bool = False) -> None:
        p = next((x for x in self.profiles if x["id"] == pid), None)
        if not p:
            raise KeyError(pid)
        self.busy = True
        try:
            self._fresh(0)
            cmd = {"cmd": "apply", "out": self._resolve("out", p.get("out")), "in": self._resolve("in", p.get("in")),
                   "comm": bool(self._opt("comm", True)), "vol_out": p.get("vol_out"), "vol_in": p.get("vol_in")}
            self.state = self.dev.call(cmd)
            self.state_at = time.monotonic()
            self.last_error = ""
            log.info("perfil aplicado: %s", p["name"])
            if not quiet:
                notify.show(f"Perfil de áudio: {p['name']}")
        finally:
            self.busy = False
            self.notify_changed()

    def _apply_safe(self, pid: str) -> None:
        try:
            self.apply(pid)
        except Exception as e:  # noqa: BLE001
            self.last_error = str(e)
            notify.show(f"Não trocou o perfil: {e}")
            self.notify_changed()

    # ------------------------------------------------------------ atalhos Ctrl+Alt+1..9
    def _rebind_hotkeys(self) -> None:
        for h in self._hids:
            hotkeys.unregister(h)
        self._hids, self._hk_skipped = [], []
        if not (self.running and self._opt("hotkeys", False)):
            return
        for i, p in enumerate(self.profiles[:MAX_PROFILES], start=1):
            try:
                self._hids.append(hotkeys.register(f"ctrl+alt+{i}",
                                                   lambda pid=p["id"]: threading.Thread(
                                                       target=self._apply_safe, args=(pid,), daemon=True).start()))
            except RuntimeError:
                self._hk_skipped.append(f"Ctrl+Alt+{i}")

    # ------------------------------------------------------------ ciclo de vida
    def start(self) -> None:
        self._stop.clear()
        self.running = True            # o registro marca de novo; aqui para os atalhos valerem já
        self._rebind_hotkeys()
        threading.Thread(target=self._watch, name="profiles-watch", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()
        for h in self._hids:
            hotkeys.unregister(h)
        self._hids = []
        self.dev.close()

    def _watch(self) -> None:
        """Acompanha mudanças feitas fora do Katana (ex.: trocou o fone pelo Windows): a cada 8 s com a janela
        aberta; com o Katana só na bandeja, a cada 5 min, e o processo auxiliar (~75 MB) fecha sozinho no meio."""
        last = None
        while not self._stop.wait(8):
            if not ui_visible.is_set() and time.monotonic() - self.state_at < 300:
                continue
            self.refresh()
            act = self.active()
            now = act and act["id"]
            if now != last:
                last = now
                self.notify_changed()

    def tray_items(self) -> list[tuple]:
        act = self.active()
        return [(p["name"], (lambda pid=p["id"]: threading.Thread(target=self._apply_safe, args=(pid,), daemon=True).start()),
                 bool(act and act["id"] == p["id"])) for p in self.profiles]

    # ------------------------------------------------------------ interface
    def status(self):
        if self.error:
            return self.error, "error"
        if self.last_error:
            return self.last_error, "warn"
        if self.busy:
            return "Trocando…", "ok"
        if not self.running:
            return "Desligado", "off"
        if not self.profiles:
            return "Ligado · nenhum perfil salvo ainda", "ok"
        act = self.active()
        extra = f" · atalhos ocupados: {', '.join(self._hk_skipped)}" if self._hk_skipped else ""
        return (f"Ligado · perfil ativo: {act['name']}" if act else "Ligado · áudio atual não bate com nenhum perfil") + extra, "ok"

    def _summary(self, p: dict) -> str:
        def part(label, dev, vol):
            if not dev or not dev.get("name"):
                return ""
            return f"{label}: {dev['name']}" + (f" · {vol}%" if vol is not None else "")
        return "\n".join(x for x in (part("Saída", p.get("out"), p.get("vol_out")),
                                     part("Mic", p.get("in"), p.get("vol_in"))) if x)

    def settings(self) -> list[dict]:
        if self.running:          # desligado não abre o processo auxiliar só para desenhar o cartão
            self._fresh(5)
        act = self.active()
        hk = self._opt("hotkeys", False)
        return [
            {"key": "profiles", "type": "profiles", "label": "Perfis",
             "value": [{"id": p["id"], "name": p["name"], "summary": self._summary(p),
                        "active": bool(act and act["id"] == p["id"]),
                        "hotkey": f"Ctrl+Alt+{i}" if hk else ""} for i, p in enumerate(self.profiles, start=1)],
             "max": MAX_PROFILES},
            {"key": "hotkeys", "label": "Atalhos Ctrl+Alt+1, 2, 3…", "type": "bool", "value": bool(hk)},
            {"key": "comm", "label": "Trocar também o dispositivo de comunicação (Discord)", "type": "bool",
             "value": bool(self._opt("comm", True))},
            {"key": "volumes", "label": "Guardar os volumes nos perfis novos", "type": "bool",
             "value": bool(self._opt("volumes", True))},
        ]

    def set_setting(self, key: str, value) -> None:
        if key == "create":
            self.create(str(value))
        elif key == "apply":
            self.apply(str(value))
        elif key == "update":
            p = next(x for x in self.profiles if x["id"] == value)
            self._fill(p, self.refresh())
        elif key == "delete":
            self.cfg["profiles"] = [p for p in self.profiles if p["id"] != value]
            self._rebind_hotkeys()
        elif key == "rename":
            name = str(value.get("name", "")).strip()[:40]
            if not name:
                raise ValueError("Dê um nome para o perfil")
            next(x for x in self.profiles if x["id"] == value.get("id"))["name"] = name
        elif key == "move":
            ps = self.profiles
            i = next(k for k, x in enumerate(ps) if x["id"] == value.get("id"))
            j = max(0, min(len(ps) - 1, i + int(value.get("delta", 0))))
            ps.insert(j, ps.pop(i))
            self._rebind_hotkeys()
        elif key in ("hotkeys", "comm", "volumes"):
            self.cfg[key] = bool(value)
            if key == "hotkeys":
                self._rebind_hotkeys()
        else:
            raise KeyError(key)
