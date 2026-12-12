"""Supressão de ruído por rede neural (RNNoise, Xiph.org, licença BSD).

Usa só a DLL que vem no pacote `pyrnnoise` (instalado com --no-deps: o resto do pacote
puxa bibliotecas pesadas que não usamos). Quadros de 480 amostras = 10 ms a 48 kHz.
"""
from __future__ import annotations

import ctypes
import importlib.util
import sys
from pathlib import Path

import numpy as np

FRAME = 480
_lib = None
_error = ""


def _find_dll() -> Path | None:
    cands = []
    if getattr(sys, "frozen", False):  # empacotado: a DLL vai junto em _internal/rnnoise/
        cands.append(Path(getattr(sys, "_MEIPASS", "")) / "rnnoise" / "rnnoise.dll")
    spec = importlib.util.find_spec("pyrnnoise")  # acha a pasta sem importar o pacote
    if spec and spec.submodule_search_locations:
        for loc in spec.submodule_search_locations:
            cands.append(Path(loc) / "rnnoise.dll")
    return next((p for p in cands if p.exists()), None)


def load():
    """Carrega a DLL uma vez. Retorna a lib ou None (e guarda o motivo em `error()`)."""
    global _lib, _error
    if _lib is not None or _error:
        return _lib
    dll = _find_dll()
    if not dll:
        _error = "RNNoise não instalado"
        return None
    try:
        lib = ctypes.CDLL(str(dll))
        lib.rnnoise_create.argtypes = [ctypes.c_void_p]
        lib.rnnoise_create.restype = ctypes.c_void_p
        lib.rnnoise_destroy.argtypes = [ctypes.c_void_p]
        lib.rnnoise_process_frame.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_float),
                                              ctypes.POINTER(ctypes.c_float)]
        lib.rnnoise_process_frame.restype = ctypes.c_float
        lib.rnnoise_get_frame_size.restype = ctypes.c_int
        if lib.rnnoise_get_frame_size() != FRAME:
            raise RuntimeError("tamanho de quadro inesperado")
        _lib = lib
    except Exception as e:  # noqa: BLE001
        _error = f"RNNoise falhou: {e}"
    return _lib


def error() -> str:
    return _error


class Denoiser:
    """Um estado do RNNoise. process() recebe float32 [-1, 1] em múltiplos de 480 amostras."""

    def __init__(self) -> None:
        self.lib = load()
        if self.lib is None:
            raise RuntimeError(_error)
        self.state = self.lib.rnnoise_create(None)
        self._buf = np.zeros(FRAME, np.float32)
        self._ptr = self._buf.ctypes.data_as(ctypes.POINTER(ctypes.c_float))
        self.vad = 0.0  # probabilidade de ter voz no último quadro (0..1)

    def process(self, x: np.ndarray) -> np.ndarray:
        out = np.empty_like(x)
        for i in range(0, len(x), FRAME):
            n = min(FRAME, len(x) - i)
            self._buf[:n] = x[i:i + n] * 32768.0   # o RNNoise trabalha na escala de 16 bits
            if n < FRAME:
                self._buf[n:] = 0.0
            self.vad = float(self.lib.rnnoise_process_frame(self.state, self._ptr, self._ptr))
            out[i:i + n] = self._buf[:n] * (1.0 / 32768.0)
        return out

    def close(self) -> None:
        if self.state:
            self.lib.rnnoise_destroy(self.state)
            self.state = None

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass
