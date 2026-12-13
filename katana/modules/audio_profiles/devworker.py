"""Processo auxiliar dos Perfis de Áudio: lê e troca os dispositivos padrão do Windows e os volumes.

Fica separado porque usa COM via comtypes (pycaw): se algo der errado aqui, o Katana não cai.
Abre quando precisa e fecha sozinho depois de IDLE segundos sem comandos.

Protocolo: uma linha JSON por comando no stdin, uma linha JSON de resposta no stdout.
    {"cmd": "state"}
    {"cmd": "apply", "out": id|null, "in": id|null, "comm": bool, "vol_out": 0-100|null, "vol_in": 0-100|null,
     "comm_out": id|null, "comm_in": id|null}   (comm_*: só o dispositivo de comunicação, para desfazer o Modo Jogo)

KATANA_AUDIODEV_FAKE=1: dispositivos de mentira na memória (testes sem mexer no áudio de verdade).
"""
from __future__ import annotations

import json
import os
import sys
import threading
import time

IDLE = 30
FAKE = os.environ.get("KATANA_AUDIODEV_FAKE") == "1"
_last = time.monotonic()


# ---------------------------------------------------------------- dispositivos de mentira (testes)
class Fake:
    def __init__(self) -> None:
        self.outs = [{"id": "o1", "name": "Fone (Teste)"}, {"id": "o2", "name": "Caixa de som (Teste)"}]
        self.ins = [{"id": "i1", "name": "Microfone do fone (Teste)"}, {"id": "i2", "name": "Microfone USB (Teste)"}]
        self.d = {"out": "o1", "in": "i1", "comm_out": "o1", "comm_in": "i1"}
        self.vol = {"o1": 50, "o2": 80, "i1": 70, "i2": 100}

    def state(self) -> dict:
        return {"outputs": self.outs, "inputs": self.ins, "default_out": self.d["out"], "default_in": self.d["in"],
                "comm_out": self.d["comm_out"], "comm_in": self.d["comm_in"],
                "vol_out": self.vol[self.d["out"]], "vol_in": self.vol[self.d["in"]]}

    def apply(self, c: dict) -> None:
        for kind, key in (("out", "out"), ("in", "in")):
            dev = c.get(key)
            if dev:
                if dev not in self.vol:
                    raise RuntimeError("dispositivo não encontrado")
                self.d[kind] = dev
                if c.get("comm", True):
                    self.d["comm_" + kind] = dev
        for kind in ("out", "in"):
            dev = c.get("comm_" + kind)
            if dev:
                if dev not in self.vol:
                    raise RuntimeError("dispositivo não encontrado")
                self.d["comm_" + kind] = dev
        if c.get("vol_out") is not None:
            self.vol[self.d["out"]] = int(c["vol_out"])
        if c.get("vol_in") is not None:
            self.vol[self.d["in"]] = int(c["vol_in"])


# ---------------------------------------------------------------- Windows de verdade
class Real:
    def __init__(self) -> None:
        import warnings
        warnings.filterwarnings("ignore")
        import comtypes
        comtypes.CoInitialize()
        from pycaw.constants import DEVICE_STATE, EDataFlow, ERole
        from pycaw.pycaw import AudioUtilities
        self.AU, self.EDataFlow, self.ERole, self.ACTIVE = AudioUtilities, EDataFlow, ERole, DEVICE_STATE.ACTIVE.value

    def _list(self, flow) -> list[dict]:
        out = []
        for d in self.AU.GetAllDevices(data_flow=flow.value, device_state=self.ACTIVE):
            if d and d.FriendlyName:
                out.append({"id": d.id, "name": d.FriendlyName})
        return out

    def _default(self, flow, role) -> str | None:
        try:
            return self.AU.GetDeviceEnumerator().GetDefaultAudioEndpoint(flow.value, role.value).GetId()
        except Exception:
            return None

    def _volume(self, dev_id: str | None) -> int | None:
        if not dev_id:
            return None
        try:
            dev = self.AU.CreateDevice(self.AU.GetDeviceEnumerator().GetDevice(dev_id))
            return round(dev.EndpointVolume.GetMasterVolumeLevelScalar() * 100)
        except Exception:
            return None

    def _set_volume(self, dev_id: str, pct: int) -> None:
        dev = self.AU.CreateDevice(self.AU.GetDeviceEnumerator().GetDevice(dev_id))
        dev.EndpointVolume.SetMasterVolumeLevelScalar(max(0, min(100, int(pct))) / 100, None)

    def state(self) -> dict:
        R, C = self.EDataFlow.eRender, self.EDataFlow.eCapture
        out = self._default(R, self.ERole.eConsole)
        inp = self._default(C, self.ERole.eConsole)
        return {"outputs": self._list(R), "inputs": self._list(C), "default_out": out, "default_in": inp,
                "comm_out": self._default(R, self.ERole.eCommunications),
                "comm_in": self._default(C, self.ERole.eCommunications),
                "vol_out": self._volume(out), "vol_in": self._volume(inp)}

    def apply(self, c: dict) -> None:
        roles = [self.ERole.eConsole, self.ERole.eMultimedia]
        if c.get("comm", True):
            roles.append(self.ERole.eCommunications)
        if c.get("out"):
            self.AU.SetDefaultDevice(c["out"], roles)
        if c.get("in"):
            self.AU.SetDefaultDevice(c["in"], roles)
        for key in ("comm_out", "comm_in"):
            if c.get(key):
                self.AU.SetDefaultDevice(c[key], [self.ERole.eCommunications])
        st = self.state()
        if c.get("vol_out") is not None and st["default_out"]:
            self._set_volume(st["default_out"], c["vol_out"])
        if c.get("vol_in") is not None and st["default_in"]:
            self._set_volume(st["default_in"], c["vol_in"])


def _idle_exit() -> None:
    while True:
        time.sleep(2)
        if time.monotonic() - _last > IDLE:
            os._exit(0)


def main() -> None:
    global _last
    threading.Thread(target=_idle_exit, daemon=True).start()
    backend = None
    for line in sys.stdin:
        _last = time.monotonic()
        try:
            if backend is None:
                backend = Fake() if FAKE else Real()
            c = json.loads(line)
            if c.get("cmd") == "state":
                resp = {"ok": True, **backend.state()}
            elif c.get("cmd") == "apply":
                backend.apply(c)
                resp = {"ok": True, **backend.state()}
            elif c.get("cmd") == "quit":
                break
            else:
                resp = {"ok": False, "error": "comando desconhecido"}
        except Exception as e:  # noqa: BLE001
            resp = {"ok": False, "error": f"{e.__class__.__name__}: {e}"}
        print(json.dumps(resp, ensure_ascii=False), flush=True)
        _last = time.monotonic()
    os._exit(0)


if __name__ == "__main__":
    main()
