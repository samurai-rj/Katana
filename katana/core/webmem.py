"""Economia de memória da janela: escondida na bandeja, o Edge (WebView2) é avisado para devolver
memória (MemoryUsageTargetLevel = Low). Ao abrir de novo, volta ao normal na hora.

Medido: ~150 MB com a janela aberta → ~85 MB escondida. O que sobra é a base do próprio Edge.
(Testamos também pausar a página e trocá-la por uma em branco: não economizou mais nada.)
Se a versão do Edge do PC não tiver esse recurso, simplesmente não faz nada.
"""
from __future__ import annotations

import logging

log = logging.getLogger("katana.webmem")


def _run_on_ui(window, fn) -> None:
    from System import Action  # pythonnet (já carregado pelo pywebview)

    form = window.native
    if form is None:
        return
    if form.InvokeRequired:
        form.Invoke(Action(fn))
    else:
        fn()


def set_idle(window, idle: bool) -> None:
    def do():
        try:
            core = window.native.browser.webview.CoreWebView2
            if core is None:
                return
            from Microsoft.Web.WebView2.Core import CoreWebView2MemoryUsageTargetLevel as Level
            core.MemoryUsageTargetLevel = Level.Low if idle else Level.Normal
        except Exception:
            log.debug("economia de memória indisponível", exc_info=True)

    try:
        _run_on_ui(window, do)
    except Exception:
        log.debug("set_idle falhou", exc_info=True)
