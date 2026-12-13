"""Faxina honesta: o que dá para limpar, quanto ocupa e o que acontece depois. Sem administrador, sem mágica.

Regras:
- só apaga DENTRO das pastas listadas aqui; nunca segue atalho/junção para fora (pula "reparse points");
- arquivo em uso fica (o Windows não deixa apagar) e entra na conta "em uso" do relatório;
- temporários: só os com mais de 1 dia sem mudar (os novos podem estar sendo usados agora);
- clipes e replays antigos vão para a Lixeira (dá para recuperar); o resto é cache/temporário, apagado de vez;
- Discord e FiveM: só com eles fechados (apagar cache de programa aberto pode estragar o cache dele).
"""
from __future__ import annotations

import ctypes
import logging
import os
import stat
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

log = logging.getLogger("katana.cleanup")

DAY = 86400.0


@dataclass
class Item:
    id: str
    name: str
    what: str                         # o que é
    after: str                        # o que acontece se limpar
    roots: list[Path]
    default: bool = False
    min_age: float = 0.0              # segundos sem mudar para poder apagar
    pattern: str = "*"                # só no 1º nível da pasta (ex.: thumbcache_*.db)
    recycle: bool = False             # manda para a Lixeira em vez de apagar
    exts: tuple[str, ...] = ()        # só estes tipos de arquivo (clipes/replays)
    blocked_by: tuple[str, ...] = ()  # programas que precisam estar fechados
    logs: bool = False                # registros do Windows: nunca marcado sozinho, confirmação dupla
    # resultado da análise
    size: int = 0
    count: int = 0
    busy: str = ""                    # motivo de não dar para limpar agora (programa aberto)
    files: list[Path] = field(default_factory=list, repr=False)


def _base() -> dict[str, Path]:
    env = os.environ
    fake = env.get("KATANA_CLEAN_ROOT")             # testes: uma pasta falsa no lugar das do Windows
    if fake:
        return {k: Path(fake) / k.lower() for k in ("TEMP", "LOCAL", "ROAMING", "LOCALLOW")}
    home = Path(env.get("USERPROFILE", str(Path.home())))
    return {"TEMP": Path(env.get("TEMP") or home / "AppData" / "Local" / "Temp"),
            "LOCAL": Path(env.get("LOCALAPPDATA") or home / "AppData" / "Local"),
            "ROAMING": Path(env.get("APPDATA") or home / "AppData" / "Roaming"),
            "LOCALLOW": home / "AppData" / "LocalLow"}


SHADER_AFTER = ("Os jogos refazem esse cache sozinhos: na primeira vez depois de limpar, podem engasgar um pouco "
                "ou demorar mais para abrir. Só vale a pena se ocupa muito espaço ou depois de trocar de placa/driver.")


def build(base: dict[str, Path] | None = None, katana: dict[str, Path] | None = None) -> list[Item]:
    b = base or _base()
    L, R, LL = b["LOCAL"], b["ROAMING"], b["LOCALLOW"]
    items = [
        Item("temp", "Arquivos temporários",
             "O que programas e instaladores deixaram na pasta temporária do Windows e esqueceram.",
             "Nada: só entram os que não mudam há mais de 1 dia (os de agora ficam).",
             [b["TEMP"]], default=True, min_age=DAY),
        Item("wer", "Relatórios de erro do Windows",
             "Registros do Windows sobre programas que travaram (o que travou, quando e por quê).",
             "Não muda nada no uso do PC, mas some o histórico que ajuda a descobrir por que algo travou. "
             "Não dá para recuperar depois. Pede confirmação duas vezes.",
             [L / "Microsoft" / "Windows" / "WER" / d for d in ("ReportArchive", "ReportQueue", "Temp")], logs=True),
        Item("dx", "Cache de shaders do DirectX", "Efeitos visuais dos jogos já preparados pelo Windows.", SHADER_AFTER,
             [L / "D3DSCache"]),
        Item("nvidia", "Cache de shaders da NVIDIA", "Efeitos visuais dos jogos já preparados pelo driver NVIDIA.",
             SHADER_AFTER, [L / "NVIDIA" / "DXCache", L / "NVIDIA" / "GLCache",
                            LL / "NVIDIA" / "PerDriverVersion" / "DXCache", LL / "NVIDIA" / "PerDriverVersion" / "GLCache"]),
        Item("amd", "Cache de shaders da AMD", "Efeitos visuais dos jogos já preparados pelo driver AMD.",
             SHADER_AFTER, [L / "AMD" / d for d in ("DxCache", "DxcCache", "VkCache", "GLCache")]),
        Item("thumbs", "Miniaturas do Explorer",
             "As imagenzinhas de fotos e vídeos que o Explorer mostra nas pastas.",
             "O Explorer refaz quando você abrir as pastas (a primeira vez fica mais lenta). Boa parte fica em uso "
             "enquanto o Explorer está aberto.",
             [L / "Microsoft" / "Windows" / "Explorer"], pattern="thumbcache_*.db"),
        Item("discord", "Cache do Discord",
             "Imagens, figurinhas e vídeos que o Discord já baixou.",
             "O Discord baixa de novo o que precisar (carrega um pouco mais devagar no começo).",
             [R / app / d for app in ("discord", "discordptb", "discordcanary")
              for d in ("Cache", "Code Cache", "GPUCache")],
             blocked_by=("discord.exe", "discordptb.exe", "discordcanary.exe")),
        Item("fivem", "Cache do FiveM",
             "Arquivos baixados dos servidores de FiveM (mapas, carros, roupas).",
             "O FiveM baixa de novo o que precisar ao entrar num servidor (a primeira entrada demora mais).",
             [L / "FiveM" / "FiveM.app" / "data" / d for d in ("cache", "server-cache", "server-cache-priv")],
             blocked_by=("fivem.exe",)),
    ]
    if katana:
        items.append(Item("katana", "Sobras do Katana",
                          "Prévias de som do editor e arquivos temporários de clipes que ficaram para trás.",
                          "Nada: o Katana refaz o que precisar.",
                          [katana["preview"], katana["cliptmp"]], default=True))
        items.append(Item("old_media", "Clipes e replays com mais de 30 dias",
                          "Seus clipes (MP4) e replays (MP3) antigos do Katana.",
                          "Vão para a Lixeira: dá para recuperar de lá enquanto você não esvaziar.",
                          [katana["clips"], katana["replays"]], min_age=30 * DAY, recycle=True,
                          exts=(".mp4", ".mp3", ".wav")))
    return items


# ------------------------------------------------------------ medir
def _is_link(entry: os.DirEntry) -> bool:
    try:
        st = entry.stat(follow_symlinks=False)
    except OSError:
        return True
    return entry.is_symlink() or bool(getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _walk(root: Path, pattern: str, min_age: float, exts: tuple, now: float, stop: Callable[[], bool]):
    """Arquivos que podem sair (respeitando idade/tipo), sem sair da pasta por atalhos/junções."""
    if not root.is_dir():
        return
    if pattern != "*":
        for p in root.glob(pattern):
            try:
                st = p.stat()
                if p.is_file() and now - st.st_mtime >= min_age:
                    yield p, st.st_size
            except OSError:
                continue
        return
    todo = [root]
    while todo:
        if stop():
            return
        d = todo.pop()
        try:
            it = os.scandir(d)
        except OSError:
            continue
        with it:
            for e in it:
                if _is_link(e):
                    continue
                try:
                    if e.is_dir(follow_symlinks=False):
                        todo.append(Path(e.path))
                    elif e.is_file(follow_symlinks=False):
                        if exts and not e.name.lower().endswith(exts):
                            continue
                        st = e.stat(follow_symlinks=False)
                        if now - st.st_mtime >= min_age:
                            yield Path(e.path), st.st_size
                except OSError:
                    continue


def running(names: tuple[str, ...]) -> str:
    """Nome do programa aberto entre 'names' ("" se nenhum)."""
    if not names:
        return ""
    from ...core import procloop
    low = {n.lower() for n in names}
    for _, (_, n) in procloop.snapshot().items():
        if n.lower() in low:
            return n
    return ""


def scan(items: list[Item], progress: Callable[[Item], None] = lambda i: None,
         stop: Callable[[], bool] = lambda: False) -> None:
    now = time.time()
    for it in items:
        it.size, it.count, it.files = 0, 0, []
        it.busy = ""
        who = running(it.blocked_by)
        if who:
            it.busy = f"Feche o {who.rsplit('.', 1)[0]} para limpar"
        for root in it.roots:
            for p, size in _walk(root, it.pattern, it.min_age, it.exts, now, stop):
                it.files.append(p)
                it.size += size
                it.count += 1
        progress(it)


# ------------------------------------------------------------ Lixeira do Windows
class _SHQUERYRBINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_ulong), ("i64Size", ctypes.c_longlong), ("i64NumItems", ctypes.c_longlong)]


def recycle_bin() -> tuple[int, int]:
    """(bytes, itens) na Lixeira de todos os discos."""
    info = _SHQUERYRBINFO(ctypes.sizeof(_SHQUERYRBINFO), 0, 0)
    if ctypes.windll.shell32.SHQueryRecycleBinW(None, ctypes.byref(info)):
        return 0, 0
    return int(info.i64Size), int(info.i64NumItems)


def empty_recycle_bin() -> None:
    SHERB_NOCONFIRMATION, SHERB_NOPROGRESSUI, SHERB_NOSOUND = 0x1, 0x2, 0x4
    rc = ctypes.windll.shell32.SHEmptyRecycleBinW(None, None,
                                                   SHERB_NOCONFIRMATION | SHERB_NOPROGRESSUI | SHERB_NOSOUND)
    if rc and rc != -2147418113:              # E_UNEXPECTED = Lixeira já vazia
        raise OSError(rc, "o Windows não esvaziou a Lixeira")


# ------------------------------------------------------------ limpar
def clean(it: Item, to_recycle: Callable[[Path], None]) -> tuple[int, int, int]:
    """Apaga os arquivos medidos do item. Devolve (bytes liberados, arquivos apagados, arquivos em uso)."""
    if it.busy:
        return 0, 0, 0
    freed = done = busy = 0
    emptied: set[Path] = set()                          # pastas de onde a Faxina tirou arquivos
    allowed = [r.resolve() for r in it.roots]
    for p in it.files:
        try:
            rp = p.resolve()
            if not any(rp == r or r in rp.parents for r in allowed):
                continue                                # nunca fora das pastas do item
            st = p.stat()
            if it.min_age and time.time() - st.st_mtime < it.min_age:
                continue                                # voltou a ser usado depois da análise
            size = st.st_size
            if it.recycle:
                to_recycle(p)
            else:
                os.remove(p)
            freed += size
            done += 1
            emptied.add(p.parent)
        except FileNotFoundError:
            continue
        except Exception:  # noqa: BLE001  (em uso / sem permissão)
            busy += 1
    if not it.recycle and it.pattern == "*":
        for root in it.roots:                           # pastas que ficaram vazias (mantém a raiz)
            _drop_empty_dirs(root, it.min_age, emptied)
    return freed, done, busy


def _drop_empty_dirs(root: Path, min_age: float, emptied: set[Path]) -> None:
    """Pastas que ficaram vazias: as que a Faxina esvaziou agora, ou as já vazias e paradas há mais de min_age
    (uma pasta vazia nova pode ser de um programa aberto)."""
    if not root.is_dir():
        return
    now = time.time()
    for d, subdirs, files in os.walk(root, topdown=False):
        p = Path(d)
        if p == root:
            continue
        try:
            st = os.stat(p, follow_symlinks=False)
            if p.is_symlink() or st.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                continue
            if min_age and now - st.st_mtime < min_age and p not in emptied:
                continue
            os.rmdir(p)                                 # só sai se estiver vazia
            emptied.add(p.parent)
        except OSError:
            pass


def human(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return (f"{n:.0f} {unit}" if unit in ("B", "KB") or n >= 100 else f"{n:.1f} {unit}").replace(".", ",")
        n /= 1024
    return str(n)
