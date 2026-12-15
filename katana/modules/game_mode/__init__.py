"""Modo Jogo: quando um jogo abre em tela cheia, prepara o Katana do seu jeito e desfaz tudo quando ele fecha.

O que ele faz (só o que você escolheu):
- troca para um Perfil de Áudio (e volta para o som de antes);
- liga o Overlay de FPS e/ou os Clipes (e desliga só o que ele mesmo ligou);
- PAUSA os programas que você escolher (o "suspender processo" do Windows: congela e volta de onde parou) e mostra
  quanto de CPU eles usavam. Quando o jogo fecha, retoma todos.

O jogo "acaba" quando o PROCESSO dele fecha (Alt+Tab não desfaz nada). Se você mexer no som durante o jogo,
o Modo Jogo respeita: não volta o som por cima da sua mudança. Se o Katana cair no meio de um jogo, o que
ficou pendente é desfeito na próxima vez que ele abrir.
"""
from __future__ import annotations

import contextlib
import logging
import re
import threading
import time

from ...core import notify, suspend
from ...core.modules import Module

log = logging.getLogger("katana.gamemode")

POLL = 2.0
RETRY = 30.0                       # segundos entre tentativas de retomar um programa que não voltou
ACTIONS = (("fps_overlay", "overlay", "Overlay de FPS"), ("clips", "clips", "Clipes"))


def game_key(exe: str) -> str:
    """Nome estável do jogo: 'FiveM_b3889_GTAProcess.exe' -> 'fivem_gtaprocess.exe' (a versão muda)."""
    return re.sub(r"_b\d+", "", exe.lower())


def pretty(exe: str) -> str:
    n = re.sub(r"_b\d+", "", exe)
    n = re.sub(r"\.exe$", "", n, flags=re.I)
    if n.lower() == "fivem_gtaprocess":
        return "FiveM"
    return n.replace("_", " ")


def _detect(known: set[str], off: set[str]):
    """(pid, exe) do jogo aberto, ou None. Não precisa estar na frente: dá para ligar o Modo Jogo com o jogo já
    aberto e você no Discord. Ordem: jogo em primeiro plano; jogo já conhecido (da lista) com o processo aberto;
    qualquer janela de jogo em tela cheia aberta. Jogos desligados na lista são pulados."""
    from ...core import procloop
    fg = procloop.foreground_game()
    if fg and game_key(fg[1]) not in off:
        return fg
    if known:
        for pid, (_, name) in procloop.snapshot().items():
            k = game_key(name)
            if k in known and k not in off:
                return pid, name
    for pid, name in procloop.fullscreen_games():
        if game_key(name) not in off:
            return pid, name
    return None


def _fmt_mem(b: float) -> str:
    return f"{b / 2**30:.1f} GB".replace(".", ",") if b >= 2**30 else f"{b / 2**20:.0f} MB"


def _app_name(exe: str) -> str:
    return re.sub(r"\.exe$", "", exe, flags=re.I)


def _join(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " e " + names[-1]


def _alive(pid: int) -> bool:
    import psutil
    try:
        return psutil.Process(pid).is_running() and psutil.Process(pid).status() != psutil.STATUS_ZOMBIE
    except psutil.Error:
        return False


class GameMode(Module):
    id = "game_mode"
    name = "Modo Jogo"
    desc = ("Quando um jogo abre em tela cheia, pausa os programas que você escolher, troca o perfil de áudio e liga "
            "o Overlay e os Clipes. Quando o jogo fecha, volta tudo como estava.")
    icon = "gamepad"
    category = "game"
    hint = ("Só pausa o que você escolher: programas do Windows, o jogo e o launcher dele nunca são pausados. "
            "Tudo é retomado quando o jogo fecha.")
    tray_label = "Modo Jogo"

    detect = staticmethod(_detect)     # testes trocam por um jogo de mentira
    alive = staticmethod(_alive)

    def __init__(self, *a) -> None:
        super().__init__(*a)
        self.session: dict | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.RLock()
        self.last = ""                 # resumo do último jogo (status)
        self._apps_cache: tuple[float, list] = (0.0, [])
        self._retry_at = 0.0           # próxima tentativa de retomar o que falhou

    # ------------------------------------------------------------ opções
    def _opt(self, key, default):
        return self.cfg.get(key, default)

    def _games(self) -> dict:
        return self.cfg.setdefault("games", {})

    def _profiles(self) -> list[dict]:
        ap = self.registry and self.registry.modules.get("audio_profiles")
        return list(ap.profiles) if ap else []

    def _profile_for(self, key: str) -> str:
        g = self._games().get(key, {})
        pid = g.get("profile", "default")
        if pid == "default":
            pid = self._opt("profile", "")
        return pid if any(p["id"] == pid for p in self._profiles()) else ""

    # ------------------------------------------------------------ ciclo de vida
    def start(self) -> None:
        self._stop.clear()
        self._recover()
        self._thread = threading.Thread(target=self._loop, name="game-mode", daemon=True)
        self._thread.start()

    def _locks(self):
        """Sempre na mesma ordem: registro e depois o Modo Jogo (quem desliga o módulo já segura o registro)."""
        stack = contextlib.ExitStack()
        if self.registry:
            stack.enter_context(self.registry._lock)
        stack.enter_context(self._lock)
        return stack

    def stop(self) -> None:
        self._stop.set()                                # a thread para sozinha (não espera: evita travar)
        self._thread = None
        self._end("Modo Jogo desligado")

    def _loop(self) -> None:
        while not self._stop.wait(POLL):
            try:
                self.tick()
            except Exception:  # noqa: BLE001
                log.exception("modo jogo: falhou")

    def tick(self) -> None:
        with self._locks():
            if self._stop.is_set():
                return
            if self.session:
                if not self.alive(self.session["pid"]):
                    self._end(f"{self.session['name']} fechou")
                return
            p = self.cfg.get("pending")
            if p and p.get("paused") and time.monotonic() >= self._retry_at:
                self._end("tentando retomar de novo")   # retomar falhou antes: tenta de novo
                return
            games = self._games()
            off = {k for k, v in games.items() if not v.get("on", True)}
            g = self.detect(set(games) - off, off)
            if not g:
                return
            pid, exe = g
            key = game_key(exe)
            if key not in games:
                games[key] = {"name": pretty(exe), "on": True, "profile": "default", "first": time.time()}
                self.config.save()
            if not games[key].get("on", True):
                return
            self._begin(pid, key, games[key]["name"])

    # ------------------------------------------------------------ entrar / sair
    def _begin(self, pid: int, key: str, name: str) -> None:
        s = {"pid": pid, "key": key, "name": name, "since": time.time(), "turned_on": [], "audio": None,
             "applied": None, "notes": [], "paused": [], "paused_info": [], "paused_text": "", "pause_fail": []}
        self.session = s
        reg = self.registry
        for mid, opt, label in ACTIONS:
            m = reg and reg.modules.get(mid)
            if not (m and self._opt(opt, mid == "fps_overlay")):
                continue
            if m.running or m.cfg.get("enabled"):
                continue                                # já estava ligado: não é do Modo Jogo desligar depois
            reg.set_enabled(mid, True)
            if m.running:
                s["turned_on"].append(mid)
                s["notes"].append(label)
            else:
                log.warning("modo jogo: %s não ligou: %s", mid, m.error)
        prof = self._profile_for(key)
        if prof:
            ap = reg.modules["audio_profiles"]
            try:
                before = ap.refresh()
                if not before:
                    raise RuntimeError(ap.last_error or "não li o som atual")
                ap.apply(prof, quiet=True)
                s["audio"] = {k: before.get(k) for k in ("default_out", "default_in", "comm_out", "comm_in",
                                                         "vol_out", "vol_in")}
                s["applied"] = {k: ap.state.get(k) for k in ("default_out", "default_in", "vol_out", "vol_in")}
                s["notes"].append(next(p["name"] for p in ap.profiles if p["id"] == prof))
            except Exception as e:  # noqa: BLE001
                log.warning("modo jogo: perfil não aplicado: %s", e)
                s["notes"].append("perfil não trocou")
        stuck = [e for e in (self.cfg.get("pending") or {}).get("paused") or []]   # de antes, que não voltaram
        self._pause_apps(s)
        s["paused"] += [e for e in stuck if all(e["pid"] != x["pid"] for x in s["paused"])]
        self.cfg["pending"] = {k: s[k] for k in ("name", "turned_on", "audio", "applied", "paused")}
        self.config.flush()                             # na hora: se o Katana cair agora, dá para desfazer
        if s["paused"]:
            notify.show(f"Modo Jogo ({name}): {s['paused_text']}")
        log.info("modo jogo: entrou (%s, pid %s): %s", name, pid, ", ".join(s["notes"]) or "nada a fazer")
        self.notify_changed()

    def _end(self, why: str) -> None:
        with self._locks():
            s = self.session or self.cfg.get("pending")
            if not s:
                return
            reg = self.registry
            undone = []
            back = self._resume(s)
            if back:
                undone.append(_join(back))
            for mid in s.get("turned_on", []):
                m = reg and reg.modules.get(mid)
                if m and (m.running or m.cfg.get("enabled")):
                    reg.set_enabled(mid, False)
                    undone.append(m.name)
            kept = ""
            if s.get("audio") and reg:
                ap = reg.modules["audio_profiles"]
                try:
                    now = ap.refresh()
                    a, prev = s.get("applied") or {}, s["audio"]
                    same = all(now.get(k) == a.get(k) for k in ("default_out", "default_in")) and all(
                        a.get(k) is None or now.get(k) is None or abs(now[k] - a[k]) <= 2 for k in ("vol_out", "vol_in"))
                    if same:
                        ap.state = ap.dev.call({"cmd": "apply", "out": prev.get("default_out"),
                                                "in": prev.get("default_in"), "comm": False,
                                                "comm_out": prev.get("comm_out"), "comm_in": prev.get("comm_in"),
                                                "vol_out": prev.get("vol_out"), "vol_in": prev.get("vol_in")})
                        ap.state_at = time.monotonic()
                        undone.append("som de antes")
                        ap.notify_changed()
                    else:
                        kept = "você mudou o som durante o jogo: ficou como você deixou"
                except Exception as e:  # noqa: BLE001
                    kept = f"não voltei o som ({e})"
                    log.warning("modo jogo: %s", kept)
            left = s.get("paused") or []
            if left:                                    # não retomou: continua anotado (tick tenta de novo; e ao abrir)
                self.cfg["pending"] = {"name": s.get("name", ""), "turned_on": [], "audio": None, "applied": None,
                                       "paused": left, "retry": True}
                self._retry_at = time.monotonic() + RETRY
                if not s.get("retry"):
                    names = _join(sorted({_app_name(e["name"]) for e in left}))
                    notify.show(f"Modo Jogo: não consegui retomar {names}. Vou tentar de novo sozinho; "
                                "se continuar travado, feche e abra o programa.")
            else:
                self.cfg.pop("pending", None)
            self.config.flush()
            self.session = None
            self.last = f"{why}: " + (("voltou " + ", ".join(undone)) if undone else "nada para desfazer") + \
                (f" · {kept}" if kept else "")
            log.info("modo jogo: saiu: %s", self.last)
            if back:
                notify.show(f"Modo Jogo: {_join(back)} {'voltou' if len(back) == 1 else 'voltaram'}")
        self.notify_changed()

    def _recover(self) -> None:
        """O Katana caiu no meio de um jogo: desfaz o que ficou (o jogo pode até continuar aberto: aí recomeça)."""
        if self.cfg.get("pending"):
            log.info("modo jogo: desfazendo o que ficou da última vez")
            self._end("Katana fechou durante o jogo")

    # ------------------------------------------------------------ pausar programas
    def _family_block(self, exe: str) -> str:
        """O jogo e o que é dele (launcher, navegador interno...) nunca são pausados."""
        n = exe.lower()
        for k in self._games():
            head = re.split(r"[_.\-]", k)[0]
            if len(head) >= 3 and n.startswith(head):
                return "é parte de um jogo da lista"
        return ""

    def _pause_apps(self, s: dict) -> None:
        picks = {x.lower() for x in self.cfg.get("pause", [])}
        if not picks:
            return
        import psutil
        from ...core import procloop
        snap = procloop.snapshot()
        family = {s["pid"]} | set(procloop.ancestors(s["pid"], snap=snap)) | set(procloop.children(s["pid"], snap))
        head = re.split(r"[_.\-]", s["key"])[0]
        targets: dict[str, list] = {}
        for pid, (_, name) in snap.items():
            n = name.lower()
            if n not in picks or pid in family or suspend.blocked(n) or (len(head) >= 3 and n.startswith(head)):
                continue
            try:
                pr = psutil.Process(pid)
                targets.setdefault(n, []).append((pr, pr.create_time(), pr.cpu_times()))
            except psutil.Error:
                continue
        if not targets:
            return
        t0 = time.monotonic()
        time.sleep(0.5)                                 # mede quanto de CPU eles usam AGORA (antes de pausar)
        dt = time.monotonic() - t0
        ncpu = psutil.cpu_count() or 1
        # anota ANTES de pausar: se o Katana cair no meio, a próxima abertura retoma
        s["paused"] = [{"pid": pr.pid, "name": n, "ct": ct} for n, lst in targets.items() for pr, ct, _ in lst]
        self.cfg["pending"] = {k: s[k] for k in ("name", "turned_on", "audio", "applied", "paused")}
        self.config.flush()
        done, info, fails = [], [], []
        for n, lst in targets.items():
            cpu = mem = 0.0
            ok = 0
            why = ""
            for pr, ct, before in lst:
                try:
                    now = pr.cpu_times()
                    cpu += (now.user + now.system - before.user - before.system) / dt / ncpu * 100
                    mem += pr.memory_info().rss
                except psutil.Error:
                    pass
                try:
                    suspend.suspend(pr.pid)
                    done.append({"pid": pr.pid, "name": n, "ct": ct})
                    ok += 1
                except Exception as e:  # noqa: BLE001
                    why = str(e)
            if ok:
                info.append({"name": _app_name(n), "count": ok, "cpu": round(cpu, 1), "mem": _fmt_mem(mem)})
            if why and not ok:
                fails.append(f"{_app_name(n)} ({why})")
        s["paused"], s["paused_info"], s["pause_fail"] = done, info, fails
        if info:
            cpu = sum(i["cpu"] for i in info)
            s["paused_text"] = f"pausou {_join([i['name'] for i in info])} (−{cpu:.1f}% de CPU)".replace(".", ",")
        if fails:
            s["notes"].append("não pausou " + _join(fails))
        log.info("modo jogo: pausou %s; falhou %s", info, fails)

    def _resume(self, s: dict) -> list[str]:
        """Retoma o que o Modo Jogo pausou (só o MESMO processo: confere a hora em que ele abriu).
        O que não deu para retomar FICA em s["paused"]: quem chamou anota e tenta de novo depois."""
        import psutil
        back, left = [], []
        for e in s.get("paused") or []:
            try:
                pr = psutil.Process(e["pid"])
                if abs(pr.create_time() - e["ct"]) > 1:
                    continue                            # é outro programa que pegou o mesmo número
                suspend.resume(e["pid"])
                nm = _app_name(e["name"])
                if nm not in back:
                    back.append(nm)
            except psutil.NoSuchProcess:
                continue
            except Exception as ex:  # noqa: BLE001
                log.warning("modo jogo: não retomou %s (%s): %s", e["name"], e["pid"], ex)
                left.append(e)
        s["paused"] = left
        if back:
            log.info("modo jogo: retomou %s", back)
        return back

    def _apps_view(self) -> dict:
        import psutil
        now = time.monotonic()
        if now - self._apps_cache[0] > 5:
            groups: dict[str, dict] = {}
            for pr in psutil.process_iter(["name", "exe", "memory_info"]):
                try:
                    n = (pr.info["name"] or "").lower()
                    exe = pr.info["exe"] or ""
                    if not n.endswith(".exe") or not exe:      # sem caminho = de outra conta/do sistema
                        continue
                    g = groups.setdefault(n, {"exe": n, "count": 0, "mem": 0, "path": exe})
                    g["count"] += 1
                    g["mem"] += pr.info["memory_info"].rss if pr.info["memory_info"] else 0
                except (psutil.Error, AttributeError):
                    continue
            self._apps_cache = (now, list(groups.values()))
        running = {g["exe"]: g for g in self._apps_cache[1]}
        picks = [x.lower() for x in self.cfg.get("pause", [])]
        paused_now = {i["name"].lower() + ".exe": i for i in (self.session or {}).get("paused_info", [])} \
            if self.session and self.session.get("paused") else {}
        picked = []
        for exe in picks:
            g = running.get(exe)
            picked.append({"exe": exe, "name": _app_name(exe), "running": bool(g),
                           "info": f"aberto · {g['count']} processo{'s' if g['count'] != 1 else ''} · {_fmt_mem(g['mem'])}"
                           if g else "fechado agora",
                           "paused": exe in paused_now, "warn": suspend.WARN.get(exe, "")})
        options = []
        for g in sorted(running.values(), key=lambda g: -g["mem"]):
            if g["exe"] in picks or suspend.blocked(g["exe"], g["path"]) or self._family_block(g["exe"]):
                continue
            options.append({"exe": g["exe"], "label": f"{_app_name(g['exe'])} · {_fmt_mem(g['mem'])}"})
        sess = self.session or {}
        return {"picked": picked, "options": options[:60],
                "now": [{"name": i["name"], "text": f"{i['count']} processo{'s' if i['count'] != 1 else ''}, "
                         f"{str(i['cpu']).replace('.', ',')}% de CPU, {i['mem']} parados"}
                        for i in sess.get("paused_info", [])] if sess.get("paused") else [],
                "fails": sess.get("pause_fail", []) if sess else [],
                "early": bool(sess and not sess.get("paused") and "antes do fim" in sess.get("paused_text", ""))}

    def tray_items(self) -> list[tuple]:
        if not (self.session and self.session.get("paused")):
            return []
        names = _join([i["name"] for i in self.session["paused_info"]])
        return [(f"Retomar {names} agora", lambda: self.registry.set_setting(self.id, "resume_now", True), False)]

    # ------------------------------------------------------------ tela
    def status(self):
        if not self.running:
            return "Desligado", "off"
        if self.session:
            mins = int((time.time() - self.session["since"]) // 60)
            parts = list(self.session["notes"])
            if self.session["paused_text"]:
                parts.insert(0, self.session["paused_text"])
            what = " · ".join(parts) or "nada para trocar"
            return f"Jogando {self.session['name']} há {mins} min · {what}", "ok"
        if self.last:
            return f"Esperando um jogo · {self.last}", "ok"
        return "Esperando um jogo em tela cheia", "ok"

    def settings(self) -> list[dict]:
        profs = self._profiles()
        opts = [{"value": "", "label": "Não trocar"}] + [{"value": p["id"], "label": p["name"]} for p in profs]
        cur = self._opt("profile", "")
        if cur and not any(p["id"] == cur for p in profs):
            cur = ""
        games = []
        for key, g in sorted(self._games().items(), key=lambda kv: -kv[1].get("first", 0)):
            games.append({"key": key, "name": g.get("name") or key, "on": g.get("on", True),
                          "profile": g.get("profile", "default"),
                          "playing": bool(self.session and self.session["key"] == key)})
        return [
            {"key": "profile", "label": "Perfil de áudio ao jogar", "type": "select", "value": cur, "options": opts},
            {"key": "overlay", "label": "Ligar o Overlay de FPS", "type": "bool", "value": self._opt("overlay", True)},
            {"key": "clips", "label": "Ligar os Clipes (gravar)", "type": "bool", "value": self._opt("clips", False)},
            {"key": "apps", "label": "Pausar durante o jogo", "type": "apps", "value": self._apps_view()},
            {"key": "games", "label": "Jogos", "type": "games", "value": games,
             "profiles": [{"value": "default", "label": "Igual ao de cima"}] + opts},
        ]

    def set_setting(self, key: str, value) -> None:
        if key == "profile":
            v = str(value or "")
            if v and not any(p["id"] == v for p in self._profiles()):
                raise ValueError("Esse perfil não existe mais")
            self.cfg["profile"] = v
        elif key in ("overlay", "clips"):
            self.cfg[key] = bool(value)
        elif key == "game":
            g = self._games().get(str(value.get("key")))
            if g is None:
                raise KeyError(value.get("key"))
            if "on" in value:
                g["on"] = bool(value["on"])
            if "profile" in value:
                v = str(value["profile"] or "")
                if v not in ("", "default") and not any(p["id"] == v for p in self._profiles()):
                    raise ValueError("Esse perfil não existe mais")
                g["profile"] = v
        elif key == "app_add":
            exe = str(value or "").lower()
            if not exe.endswith(".exe"):
                raise ValueError("Programa inválido")
            why = suspend.blocked(exe) or self._family_block(exe)
            if why:
                raise ValueError(f"Não dá para pausar {_app_name(exe)}: {why}")
            picks = self.cfg.setdefault("pause", [])
            if exe not in picks:
                if len(picks) >= 20:
                    raise ValueError("No máximo 20 programas")
                picks.append(exe)
            self._apps_cache = (0.0, [])
        elif key == "app_remove":
            exe = str(value or "").lower()
            self.cfg["pause"] = [x for x in self.cfg.get("pause", []) if x != exe]
            self._apps_cache = (0.0, [])
        elif key == "resume_now":
            with self._locks():
                if self.session and self.session["paused"]:
                    back = self._resume(self.session)
                    self.session["paused_text"] = f"retomou {_join(back)} antes do fim" if back else ""
                    if self.cfg.get("pending"):
                        self.cfg["pending"]["paused"] = list(self.session["paused"])   # o que falhou continua
                        self.config.flush()
        elif key == "forget":
            k = str(value)
            if self.session and self.session["key"] == k:
                raise ValueError("Esse jogo está aberto agora")
            self._games().pop(k, None)
        else:
            raise KeyError(key)
