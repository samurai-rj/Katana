"""Centro de áudio: UM processo de captura (katana/modules/replay/worker.py) dividido entre o Replay e os Clipes.

Antes, cada módulo abria o seu processo e os dois gravavam o mesmo som do PC e do mic, em dobro (~90 MB e CPU
a mais). Agora quem quer áudio "entra" num processo dizendo o que precisa:
    keep   quanto tempo guardar (o processo guarda o MAIOR pedido)
    mic    qual microfone (None = não precisa de mic)
    games  separar jogo/Discord/outros (só os Clipes pedem)
Dois módulos com microfones DIFERENTES ficam em processos separados (cada um com o seu mic), como antes.

Se o processo cair, o centro reabre e manda de novo o que cada um pediu.
"""
from __future__ import annotations

import logging
import queue
import subprocess
import sys
import threading
import time
from typing import Callable

from . import paths

log = logging.getLogger("katana.audiohub")


class Hub:
    def __init__(self, pool: "Pool") -> None:
        self.pool = pool
        self.owners: dict[str, dict] = {}
        self.proc: subprocess.Popen | None = None
        self.replies: queue.Queue = queue.Queue()
        self.lock = threading.Lock()                  # um comando por vez
        self.sent: dict = {}                          # o que já foi mandado (não repete: "mic" zera o mic)
        self.lv = {"buf": 0.0, "pc": -120.0, "mic": -120.0}
        self.lv_at = 0.0
        self.game = ""
        self.discord = False
        self.closing = False
        threading.Thread(target=self._watch, name="audiohub-watch", daemon=True).start()

    # ------------------------------------------------------------ o que vale para o processo
    @property
    def mic(self) -> str | None:
        mics = {o["mic"] for o in self.owners.values() if o["mic"] is not None}
        return next(iter(mics)) if mics else None

    def fits(self, owner: str, mic: str | None) -> bool:
        others = {o["mic"] for k, o in self.owners.items() if k != owner and o["mic"] is not None}
        return mic is None or not others or others == {mic}

    # ------------------------------------------------------------ processo
    def _spawn(self) -> None:
        cmd = [sys.executable, "--worker", "replay"] if paths.FROZEN else \
            [sys.executable, "-m", "katana", "--worker", "replay"]
        self.proc = subprocess.Popen(cmd, cwd=str(paths.ROOT), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, text=True, encoding="utf-8", bufsize=1,
                                     creationflags=subprocess.CREATE_NO_WINDOW)
        self.replies = queue.Queue()
        self.sent = {}
        self.game, self.discord = "", False
        threading.Thread(target=self._reader, args=(self.proc, self.replies), name="audiohub-reader",
                         daemon=True).start()

    def _reader(self, proc, replies) -> None:
        for line in proc.stdout:
            line = line.strip()
            if line.startswith("lv "):
                try:
                    b, p, m = (float(v) for v in line[3:].split())
                    self.lv, self.lv_at = {"buf": b, "pc": p, "mic": m}, time.monotonic()
                except ValueError:
                    pass
            elif line.startswith("game "):
                g = line[5:].strip()
                self.game = "" if g == "-" else g
                log.info("som do jogo: %s", self.game or "nenhum jogo em tela cheia")
                self._notify()
            elif line.startswith("discord "):
                self.discord = line.endswith("on")
                log.info("Discord %s", "separado em faixa própria" if self.discord else "fechado")
                self._notify()
            elif line.startswith("log "):
                log.warning("captura de som: %s", line[4:])
            else:
                replies.put(line)

    @property
    def alive(self) -> bool:
        return bool(self.proc and self.proc.poll() is None)

    def cmd(self, text: str, timeout: float = 10.0) -> str:
        with self.lock:
            if not self.alive:
                raise RuntimeError("a captura de som não está rodando")
            while not self.replies.empty():
                self.replies.get_nowait()
            self.proc.stdin.write(text + "\n")
            self.proc.stdin.flush()
            try:
                return self.replies.get(timeout=timeout)
            except queue.Empty:
                raise RuntimeError("a captura de som não respondeu") from None

    def apply(self) -> None:
        """Manda para o processo o que vale agora (só o que mudou)."""
        if not self.owners:
            return
        if not self.alive:
            self._spawn()
        want = {"keep": max(o["keep"] for o in self.owners.values()),
                "mic": self.mic,
                "games": any(o["games"] for o in self.owners.values())}
        for key, val in want.items():
            if self.sent.get(key, object()) == val:
                continue
            text = {"keep": lambda v: f"keep {v}", "mic": lambda v: f"mic {'-' if v is None else v}",
                    "games": lambda v: f"games {int(v)}"}[key](val)
            r = self.cmd(text)
            if not r.startswith("ok"):
                raise RuntimeError(r)
            self.sent[key] = val

    def _notify(self) -> None:
        for o in list(self.owners.values()):
            try:
                o["notify"]()
            except Exception:  # noqa: BLE001
                pass

    def _watch(self) -> None:
        """Se o processo cair com alguém usando, reabre e manda de novo o que cada um pediu."""
        while not self.closing:
            time.sleep(1.0)
            if self.closing or not self.owners or self.alive:
                continue
            log.warning("captura de som caiu (código %s); reabrindo",
                        self.proc.returncode if self.proc else "?")
            try:
                with self.pool.lock:
                    self.apply()
            except Exception:  # noqa: BLE001
                log.exception("não reabriu a captura de som")
            self._notify()

    def close(self) -> None:
        self.closing = True
        p, self.proc = self.proc, None
        if p and p.poll() is None:
            try:
                p.stdin.write("quit\n")
                p.stdin.flush()
                p.wait(2)
            except Exception:  # noqa: BLE001
                p.kill()
        self.lv = {"buf": 0.0, "pc": -120.0, "mic": -120.0}
        self.game, self.discord = "", False


class Pool:
    def __init__(self) -> None:
        self.hubs: list[Hub] = []
        self.lock = threading.RLock()

    def hub_of(self, owner: str) -> Hub | None:
        return next((h for h in self.hubs if owner in h.owners), None)

    def join(self, owner: str, keep: float, mic: str | None, games: bool, notify: Callable[[], None]) -> Hub:
        """Entra (ou atualiza o pedido) e devolve o processo que atende. Pode trocar de processo se o mic mudou
        e não bate mais com quem divide o processo atual."""
        with self.lock:
            want = {"keep": int(round(keep)), "mic": mic, "games": bool(games), "notify": notify}
            hub = self.hub_of(owner)
            shared = next((h for h in self.hubs if h is not hub and h.owners and h.fits(owner, mic)), None)
            if hub and (not hub.fits(owner, mic) or (shared and len(hub.owners) == 1)):
                self.leave(owner)                      # mic não bate mais, ou dá para voltar a dividir
                hub = None
            if hub is None:
                hub = next((h for h in self.hubs if h.fits(owner, mic)), None)
                if hub is None:
                    hub = Hub(self)
                    self.hubs.append(hub)
            hub.owners[owner] = want
            try:
                hub.apply()
            except Exception:
                hub.owners.pop(owner, None)
                if not hub.owners:
                    hub.close()
                    self.hubs.remove(hub)
                raise
            return hub

    def leave(self, owner: str) -> None:
        with self.lock:
            hub = self.hub_of(owner)
            if not hub:
                return
            del hub.owners[owner]
            if not hub.owners:
                hub.close()
                self.hubs.remove(hub)
            else:
                try:
                    hub.apply()                        # ex.: os Clipes saíram: para de separar jogo/Discord
                except Exception:  # noqa: BLE001
                    log.debug("apply ao sair", exc_info=True)


pool = Pool()
