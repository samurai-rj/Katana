"""Faxina honesta: mede o que ocupa espaço, explica cada item e limpa só o que a pessoa marcar.

Não roda nada em segundo plano: só trabalha quando você clica em Analisar ou Limpar.
"""
from __future__ import annotations

import logging
import os
import threading
import time

from ...core import paths
from ...core.modules import Module
from . import scan as sc

log = logging.getLogger("katana.cleanup")

FAKE = os.environ.get("KATANA_CLEAN_FAKE") == "1"     # testes: sem Lixeira de verdade

NOTS = [
    ("Prefetch", "O Windows usa para abrir os programas mais rápido. Apagar deixa tudo MAIS lento até ele refazer."),
    ("Registro do Windows", "\"Limpar o registro\" não deixa o PC mais rápido e pode quebrar programas."),
    ("\"Liberar memória RAM\"", "RAM livre é RAM parada. O Windows já entrega a memória para quem precisa; "
                                "forçar a liberação só faz os programas carregarem de novo."),
    ("Arquivos do Windows Update", "Precisam de administrador. Use a Limpeza de Disco do próprio Windows → "
                                   "\"Limpar arquivos do sistema\"."),
]


class Cleanup(Module):
    id = "cleanup"
    name = "Faxina honesta"
    desc = "Mostra o que ocupa espaço no PC, explica cada item e limpa só o que você marcar."
    icon = "broom"
    category = "other"
    hint = "Não roda em segundo plano e não pede administrador. Nada é apagado sem você confirmar."

    def __init__(self, *a) -> None:
        super().__init__(*a)
        self.items: list[sc.Item] = []
        self.recycle = (0, 0)
        self.scanning = False
        self.cleaning = False
        self.scanned_at = 0.0
        self.report = ""
        self._lock = threading.Lock()
        self._logs_on: set[str] = set()      # registros do Windows marcados: só nesta sessão, nunca salvo

    # ------------------------------------------------------------ itens
    def _katana_dirs(self) -> dict:
        return {"preview": paths.CLIPBUF.parent / "preview", "cliptmp": paths.CLIPBUF.parent / "clip-tmp",
                "clips": paths.CLIPS, "replays": paths.REPLAYS}

    def _checked(self) -> dict:
        return self.cfg.setdefault("checked", {})

    def _logs_ids(self) -> set[str]:
        return {it.id for it in self.items if it.logs}

    def _is_on(self, iid: str, default: bool) -> bool:
        if iid in self._logs_ids():
            return iid in self._logs_on
        return bool(self._checked().get(iid, default))

    # ------------------------------------------------------------ ligar/desligar (não há nada rodando)
    def start(self) -> None:
        self.running = True

    def stop(self) -> None:
        self.running = False

    # ------------------------------------------------------------ ações
    def analyze(self, keep_report: bool = False) -> None:
        with self._lock:
            if self.scanning or self.cleaning:
                return
            self.scanning = True
            if not keep_report:
                self.report = ""
        self.notify_changed()
        threading.Thread(target=self._analyze, name="cleanup-scan", daemon=True).start()

    def _analyze(self) -> None:
        try:
            items = sc.build(katana=self._katana_dirs())
            self.items = items
            sc.scan(items, progress=lambda it: self.notify_changed())
            self.recycle = (0, 0) if FAKE else sc.recycle_bin()
            self.scanned_at = time.time()
            log.info("faxina analisou: %s", ", ".join(f"{i.id}={sc.human(i.size)}" for i in items))
        except Exception as e:  # noqa: BLE001
            log.exception("faxina: análise falhou")
            self.report = f"Não deu para analisar: {e}"
        finally:
            self.scanning = False
            self.notify_changed()

    def clean(self, logs_ok: bool = False) -> None:
        logs = [it for it in self.items if it.logs and it.id in self._logs_on and it.count and not it.busy]
        if logs and not logs_ok:
            raise PermissionError("Confirme de novo a limpeza dos registros do Windows: "
                                  + ", ".join(it.name for it in logs))
        with self._lock:
            if self.scanning or self.cleaning or not self.items:
                return
            self.cleaning = True
        self.notify_changed()
        threading.Thread(target=self._clean, name="cleanup-clean", daemon=True).start()

    def _clean(self) -> None:
        from ..clips.library import to_recycle_bin
        freed = done = busy = 0
        parts = []
        try:
            # a Lixeira primeiro: clipes antigos que forem para ela agora continuam recuperáveis
            if self._is_on("recycle", False) and self.recycle[0]:
                if not FAKE:
                    sc.empty_recycle_bin()
                freed += self.recycle[0]
                parts.append("Lixeira esvaziada")
            for it in self.items:
                if not self._is_on(it.id, it.default) or not it.count:
                    continue
                it.busy = sc.running(it.blocked_by) and f"Feche o {sc.running(it.blocked_by).rsplit('.', 1)[0]}"
                f, d, b = sc.clean(it, to_recycle_bin)
                freed, done, busy = freed + f, done + d, busy + b
            parts.insert(0, f"Liberou {sc.human(freed)} ({done} arquivo{'s' if done != 1 else ''})")
            if busy:
                parts.append(f"{busy} em uso ficaram (normal: programas abertos)")
            self.report = " · ".join(parts)
            log.info("faxina: %s", self.report)
        except Exception as e:  # noqa: BLE001
            log.exception("faxina: limpeza falhou")
            self.report = f"Parou no meio: {e}"
        finally:
            self.cleaning = False
            self._logs_on.clear()                       # registro do Windows nunca fica marcado depois
            self.notify_changed()
        self.analyze(keep_report=True)                  # mostra como ficou, sem sumir com o "Liberou ..."

    # ------------------------------------------------------------ cartão
    def _selected(self) -> int:
        tot = sum(it.size for it in self.items if self._is_on(it.id, it.default) and not it.busy)
        if self._is_on("recycle", False):
            tot += self.recycle[0]
        return tot

    def status(self):
        if not self.running:
            return "Desligado", "off"
        if self.scanning:
            return "Analisando…", "ok"
        if self.cleaning:
            return "Limpando…", "ok"
        if self.report:
            return self.report, "ok"
        if self.items:
            total = sum(it.size for it in self.items) + self.recycle[0]
            return f"{sc.human(total)} que dá para limpar · {sc.human(self._selected())} marcados", "ok"
        return "Clique em Analisar para ver o que ocupa espaço", "ok"

    def settings(self) -> list[dict]:
        rows = []
        for it in self.items:
            rows.append({"id": it.id, "name": it.name, "what": it.what, "after": it.after, "size": it.size,
                         "size_text": sc.human(it.size), "count": it.count, "busy": it.busy,
                         "checked": self._is_on(it.id, it.default), "recycle": it.recycle, "logs": it.logs})
        if self.items:
            rows.append({"id": "recycle", "name": "Lixeira", "what": "O que você já apagou e foi para a Lixeira.",
                         "after": "Apaga de vez: não dá para recuperar depois.", "size": self.recycle[0],
                         "size_text": sc.human(self.recycle[0]), "count": self.recycle[1], "busy": "",
                         "checked": self._is_on("recycle", False), "permanent": True})
        return [{"key": "cleanup", "type": "cleanup", "label": "Faxina",
                 "value": {"rows": rows, "scanning": self.scanning, "cleaning": self.cleaning,
                           "selected": self._selected(), "selected_text": sc.human(self._selected()),
                           "report": self.report, "scanned": bool(self.scanned_at),
                           "nots": [{"name": n, "why": w} for n, w in NOTS]}}]

    def set_setting(self, key: str, value) -> None:
        if key == "scan":
            self.analyze()
        elif key == "toggle":
            iid, on = str(value["id"]), bool(value["on"])
            if iid != "recycle" and iid not in {it.id for it in self.items}:
                raise KeyError(iid)
            if iid in self._logs_ids():
                if on and not (isinstance(value, dict) and value.get("confirmed")):
                    raise PermissionError("Marcar registros do Windows precisa de confirmação")
                (self._logs_on.add if on else self._logs_on.discard)(iid)
                self._checked().pop(iid, None)          # nunca guarda marcado na configuração
                return
            self._checked()[iid] = on
        elif key == "clean":
            self.clean(logs_ok=isinstance(value, dict) and bool(value.get("logs_ok")))
        else:
            raise KeyError(key)
