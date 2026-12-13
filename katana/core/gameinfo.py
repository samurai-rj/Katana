"""Nome bonito e ícone do jogo que está rodando, a partir do .exe (ex.: GTA5.exe -> "GTA V" + o ícone do jogo).

O worker de som só diz o nome do executável. Aqui achamos o arquivo do processo, lemos a descrição que o
próprio jogo grava no .exe e tiramos o ícone dele (64 px). Tudo local; fica guardado enquanto o Katana roda.
"""
from __future__ import annotations

import base64
import ctypes
import io
import logging
import threading
from ctypes import wintypes

log = logging.getLogger("katana.gameinfo")

# nomes que a descrição do .exe não resolve bem (ou que o pessoal chama de outro jeito)
KNOWN = {
    "gta5": "GTA V", "gta5_enhanced": "GTA V", "playgtav": "GTA V", "fivem": "GTA V", "ragemp": "GTA V",
    "league of legends": "League of Legends", "valorant-win64-shipping": "VALORANT", "cs2": "Counter-Strike 2",
    "r5apex": "Apex Legends", "r5apex_dx12": "Apex Legends", "fortniteclient-win64-shipping": "Fortnite",
    "rocketleague": "Rocket League", "overwatch": "Overwatch 2", "minecraft": "Minecraft", "javaw": "Minecraft",
    "eldenring": "ELDEN RING", "cod": "Call of Duty", "rdr2": "Red Dead Redemption 2", "dota2": "Dota 2",
    "robloxplayerbeta": "Roblox", "tslgame": "PUBG", "rainbowsix": "Rainbow Six Siege", "deadlock": "Deadlock",
    "marvel-win64-shipping": "Marvel Rivals", "cyberpunk2077": "Cyberpunk 2077", "witcher3": "The Witcher 3",
}
_BORING = ("launcher", "client", "game", "application", "executable", "shipping")
_cache: dict[str, dict] = {}
_lock = threading.Lock()


def _key(exe: str) -> str:
    k = exe.lower().rsplit(".", 1)[0]
    if k.startswith("fivem"):                     # FiveM_b3095_GTAProcess etc.
        return "fivem"
    return k


def _exe_path(exe: str) -> str:
    try:
        import psutil
    except ImportError:
        return ""
    low = exe.lower()
    for p in psutil.process_iter(["name", "exe"]):
        try:
            if (p.info["name"] or "").lower() == low and p.info["exe"]:
                return p.info["exe"]
        except Exception:  # noqa: BLE001
            continue
    return ""


def _describe(path: str) -> str:
    try:
        import win32api
        tr = win32api.GetFileVersionInfo(path, "\\VarFileInfo\\Translation")
        lang, cp = tr[0]
        for field in ("FileDescription", "ProductName"):
            v = win32api.GetFileVersionInfo(path, f"\\StringFileInfo\\{lang:04x}{cp:04x}\\{field}")
            v = (v or "").strip()
            if v and not any(v.lower() == b or v.lower().endswith(" " + b) for b in _BORING):
                return v
    except Exception:  # noqa: BLE001
        pass
    return ""


_dlls: tuple | None = None


def _api():
    """user32/gdi32 PRÓPRIOS, com os tipos certos (handles de 64 bits): o ctypes.windll é dividido com outros
    módulos, que mudam os argtypes de lá (aí o DrawIconEx recusava o handle)."""
    global _dlls
    if _dlls:
        return _dlls
    H, P = ctypes.c_void_p, ctypes.c_void_p
    u, g = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
    u.PrivateExtractIconsW.argtypes = [wintypes.LPCWSTR, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                       ctypes.POINTER(H), P, wintypes.UINT, wintypes.UINT]
    u.PrivateExtractIconsW.restype = wintypes.UINT
    u.GetDC.argtypes, u.GetDC.restype = [H], H
    u.ReleaseDC.argtypes = [H, H]
    u.DrawIconEx.argtypes = [H, ctypes.c_int, ctypes.c_int, H, ctypes.c_int, ctypes.c_int, wintypes.UINT, H, wintypes.UINT]
    u.DestroyIcon.argtypes = [H]
    g.CreateCompatibleDC.argtypes, g.CreateCompatibleDC.restype = [H], H
    g.CreateDIBSection.argtypes = [H, P, wintypes.UINT, ctypes.POINTER(P), H, wintypes.DWORD]
    g.CreateDIBSection.restype = H
    g.SelectObject.argtypes, g.SelectObject.restype = [H, H], H
    g.DeleteObject.argtypes = [H]
    g.DeleteDC.argtypes = [H]
    _dlls = (u, g)
    return _dlls


def _icon(path: str, size: int = 64) -> str:
    """Ícone do .exe como data: URL PNG (vazio se não der)."""
    try:
        from PIL import Image
        user32, gdi32 = _api()
        hicon = ctypes.c_void_p()
        got = user32.PrivateExtractIconsW(path, 0, size, size, ctypes.byref(hicon), None, 1, 0)
        if got != 1 or not hicon.value:
            return ""
        try:
            class BITMAPINFOHEADER(ctypes.Structure):
                _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                            ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD),
                            ("biCompression", wintypes.DWORD), ("biSizeImage", wintypes.DWORD),
                            ("biXPelsPerMeter", wintypes.LONG), ("biYPelsPerMeter", wintypes.LONG),
                            ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]
            bih = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), size, -size, 1, 32, 0, 0, 0, 0, 0, 0)
            bits = ctypes.c_void_p()
            hdc = user32.GetDC(None)
            mdc = gdi32.CreateCompatibleDC(hdc)
            dib = gdi32.CreateDIBSection(hdc, ctypes.byref(bih), 0, ctypes.byref(bits), None, 0)
            old = gdi32.SelectObject(mdc, dib)
            user32.DrawIconEx(mdc, 0, 0, hicon.value, size, size, 0, None, 3)     # DI_NORMAL
            raw = ctypes.string_at(bits, size * size * 4)
            gdi32.SelectObject(mdc, old)
            gdi32.DeleteObject(dib)
            gdi32.DeleteDC(mdc)
            user32.ReleaseDC(None, hdc)
        finally:
            user32.DestroyIcon(hicon.value)
        img = Image.frombuffer("RGBA", (size, size), raw, "raw", "BGRA", 0, 1)
        if not img.getextrema()[3][1]:                # ícone antigo sem transparência: alfa todo zero
            img.putalpha(255)
        buf = io.BytesIO()
        img.save(buf, "PNG")
        return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    except Exception:  # noqa: BLE001
        log.debug("ícone de %s", path, exc_info=True)
        return ""


def nice_name(exe: str) -> str:
    """Nome para mostrar sem precisar do processo (só o executável)."""
    if not exe:
        return ""
    k = _key(exe)
    return KNOWN.get(k) or exe.rsplit(".", 1)[0]


def info(exe: str) -> dict:
    """{"exe", "name", "icon"} do jogo. Vazio se exe vazio."""
    if not exe:
        return {"exe": "", "name": "", "icon": ""}
    with _lock:
        if exe in _cache:
            return _cache[exe]
    path = _exe_path(exe)
    k = _key(exe)
    name = KNOWN.get(k) or (_describe(path) if path else "") or exe.rsplit(".", 1)[0]
    out = {"exe": exe, "name": name[:60], "icon": _icon(path) if path else ""}
    with _lock:
        if path or exe not in _cache:                 # sem o processo, tenta de novo da próxima vez
            _cache[exe] = out if path else _cache.get(exe, out)
    return out
