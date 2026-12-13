"""FPS de qualquer programa sem injetar nada nele, pelos eventos de desempenho do Windows (ETW).

Cada vez que um programa entrega um quadro para a tela (Present do DXGI / Direct3D 9), o Windows gera um
evento com o pid e o horário. É o mesmo jeito que o PresentMon e o CapFrameX usam: nada entra no jogo,
então anti-cheat não tem o que reclamar.

Ler esses eventos exige estar no grupo "Usuários de log de desempenho" (ou administrador). Sem isso,
Monitor.start() levanta PermissionError e o overlay mostra só CPU/GPU.

Também mede uso de CPU (psutil) e de GPU (NVML nas NVIDIA, com temperatura; contador do Windows nas outras).
"""
from __future__ import annotations

import collections
import ctypes
import logging
import threading
import time
import uuid
from ctypes import POINTER, byref, c_ubyte, c_ulong, c_ulonglong, c_ushort, c_void_p, c_wchar_p, wintypes

log = logging.getLogger("katana.fps")

_adv = ctypes.windll.advapi32
_k32 = ctypes.windll.kernel32

SESSION = "Katana FPS"
DXGI = uuid.UUID("CA11C036-0102-4A2D-A6AD-F03CFED5D3C9")      # Microsoft-Windows-DXGI: Present_Start = 42
D3D9 = uuid.UUID("783ACA0A-790E-4D7F-8451-AA850511C6B9")      # Microsoft-Windows-D3D9: Present_Start = 1
PRESENT = {(DXGI.bytes_le, 42), (D3D9.bytes_le, 1)}
INVALID = 0xFFFFFFFFFFFFFFFF


class GUID(ctypes.Structure):
    _fields_ = [("raw", c_ubyte * 16)]

    @classmethod
    def of(cls, u: uuid.UUID) -> "GUID":
        g = cls()
        ctypes.memmove(g.raw, u.bytes_le, 16)
        return g


class WNODE_HEADER(ctypes.Structure):
    _fields_ = [("BufferSize", c_ulong), ("ProviderId", c_ulong), ("HistoricalContext", c_ulonglong),
                ("TimeStamp", c_ulonglong), ("Guid", GUID), ("ClientContext", c_ulong), ("Flags", c_ulong)]


class EVENT_TRACE_PROPERTIES(ctypes.Structure):
    _fields_ = [("Wnode", WNODE_HEADER), ("BufferSize", c_ulong), ("MinimumBuffers", c_ulong),
                ("MaximumBuffers", c_ulong), ("MaximumFileSize", c_ulong), ("LogFileMode", c_ulong),
                ("FlushTimer", c_ulong), ("EnableFlags", c_ulong), ("AgeLimit", ctypes.c_long),
                ("NumberOfBuffers", c_ulong), ("FreeBuffers", c_ulong), ("EventsLost", c_ulong),
                ("BuffersWritten", c_ulong), ("LogBuffersLost", c_ulong), ("RealTimeBuffersLost", c_ulong),
                ("LoggerThreadId", c_void_p), ("LogFileNameOffset", c_ulong), ("LoggerNameOffset", c_ulong)]


class _Props(ctypes.Structure):
    _fields_ = [("p", EVENT_TRACE_PROPERTIES), ("name", ctypes.c_wchar * 256)]


class EVENT_HEADER(ctypes.Structure):
    _fields_ = [("Size", c_ushort), ("HeaderType", c_ushort), ("Flags", c_ushort), ("EventProperty", c_ushort),
                ("ThreadId", c_ulong), ("ProcessId", c_ulong), ("TimeStamp", ctypes.c_longlong),
                ("ProviderId", c_ubyte * 16), ("Id", c_ushort), ("Version", c_ubyte), ("Channel", c_ubyte),
                ("Level", c_ubyte), ("Opcode", c_ubyte), ("Task", c_ushort), ("Keyword", c_ulonglong),
                ("ProcessorTime", c_ulonglong), ("ActivityId", c_ubyte * 16)]


class EVENT_RECORD(ctypes.Structure):
    _fields_ = [("EventHeader", EVENT_HEADER), ("BufferContext", c_ulong), ("ExtendedDataCount", c_ushort),
                ("UserDataLength", c_ushort), ("ExtendedData", c_void_p), ("UserData", c_void_p),
                ("UserContext", c_void_p)]


_CALLBACK = ctypes.WINFUNCTYPE(None, POINTER(EVENT_RECORD))


class EVENT_TRACE_LOGFILEW(ctypes.Structure):
    _fields_ = [("LogFileName", c_wchar_p), ("LoggerName", c_wchar_p), ("CurrentTime", ctypes.c_longlong),
                ("BuffersRead", c_ulong), ("ProcessTraceMode", c_ulong),
                ("CurrentEvent", c_ulonglong * 11),       # EVENT_TRACE (88 bytes): não usado
                ("LogfileHeader", c_ulonglong * 35),      # TRACE_LOGFILE_HEADER (280 bytes): não usado
                ("BufferCallback", c_void_p), ("BufferSize", c_ulong), ("Filled", c_ulong),
                ("EventsLost", c_ulong), ("EventRecordCallback", _CALLBACK), ("IsKernelTrace", c_ulong),
                ("Context", c_void_p)]


assert ctypes.sizeof(EVENT_HEADER) == 80 and ctypes.sizeof(EVENT_TRACE_LOGFILEW) == 448

_adv.StartTraceW.argtypes = [POINTER(c_ulonglong), c_wchar_p, c_void_p]
_adv.ControlTraceW.argtypes = [c_ulonglong, c_wchar_p, c_void_p, c_ulong]
_adv.EnableTraceEx2.argtypes = [c_ulonglong, POINTER(GUID), c_ulong, c_ubyte, c_ulonglong, c_ulonglong, c_ulong,
                                c_void_p]
_adv.OpenTraceW.argtypes = [POINTER(EVENT_TRACE_LOGFILEW)]
_adv.OpenTraceW.restype = c_ulonglong
_adv.ProcessTrace.argtypes = [POINTER(c_ulonglong), c_ulong, c_void_p, c_void_p]
_adv.CloseTrace.argtypes = [c_ulonglong]
for f in (_adv.StartTraceW, _adv.ControlTraceW, _adv.EnableTraceEx2, _adv.ProcessTrace, _adv.CloseTrace):
    f.restype = c_ulong


def _props() -> _Props:
    pr = _Props()
    pr.p.Wnode.BufferSize = ctypes.sizeof(pr)
    pr.p.Wnode.Flags = 0x00020000                     # WNODE_FLAG_TRACED_GUID
    pr.p.Wnode.ClientContext = 1                      # relógio de alta precisão
    pr.p.Wnode.Guid = GUID.of(uuid.uuid4())
    pr.p.LogFileMode = 0x00000100                     # EVENT_TRACE_REAL_TIME_MODE
    pr.p.BufferSize = 64                              # KB
    pr.p.MinimumBuffers = 4
    pr.p.MaximumBuffers = 16
    pr.p.FlushTimer = 1                               # entrega a cada 1 s no máximo (normalmente bem antes)
    pr.p.LoggerNameOffset = _Props.name.offset
    return pr


def stop_session() -> None:
    """Fecha uma sessão "Katana FPS" que tenha sobrado (ex.: o Katana caiu sem fechar)."""
    _adv.ControlTraceW(0, SESSION, byref(_props()), 1)         # EVENT_TRACE_CONTROL_STOP


def _now_100ns() -> int:
    ft = wintypes.FILETIME()
    _k32.GetSystemTimePreciseAsFileTime(byref(ft))
    return (ft.dwHighDateTime << 32) | ft.dwLowDateTime


class Frames:
    """Horários dos quadros por programa (últimos ~10 s) e as contas: FPS, tempo de quadro, 1% mais lentos."""

    KEEP = 10 * 10_000_000            # 10 s em unidades de 100 ns

    def __init__(self) -> None:
        self.by_pid: dict[int, collections.deque] = {}
        self.lock = threading.Lock()

    def add(self, pid: int, ts: int) -> None:
        with self.lock:
            q = self.by_pid.get(pid)
            if q is None:
                q = self.by_pid[pid] = collections.deque()
            q.append(ts)
            while q and ts - q[0] > self.KEEP:
                q.popleft()

    def stats(self, pid: int, now: int | None = None) -> dict | None:
        """{"fps", "ms", "low1"} do programa, ou None se ele não mostrou quadro no último segundo."""
        now = _now_100ns() if now is None else now
        with self.lock:
            q = self.by_pid.get(pid)
            ts = list(q) if q else []
        # os eventos chegam em lotes (até ~1 s de atraso): o "último segundo" termina no último quadro recebido
        if not ts or now - ts[-1] > 25_000_000:
            return None
        recent = [t for t in ts if ts[-1] - t <= 10_000_000]
        if len(recent) < 2:
            return None
        span = (recent[-1] - recent[0]) / 1e7
        fps = (len(recent) - 1) / span if span > 0 else 0.0
        gaps = sorted(((b - a) / 1e7 for a, b in zip(ts, ts[1:]) if b > a), reverse=True)
        low1 = None
        if len(gaps) >= 50:
            worst = gaps[:max(1, len(gaps) // 100)]
            low1 = 1.0 / (sum(worst) / len(worst))
        return {"fps": fps, "ms": 1000.0 / fps if fps else 0.0, "low1": low1}

    def active(self, now: int | None = None) -> dict[int, float]:
        """pid → FPS de quem mostrou quadros no último segundo."""
        now = _now_100ns() if now is None else now
        with self.lock:
            pids = list(self.by_pid)
        out = {}
        for p in pids:
            s = self.stats(p, now)
            if s:
                out[p] = s["fps"]
        return out


class Monitor:
    """Sessão ETW em tempo real lendo os Present de todos os programas. start() / stop()."""

    def __init__(self) -> None:
        self.frames = Frames()
        self.handle = c_ulonglong(0)
        self.trace = c_ulonglong(INVALID)
        self.thread: threading.Thread | None = None
        self._cb = _CALLBACK(self._on_event)

    def _on_event(self, rec) -> None:
        try:
            h = rec.contents.EventHeader
            if (bytes(h.ProviderId), h.Id) in PRESENT:
                self.frames.add(h.ProcessId, h.TimeStamp)
        except Exception:  # noqa: BLE001  (exceção aqui derrubaria o processo inteiro)
            pass

    def start(self) -> None:
        stop_session()
        pr = _props()
        err = _adv.StartTraceW(byref(self.handle), SESSION, byref(pr))
        if err == 5:                                   # ERROR_ACCESS_DENIED
            raise PermissionError("sem permissão para ler os eventos de desempenho do Windows")
        if err:
            raise OSError(err, f"StartTrace falhou ({err})")
        try:
            for prov in (DXGI, D3D9):
                e = _adv.EnableTraceEx2(self.handle.value, byref(GUID.of(prov)), 1, 4, 0, 0, 0, None)
                if e:
                    raise OSError(e, f"EnableTraceEx2 falhou ({e})")
            lf = EVENT_TRACE_LOGFILEW()
            lf.LoggerName = SESSION
            lf.ProcessTraceMode = 0x00000100 | 0x10000000      # REAL_TIME | EVENT_RECORD
            lf.EventRecordCallback = self._cb
            self._lf = lf
            self.trace = c_ulonglong(_adv.OpenTraceW(byref(lf)))
            if self.trace.value == INVALID:
                raise OSError(ctypes.GetLastError(), "OpenTrace falhou")
        except Exception:
            self.stop()
            raise
        self.thread = threading.Thread(target=self._run, name="fps-etw", daemon=True)
        self.thread.start()

    def _run(self) -> None:
        err = _adv.ProcessTrace(byref(self.trace), 1, None, None)
        if err not in (0, 1223):                       # 1223 = ERROR_CANCELLED (fechado por stop)
            log.warning("leitura dos eventos de FPS parou (%s)", err)

    def stop(self) -> None:
        if self.trace.value != INVALID:
            _adv.CloseTrace(self.trace.value)
            self.trace = c_ulonglong(INVALID)
        if self.handle.value:
            _adv.ControlTraceW(self.handle.value, None, byref(_props()), 1)
            self.handle = c_ulonglong(0)
        if self.thread:
            self.thread.join(2)
            self.thread = None


# ------------------------------------------------------------ CPU e GPU
class _NVML:
    """Uso e temperatura da placa NVIDIA pela biblioteca que vem com o driver (nvml.dll)."""

    class Util(ctypes.Structure):
        _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]

    def __init__(self) -> None:
        self.lib = ctypes.WinDLL("nvml.dll")
        if self.lib.nvmlInit_v2():
            raise OSError("nvmlInit falhou")
        self.dev = c_void_p()
        if self.lib.nvmlDeviceGetHandleByIndex_v2(0, byref(self.dev)):
            raise OSError("sem placa NVIDIA")

    def read(self) -> tuple[float | None, float | None]:
        u = self.Util()
        t = ctypes.c_uint()
        util = None if self.lib.nvmlDeviceGetUtilizationRates(self.dev, byref(u)) else float(u.gpu)
        temp = None if self.lib.nvmlDeviceGetTemperature(self.dev, 0, byref(t)) else float(t.value)
        return util, temp


class _PdhGpu:
    """Uso da GPU pelo contador do Windows (qualquer marca): soma dos motores 3D por placa, a maior."""

    def __init__(self) -> None:
        import win32pdh
        self.pdh = win32pdh
        self.q = win32pdh.OpenQuery()
        self.counters: list = []
        self.listed = 0.0
        self._relist()

    def _relist(self) -> None:
        p = self.pdh
        for c in self.counters:
            try:
                p.RemoveCounter(c[1])
            except Exception:  # noqa: BLE001
                pass
        paths = p.ExpandCounterPath(r"\GPU Engine(*engtype_3D)\Utilization Percentage")
        self.counters = [(path, p.AddCounter(self.q, path)) for path in paths]
        p.CollectQueryData(self.q)
        self.listed = time.monotonic()

    def read(self) -> tuple[float | None, float | None]:
        p = self.pdh
        if time.monotonic() - self.listed > 5:         # motores aparecem/somem com os programas
            self._relist()
            return None, None
        p.CollectQueryData(self.q)
        per_gpu: dict[str, float] = collections.defaultdict(float)
        for path, c in self.counters:
            try:
                v = p.GetFormattedCounterValue(c, p.PDH_FMT_DOUBLE)[1]
            except Exception:  # noqa: BLE001
                continue
            luid = path.split("luid_", 1)[-1].split("_phys", 1)[0]
            per_gpu[luid] += v
        return (min(100.0, max(per_gpu.values())) if per_gpu else None), None


class System:
    """CPU (%), GPU (%) e temperatura da GPU (°C, só NVIDIA). read() a cada ~0,5 s."""

    def __init__(self) -> None:
        import psutil
        self.psutil = psutil
        psutil.cpu_percent(None)
        self.gpu = None
        for kind in (_NVML, _PdhGpu):
            try:
                self.gpu = kind()
                break
            except Exception as e:  # noqa: BLE001
                log.info("GPU por %s indisponível: %s", kind.__name__, e)
        self._last = (None, None)

    def read(self) -> dict:
        cpu = self.psutil.cpu_percent(None)
        util, temp = (None, None)
        if self.gpu:
            try:
                util, temp = self.gpu.read()
            except Exception:  # noqa: BLE001
                pass
        if util is None:
            util, temp = self._last if temp is None else (self._last[0], temp)
        self._last = (util, temp)
        return {"cpu": cpu, "gpu": util, "gpu_temp": temp}
