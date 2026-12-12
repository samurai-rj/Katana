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


CLIPS_HOST = "clipes.katana"
PREVIEW_HOST = "clipes-previa.katana"


def map_clips(window, folder, preview_folder=None) -> bool:
    """Deixa a janela tocar os clipes em https://clipes.katana/<arquivo> (a página vem de http://127.0.0.1,
    que não pode abrir file://). Só esta janela enxerga esse endereço; nada abre porta no PC.
    Só vale para páginas carregadas DEPOIS: quem chama recarrega a página uma vez."""
    done = {"ok": False}

    def do():
        try:
            core = window.native.browser.webview.CoreWebView2
            if core is None:
                return
            from Microsoft.Web.WebView2.Core import CoreWebView2HostResourceAccessKind as Kind
            try:
                core.ClearVirtualHostNameToFolderMapping(CLIPS_HOST)
            except Exception:
                pass
            core.SetVirtualHostNameToFolderMapping(CLIPS_HOST, str(folder), Kind.DenyCors)
            if preview_folder is not None:              # som de prévia do editor
                try:
                    core.ClearVirtualHostNameToFolderMapping(PREVIEW_HOST)
                except Exception:
                    pass
                core.SetVirtualHostNameToFolderMapping(PREVIEW_HOST, str(preview_folder), Kind.DenyCors)
            done["ok"] = True
        except Exception:
            log.warning("player dos clipes indisponível", exc_info=True)

    try:
        _run_on_ui(window, do)
    except Exception:
        log.debug("map_clips falhou", exc_info=True)
    return done["ok"]


def reload(window) -> None:
    def do():
        core = window.native.browser.webview.CoreWebView2
        if core is not None:
            core.Reload()
    try:
        _run_on_ui(window, do)
    except Exception:
        log.debug("reload falhou", exc_info=True)
