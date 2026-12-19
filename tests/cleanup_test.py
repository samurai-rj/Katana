"""Faxina honesta numa pasta FALSA (nada do seu PC é medido nem apagado), com armadilhas:
arquivo novo, junção para fora, arquivo aberto, clipes novos/antigos, programa aberto bloqueando.
Rode com:  .venv\\Scripts\\python.exe tests\\cleanup_test.py
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from katana.core import procloop  # noqa: E402,F401  (o COM no modo do Katana, antes dos módulos)
from katana.modules.cleanup import scan as sc  # noqa: E402

ok = True
T = Path(tempfile.mkdtemp(prefix="katana-clean-"))


def check(name, cond, detail=""):
    global ok
    ok &= bool(cond)
    print(("  ok  " if cond else "FALHOU"), name, ("— " + str(detail)) if detail else "", flush=True)


def mk(p: Path, size: int, age_days: float = 0) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"x" * size)
    if age_days:
        t = time.time() - age_days * 86400
        os.utime(p, (t, t))
    return p


def age(p: Path, days: float) -> None:
    t = time.time() - days * 86400
    os.utime(p, (t, t))


base = {"TEMP": T / "temp", "LOCAL": T / "local", "ROAMING": T / "roaming", "LOCALLOW": T / "locallow"}
kat = {"preview": T / "kat" / "preview", "cliptmp": T / "kat" / "clip-tmp", "clips": T / "clips", "replays": T / "replays"}

old_tmp = mk(base["TEMP"] / "velho.tmp", 1000, 3)
new_tmp = mk(base["TEMP"] / "novo.tmp", 500)
deep = mk(base["TEMP"] / "instalador" / "sub" / "a.bin", 2000, 5)
age(deep.parent, 5)
age(deep.parent.parent, 5)
precious = mk(T / "precioso" / "fotos.jpg", 777, 10)
junction = base["TEMP"] / "atalho-para-fora"
subprocess.run(["cmd", "/c", "mklink", "/J", str(junction), str(precious.parent)], capture_output=True)
locked = mk(base["TEMP"] / "aberto.log", 300, 4)
mk(base["LOCAL"] / "D3DSCache" / "x" / "shader.bin", 4000)
mk(base["LOCAL"] / "Microsoft" / "Windows" / "Explorer" / "thumbcache_256.db", 1500)
mk(base["LOCAL"] / "Microsoft" / "Windows" / "Explorer" / "outra_coisa.db", 999)
mk(base["LOCAL"] / "Microsoft" / "Windows" / "WER" / "ReportArchive" / "r1" / "Report.wer", 600)
mk(base["ROAMING"] / "discord" / "Cache" / "f_0001", 800)
old_clip = mk(kat["clips"] / "Clipe velho.mp4", 5000, 45)
new_clip = mk(kat["clips"] / "Clipe novo.mp4", 6000, 2)
other_file = mk(kat["clips"] / "anotação.txt", 50, 90)
mk(kat["preview"] / "abc.m4a", 120)

items = sc.build(base, kat)
by = {i.id: i for i in items}
# um item extra bloqueado por um programa que com certeza está aberto (este próprio Python)
blocked = sc.Item("teste", "Teste bloqueado", "", "", [base["TEMP"]], blocked_by=("python.exe",))
sc.scan(items + [blocked])

check("junção para fora existe (armadilha montada)", junction.exists())
check("temporários: só os com mais de 1 dia, sem seguir a junção",
      sorted(p.name for p in by["temp"].files) == ["a.bin", "aberto.log", "velho.tmp"], [p.name for p in by["temp"].files])
check("tamanho somado certo", by["temp"].size == 3300, by["temp"].size)
check("cache de shaders medido", by["dx"].size == 4000 and by["dx"].count == 1)
check("miniaturas: só thumbcache_*.db", [p.name for p in by["thumbs"].files] == ["thumbcache_256.db"])
check("clipes: só os antigos e só vídeo/áudio", [p.name for p in by["old_media"].files] == ["Clipe velho.mp4"],
      [p.name for p in by["old_media"].files])
check("programa aberto bloqueia o item", blocked.busy.startswith("Feche o python"), blocked.busy)
check("pasta que não existe = vazio, sem erro", by["fivem"].count == 0 and by["amd"].count == 0)

recycled = []
fh = open(locked, "rb")                       # em uso: o Windows não deixa apagar
try:
    f1, d1, b1 = sc.clean(by["temp"], recycled.append)
finally:
    fh.close()
check("limpa temporários velhos", not old_tmp.exists() and not deep.exists())
check("arquivo novo fica", new_tmp.exists())
check("arquivo em uso fica e é contado", locked.exists() and b1 == 1, (f1, d1, b1))
check("NADA fora da pasta foi tocado (junção)", precious.exists() and precious.read_bytes() == b"x" * 777)
check("relatório: bytes e arquivos apagados", f1 == 3000 and d1 == 2, (f1, d1))
check("pastas vazias antigas saem", not (base["TEMP"] / "instalador").exists())
f2, d2, b2 = sc.clean(by["old_media"], recycled.append)
check("clipes antigos vão para a Lixeira (função de recuperar), novos ficam",
      recycled == [old_clip] and new_clip.exists() and other_file.exists(), recycled)
f3, _, _ = sc.clean(blocked, recycled.append)
check("item bloqueado não apaga nada", f3 == 0 and new_tmp.exists())
# arquivo que voltou a ser usado entre analisar e limpar
again = mk(base["TEMP"] / "volta.tmp", 100, 3)
sc.scan([by["temp"]])
again.write_bytes(b"y" * 100)                 # mexeu agora
sc.clean(by["temp"], recycled.append)
check("arquivo que voltou a ser usado depois da análise fica", again.exists())
check("tamanho legível", sc.human(1536) == "2 KB" and sc.human(5 * 2**30) == "5,0 GB", (sc.human(1536), sc.human(5 * 2**30)))
check("Lixeira do Windows: só leitura do tamanho", isinstance(sc.recycle_bin(), tuple))

subprocess.run(["cmd", "/c", "rmdir", str(junction)], capture_output=True)

# ------------------------------------------------------------ a corrida da auditoria (scan.py, apagar)
# Entre conferir o caminho e apagar, outro programa troca uma pasta de dentro da limpeza por uma junção para fora.
# A troca acontece na conferência de idade (time.time), que vem logo depois da conferência do caminho.
outside = mk(T / "precioso2" / "vitima.bin", 321, 10)
swap_dir = base["TEMP"] / "troca"
inside = mk(swap_dir / "vitima.bin", 321, 10)
race = sc.Item("troca", "Teste da troca", "", "", [base["TEMP"]], min_age=1)
race.files = [inside]


class _SwapClock:
    def __init__(self):
        self.done = False

    def time(self):
        if not self.done:
            self.done = True
            os.rename(swap_dir, base["TEMP"] / "troca-original")
            subprocess.run(["cmd", "/c", "mklink", "/J", str(swap_dir), str(outside.parent)], capture_output=True)
        return time.time()


real_time = sc.time
sc.time = _SwapClock()
try:
    sc.clean(race, recycled.append)
finally:
    sc.time = real_time
check("troca armada (a pasta virou junção para fora no meio da limpeza)",
      bool(os.stat(swap_dir, follow_symlinks=False).st_file_attributes & 0x400))
check("corrida: arquivo FORA da limpeza não é apagado mesmo com a troca no meio",
      outside.exists() and outside.read_bytes() == b"x" * 321)
subprocess.run(["cmd", "/c", "rmdir", str(swap_dir)], capture_output=True)

# ------------------------------------------------------------ o módulo inteiro (Analisar -> marcar -> Limpar)
print("\n— módulo —")
M = Path(tempfile.mkdtemp(prefix="katana-clean-mod-"))
os.environ["KATANA_CLEAN_ROOT"] = str(M / "win")
os.environ["KATANA_CLEAN_FAKE"] = "1"
os.environ["KATANA_DATA"] = str(M / "data")
for k, d in (("KATANA_CLIPS", "clips"), ("KATANA_REPLAYS", "replays"), ("KATANA_CLIPBUF", "local/Katana/clipbuf")):
    os.environ[k] = str(M / d)
import importlib  # noqa: E402
from katana.core import paths  # noqa: E402
importlib.reload(paths)
from katana.core.config import Config  # noqa: E402
from katana.modules.cleanup import Cleanup  # noqa: E402

mk(M / "win" / "temp" / "lixo.tmp", 2048, 3)
mk(M / "win" / "local" / "D3DSCache" / "s.bin", 4096)
keep_new = mk(M / "win" / "temp" / "agora.tmp", 10)
changes = []
m = Cleanup(Config(), lambda: changes.append(1))
fora = [str(r) for it in __import__("katana.modules.cleanup.scan", fromlist=["x"]).build(katana=m._katana_dirs())
        for r in it.roots if M not in r.parents]
if fora:                                       # trava: o teste NUNCA pode olhar pastas de verdade
    print("ABORTADO: pasta real no teste:", fora)
    sys.exit(2)
m.start()
check("antes de analisar: não mediu nada nem apagou nada", not m.items and "Analisar" in m.status()[0])


def wait(fn, secs=10.0):
    t = time.time()
    while time.time() - t < secs:
        if fn():
            return True
        time.sleep(0.05)
    return False


m.set_setting("scan", True)
check("Analisar mede em segundo plano", wait(lambda: m.items and not m.scanning))
v = m.settings()[0]["value"]
rows = {r["id"]: r for r in v["rows"]}
check("temporários marcados por padrão, shaders não", rows["temp"]["checked"] and not rows["dx"]["checked"])
check("tamanhos certos", rows["temp"]["size"] == 2048 and rows["dx"]["size"] == 4096, (rows["temp"]["size"], rows["dx"]["size"]))
check("Lixeira desmarcada e avisada como 'apaga de vez'", not rows["recycle"]["checked"] and rows["recycle"].get("permanent"))
check("explica cada item (o que é / o que acontece)", all(r["what"] and r["after"] for r in v["rows"]))
check("lista o que NÃO faz (registro, RAM...)", len(v["nots"]) >= 3)
check("selecionado = só o marcado", v["selected"] == 2048, v["selected"])
m.set_setting("toggle", {"id": "dx", "on": True})
check("marcar soma no total", m.settings()[0]["value"]["selected"] == 2048 + 4096)
try:
    m.set_setting("toggle", {"id": "../etc", "on": True})
    check("item que não existe é recusado", False)
except KeyError:
    check("item que não existe é recusado", True)
check("marcações ficam salvas", m.cfg["checked"].get("dx") is True)
m.set_setting("clean", True)
check("Limpar apaga só o marcado", wait(lambda: not m.cleaning and "Liberou" in m.report and not m.scanning),
      m.report)
check("relatório diz quanto liberou", m.report.startswith("Liberou 6 KB (2 arquivos)"), m.report)
check("arquivo novo ficou", keep_new.exists())
check("depois de limpar, mede de novo (tudo zerado)",
      {r["id"]: r["size"] for r in m.settings()[0]["value"]["rows"]}.get("temp") == 0)
# ---- registros do Windows: nunca marcados sozinhos, confirmação dupla, nunca salvos
wer = mk(M / "win" / "local" / "Microsoft" / "Windows" / "WER" / "ReportArchive" / "r1" / "Report.wer", 700)
m.set_setting("scan", True)
wait(lambda: not m.scanning and m.items)
rows = {r["id"]: r for r in m.settings()[0]["value"]["rows"]}
check("relatórios de erro: desmarcados e marcados como registro", not rows["wer"]["checked"] and rows["wer"]["logs"]
      and rows["wer"]["size"] == 700, rows["wer"])


def refused(fn) -> bool:
    try:
        fn()
        return False
    except PermissionError:
        return True


check("marcar registro sem confirmação é recusado", refused(lambda: m.set_setting("toggle", {"id": "wer", "on": True}))
      and "wer" not in m._logs_on)
m.set_setting("toggle", {"id": "wer", "on": True, "confirmed": True})
check("com a 1ª confirmação, marca", m.settings()[0]["value"]["selected"] >= 700)
check("registro marcado NÃO fica salvo na configuração", "wer" not in m.cfg.get("checked", {}))
check("limpar sem a 2ª confirmação é recusado e não apaga", refused(lambda: m.set_setting("clean", True)) and wer.exists())
m.set_setting("clean", {"logs_ok": True})
check("com as 2 confirmações, apaga", wait(lambda: not m.cleaning and not m.scanning and not wer.exists()), m.report)
check("depois de limpar, volta desmarcado",
      not {r["id"]: r for r in m.settings()[0]["value"]["rows"]}["wer"]["checked"])
m2 = Cleanup(Config(), lambda: None)          # Katana aberto de novo: nunca vem marcado
m2.items = m.items
check("ao abrir de novo, registro desmarcado", not m2._is_on("wer", False))
m.stop()

print("\nRESULTADO:", "OK" if ok else "FALHOU")
sys.exit(0 if ok else 1)
