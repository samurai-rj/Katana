"""Modo Jogo com um jogo de mentira (nenhuma janela abre) e dispositivos de som de mentira (o seu som não muda).
Rode com:  .venv\\Scripts\\python.exe tests\\game_mode_test.py
"""
from __future__ import annotations

import os
import sys
import tempfile
import threading
import time
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="katana-game-"))
os.environ["KATANA_DATA"] = str(TMP / "data")
os.environ["KATANA_AUDIODEV_FAKE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from katana.core import procloop  # noqa: E402,F401  (COM no modo do Katana)
from katana.core.config import Config  # noqa: E402
from katana.core.modules import Module, Registry  # noqa: E402
from katana.modules import game_mode as gm  # noqa: E402
from katana.modules.audio_profiles import AudioProfiles  # noqa: E402

ok = True


def check(name, cond, detail=""):
    global ok
    ok &= bool(cond)
    print(("  ok  " if cond else "FALHOU"), name, ("— " + str(detail)) if detail else "", flush=True)


class Stub(Module):
    def start(self):
        self.starts = getattr(self, "starts", 0) + 1


class Overlay(Stub):
    id, name = "fps_overlay", "Overlay de FPS"


class Clips(Stub):
    id, name = "clips", "Clipes"


# ---- a detecção em si (Windows simulado): o jogo não precisa estar na frente
from katana.core import procloop as _pl  # noqa: E402
_orig = (_pl.foreground_game, _pl.snapshot, _pl.fullscreen_games)
W = {"fg": None, "procs": {}, "full": []}
_pl.foreground_game = lambda: W["fg"]
_pl.snapshot = lambda: {pid: (0, n) for pid, n in W["procs"].items()}
_pl.fullscreen_games = lambda: list(W["full"])
D = gm._detect
check("nada aberto: nenhum jogo", D(set(), set()) is None)
W["procs"] = {10: "FiveM_b3889_GTAProcess.exe", 11: "Discord.exe"}
W["full"] = [(10, "FiveM_b3889_GTAProcess.exe")]
check("jogo em tela cheia aberto, mas você no Discord: detecta", D(set(), set()) == (10, "FiveM_b3889_GTAProcess.exe"))
W["full"] = []
check("jogo conhecido pelo processo (ex.: minimizado)", D({"fivem_gtaprocess.exe"}, set()) == (10, "FiveM_b3889_GTAProcess.exe"))
check("jogo novo minimizado não conta (só a janela de tela cheia revela um jogo novo)", D(set(), set()) is None)
W["fg"] = (20, "eldenring.exe")
check("o da frente vem primeiro", D({"fivem_gtaprocess.exe"}, set()) == (20, "eldenring.exe"))
check("desligado na lista é pulado (vai para o próximo)",
      D({"fivem_gtaprocess.exe"}, {"eldenring.exe"}) == (10, "FiveM_b3889_GTAProcess.exe"))
check("FiveM desligado: ignora também pelo processo", D(set(), {"fivem_gtaprocess.exe", "eldenring.exe"}) is None)
_pl.foreground_game, _pl.snapshot, _pl.fullscreen_games = _orig

GAME = {"now": None, "alive": set()}
gm.GameMode.detect = staticmethod(lambda *a: GAME["now"])
gm.GameMode.alive = staticmethod(lambda pid: pid in GAME["alive"])


def play(pid, exe="FiveM_b3889_GTAProcess.exe"):
    GAME["now"] = (pid, exe)
    GAME["alive"].add(pid)


def alt_tab():
    GAME["now"] = None


def close(pid):
    GAME["now"] = None
    GAME["alive"].discard(pid)


cfg = Config()
reg = Registry(cfg, [Clips, AudioProfiles, Overlay, gm.GameMode])
ap: AudioProfiles = reg.modules["audio_profiles"]
g: gm.GameMode = reg.modules["game_mode"]
ov, cl = reg.modules["fps_overlay"], reg.modules["clips"]

# perfis: "Fone" (o1 50%/i1) e "Caixa" (o2 80%/i2)
ap.dev.call({"cmd": "apply", "out": "o1", "in": "i1", "comm": True, "vol_out": 50, "vol_in": 70})
ap.create("Fone")
ap.dev.call({"cmd": "apply", "out": "o2", "in": "i2", "comm": True, "vol_out": 80, "vol_in": 100})
ap.create("Caixa")
fone, caixa = ap.profiles[0]["id"], ap.profiles[1]["id"]
# som "antes do jogo": caixa, mas o dispositivo de comunicação (Discord) no fone
ap.dev.call({"cmd": "apply", "out": "o2", "in": "i2", "comm": False, "vol_out": 60, "vol_in": 100,
             "comm_out": "o1", "comm_in": "i1"})
BEFORE = {k: ap.refresh()[k] for k in ("default_out", "default_in", "comm_out", "comm_in", "vol_out", "vol_in")}


def sound():
    return {k: ap.refresh()[k] for k in BEFORE}


reg.set_enabled("game_mode", True)
reg.set_setting("game_mode", "profile", fone)
check("liga e espera um jogo", g.running and g.status()[0] == "Esperando um jogo em tela cheia", g.status())
check("Overlay ligado por padrão, Clipes não", [f["value"] for f in g.settings()[1:3]] == [True, False])

g.tick()
check("sem jogo: não faz nada", g.session is None and not ov.running)

# ---- entra no jogo
play(111)
g.tick()
check("jogo em tela cheia: entra no Modo Jogo", g.session and g.session["name"] == "FiveM", g.session)
check("liga o Overlay (estava desligado)", ov.running and ov.cfg.get("enabled"))
check("não liga os Clipes (opção desligada)", not cl.running)
check("troca para o perfil escolhido", sound()["default_out"] == "o1" and sound()["vol_out"] == 50, sound())
st = g.status()[0]
check("status diz o jogo e o que fez", st.startswith("Jogando FiveM há 0 min") and "Overlay de FPS" in st and "Fone" in st, st)
games = next(x for x in g.settings() if x["key"] == "games")["value"]
check("jogo entra na lista com nome amigável (sem a versão do FiveM)",
      [(x["key"], x["name"], x["playing"]) for x in games] == [("fivem_gtaprocess.exe", "FiveM", True)], games)
check("anotado para desfazer se o Katana cair", cfg.module("game_mode").get("pending", {}).get("turned_on") == ["fps_overlay"])

alt_tab()
g.tick()
check("Alt+Tab não desfaz nada (o jogo continua aberto)", g.session and ov.running and sound()["default_out"] == "o1")

# ---- sai do jogo
close(111)
g.tick()
check("jogo fechou: sai do Modo Jogo", g.session is None)
check("desliga o Overlay que ELE ligou", not ov.running and not ov.cfg.get("enabled"))
check("volta o som de antes (inclusive o de comunicação do Discord)", sound() == BEFORE, (sound(), BEFORE))
check("nada pendente", "pending" not in cfg.module("game_mode"))
check("status conta o que voltou", "voltou Overlay de FPS, som de antes" in g.status()[0], g.status())

# ---- o que já estava ligado fica ligado
reg.set_enabled("fps_overlay", True)
play(222)
g.tick()
check("Overlay já ligado: o Modo Jogo não assume ele", g.session["turned_on"] == [])
close(222)
g.tick()
check("ao sair, o Overlay que você ligou continua ligado", ov.running)
reg.set_enabled("fps_overlay", False)

# ---- você mexeu no som durante o jogo: respeita
play(333)
g.tick()
ap.dev.call({"cmd": "apply", "out": "o2", "in": "i1", "comm": True, "vol_out": 30})
close(333)
g.tick()
check("mudou o som no meio: não volta por cima", sound()["default_out"] == "o2" and sound()["vol_out"] == 30, sound())
check("e explica no status", "você mudou o som durante o jogo" in g.status()[0], g.status())
ap.dev.call({"cmd": "apply", "out": "o2", "in": "i2", "comm": False, "vol_out": 60, "vol_in": 100,
             "comm_out": "o1", "comm_in": "i1"})

# ---- por jogo
reg.set_setting("game_mode", "game", {"key": "fivem_gtaprocess.exe", "profile": caixa})
play(444)
g.tick()
check("perfil próprio do jogo vence o padrão", sound()["default_out"] == "o2" and sound()["vol_out"] == 80, sound())
close(444)
g.tick()
check("e volta o de antes", sound() == BEFORE)
reg.set_setting("game_mode", "game", {"key": "fivem_gtaprocess.exe", "on": False})
play(555)
g.tick()
check("jogo desligado na lista: Modo Jogo ignora", g.session is None and not ov.running)
close(555)
reg.set_setting("game_mode", "game", {"key": "fivem_gtaprocess.exe", "on": True, "profile": "default"})
play(556, "eldenring.exe")
g.tick()
check("outro jogo entra na lista sozinho", {x["name"] for x in next(x for x in g.settings() if x["key"] == "games")["value"]} == {"FiveM", "eldenring"})
try:
    reg.set_setting("game_mode", "forget", "eldenring.exe")
    check("não deixa esquecer o jogo aberto", False)
except ValueError:
    check("não deixa esquecer o jogo aberto", True)
close(556)
g.tick()
reg.set_setting("game_mode", "forget", "eldenring.exe")
check("esquecer tira da lista", [x["key"] for x in next(x for x in g.settings() if x["key"] == "games")["value"]] == ["fivem_gtaprocess.exe"])

# ---- Clipes também
reg.set_setting("game_mode", "clips", True)
play(666)
g.tick()
check("com a opção, liga os Clipes também", cl.running and ov.running)
# ---- desligar o Modo Jogo no meio do jogo desfaz
reg.set_enabled("game_mode", False)
check("desligar o Modo Jogo no meio: desfaz tudo", not cl.running and not ov.running and sound() == BEFORE)
close(666)

# ---- Katana caiu no meio do jogo: desfaz ao abrir de novo
reg.set_enabled("game_mode", True)
play(777)
g.tick()
check("(entrou de novo)", ov.running and sound()["default_out"] == "o1")
cfg2 = Config()                                       # "abre o Katana de novo" com a configuração salva
reg2 = Registry(cfg2, [Clips, AudioProfiles, Overlay, gm.GameMode])
reg2.modules["audio_profiles"].dev = ap.dev           # mesmos dispositivos de mentira
check("(ficou anotado o pendente)", bool(cfg2.module("game_mode").get("pending")))
close(777)
reg2.start_saved()
ov2 = reg2.modules["fps_overlay"]
check("Katana aberto de novo: desfaz o que ficou (Overlay e som)",
      not ov2.running and not ov2.cfg.get("enabled") and sound() == BEFORE and "pending" not in cfg2.module("game_mode"),
      (ov2.running, sound()))
reg2.stop_all()
reg.stop_all()

# ---- ligar/desligar o Modo Jogo rápido com o jogo entrando e saindo: não pode travar
gm.POLL = 0.01
reg3 = Registry(Config(), [Clips, AudioProfiles, Overlay, gm.GameMode])
reg3.modules["audio_profiles"].dev = ap.dev
play(888)
done = threading.Event()


def hammer():
    for i in range(30):
        reg3.set_enabled("game_mode", i % 2 == 0)
        time.sleep(0.02)
    reg3.set_enabled("game_mode", False)
    done.set()


threading.Thread(target=hammer, daemon=True).start()
check("liga/desliga 30x com jogo aberto sem travar", done.wait(30))
check("e no fim nada ficou ligado pelo Modo Jogo", not reg3.modules["fps_overlay"].running and sound() == BEFORE,
      sound())
close(888)
ap.dev.close()

print("\nRESULTADO:", "OK" if ok else "FALHOU")
sys.exit(0 if ok else 1)
