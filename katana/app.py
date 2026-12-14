"""Orquestra tudo: config, módulos, bandeja e janela (pywebview)."""
from __future__ import annotations

import json
import logging
import os
import shutil
import sys
import threading
import time

import webview

from . import APP_NAME, __version__
from .core import logs, notify, paths, single, startup, webmem
from .core.config import Config
from .core.modules import CATEGORIES, Registry, ui_visible
from .core.tray import Tray
from .modules import ALL

log = logging.getLogger("katana")
_VIS_LOCK = threading.Lock()       # avisos de janela visível/escondida para a página, um por vez
DEV = os.environ.get("KATANA_DEV") == "1"


class Api:
    """Tudo que a interface (ui/app.js) pode chamar via window.pywebview.api.*

    Atributos públicos viram parte da API: por isso o App fica em _app.
    """

    def __init__(self, app: "App") -> None:
        self._app = app

    def get_state(self) -> dict:
        return self._app.state()

    def page_ready(self) -> bool:
        return self._app.page_ready()

    def set_module(self, mid: str, on: bool) -> dict:
        self._app.registry.set_enabled(mid, bool(on))
        return self._app.state()

    def apps_refresh(self) -> dict:
        """Opções do Modo Jogo abertas: relê os programas abertos agora (sem gravar nada na configuração)."""
        m = self._app.registry.modules.get("game_mode")
        if m is not None:
            m._apps_cache = (0.0, [])
        return self._app.state()

    def set_module_setting(self, mid: str, key: str, value) -> dict:
        self._app.registry.set_setting(mid, key, value)
        return self._app.state()

    def hotkey_capture(self, on: bool) -> bool:
        """A tela vai "gravar" um atalho novo: solta os atalhos do Katana enquanto isso."""
        from .core.hotkeys import hotkeys
        hotkeys.suspend(bool(on))
        return True

    def set_startup(self, on: bool) -> dict:
        self._app.set_startup(bool(on))
        return self._app.state()

    def set_open_on_start(self, on: bool) -> dict:
        self._app.config["app"]["open_on_start"] = bool(on)
        self._app.config.save()
        return self._app.state()

    def open_path(self, which: str) -> None:
        target = {"data": paths.DATA, "log": logs.LOG_FILE}.get(which)
        if target and target.exists():
            os.startfile(target)

    def open_url(self, url: str) -> None:
        if isinstance(url, str) and url.startswith("https://"):
            os.startfile(url)

    # ---- biblioteca de clipes (funciona com o módulo Clipes desligado: é só a pasta)
    def list_clips(self) -> dict:
        from .modules.clips import cloud, library
        clips = library.list_clips()
        if cloud.server(self._app.config):
            cloud.mark(self._app.config, clips)         # "link" nos clipes que já estão no ar
        cloud.sweep_soon(self._app.config)              # clipe apagado pelo Explorer: o link dele sai também
        try:
            du = shutil.disk_usage(paths.CLIPS if paths.CLIPS.exists() else paths.CLIPS.parent)
            disk = {"total": du.total, "free": du.free}
        except OSError:
            disk = None
        return {"clips": clips, "folder": str(paths.CLIPS), "rev": library.rev(), "disk": disk}

    def clips_seen(self, mtime=None):
        """Até que clipe a pessoa já viu (o horário do mais novo, guardado na config). Os clipes depois
        disso entram na galeria como "Novo", com o corte, na próxima vez que a janela abrir."""
        a = self._app.config["app"]
        if mtime is not None:
            m = float(mtime)
            if m > float(a.get("clips_seen") or 0):
                a["clips_seen"] = m
                self._app.config.save()
        return a.get("clips_seen")

    def game_info(self, exe: str) -> dict:
        from .core import gameinfo
        return gameinfo.info(str(exe or ""))

    def clip_thumb(self, name: str) -> str:
        from .modules.clips import library
        return library.thumb(name)

    def clips_delete(self, names: list) -> dict:
        """Apaga vários clipes (vão para a Lixeira). Os links deles param de funcionar na hora."""
        from .modules.clips import cloud, library
        keys, done, errors = set(), 0, []
        for name in names or []:
            try:
                p = library._clip(str(name))
                k = cloud.clip_key(p)
                library.delete(str(name))
                keys.add(k)
                done += 1
            except Exception as e:  # noqa: BLE001
                errors.append(f"{name}: {e}")
        links = cloud.forget(self._app.config, keys) if keys else 0
        if errors:
            log.warning("apagar em massa: %d de %d não foram: %s", len(errors), len(names or []), errors[:3])
        return {"deleted": done, "links": links, "errors": errors}

    def clip_action(self, name: str, act: str, arg=None):
        from .modules.clips import library
        if act == "delete":
            r = self.clips_delete([name])
            if r["errors"]:
                raise RuntimeError(r["errors"][0].split(": ", 1)[-1])
            return r
        elif act == "rename":
            return library.rename(name, arg)
        elif act == "reveal":
            library.reveal(name)
        elif act == "open":
            library.open_external(name)
        elif act == "folder":
            paths.CLIPS.mkdir(parents=True, exist_ok=True)
            os.startfile(paths.CLIPS)
        else:
            raise ValueError(act)
        return None

    # ---- editor
    def edit_info(self, name: str) -> dict:
        from .modules.clips import editor
        return editor.info(name)

    def edit_strip(self, name: str) -> str:
        from .modules.clips import editor
        return editor.filmstrip(name)

    def edit_preview(self, name: str, tracks: list) -> str:
        from .modules.clips import editor
        return editor.preview_audio(name, tracks or [])

    def edit_export(self, name: str, start: float, end: float, tracks: list, title: str = "") -> str:
        from .modules.clips import editor
        return editor.export(name, start, end, tracks or [], title)

    def edit_progress(self) -> dict:
        from .modules.clips import editor
        return dict(editor.progress)

    # ---- cópia leve para o Discord (fica no PC; vai para a área de transferência)
    def clip_discord(self, name: str) -> dict:
        from .modules.clips import share
        return share.for_discord(name)

    def share_progress(self) -> dict:
        from .modules.clips import cloud, share
        if cloud.progress["busy"] and cloud.progress["stage"] == "Enviando":
            return {"busy": True, "stage": "Enviando", "pct": cloud.progress["pct"]}
        return {**share.progress, "stage": "Preparando"}

    # ---- links (só quando você clica em "Compartilhar link"; servidor em Configurações)
    def share_info(self) -> dict:
        from .modules.clips import cloud
        c = cloud.cfg(self._app.config)
        on = bool(cloud.server(self._app.config))
        return {"on": on, "terms": cloud.server(self._app.config) + "/termos" if on else "", "days": c["days"],
                "agreed": c["agreed"]}

    def share_set(self, key: str, value) -> dict:
        from .modules.clips import cloud
        c = cloud.cfg(self._app.config)
        if key == "on":
            c["enabled"] = bool(value)
        elif key == "days" and int(value) in cloud.DAYS:
            c["days"] = int(value)
        elif key == "agreed":
            c["agreed"] = bool(value)
        else:
            raise ValueError(key)
        self._app.config.save()
        return self.share_info()

    def clip_unshare(self, name: str) -> bool:
        from .modules.clips import cloud
        cloud.unshare(self._app.config, name)
        return True

    def clip_share(self, name: str) -> dict:
        from .modules.clips import cloud
        r = cloud.share_clip(self._app.config, name)
        cloud.copy_text(r["url"])
        return r

    def hide(self) -> None:
        self._app.hide()

    def quit(self) -> None:
        threading.Thread(target=self._app.quit, daemon=True).start()

    # ---- atualização (procurar sozinho é opcional; instalar é sempre com clique)
    def update_state(self) -> dict:
        from .core import updater
        return {**updater.state, "enabled": updater.enabled(), "auto": bool(self._app.config["update"]["auto"]),
                "current": __version__}

    def update_check(self) -> dict:
        from .core import updater
        if updater.enabled():
            updater.check()
            self._app.tray.refresh()
        return self.update_state()

    def update_auto(self, on: bool) -> dict:
        self._app.config["update"]["auto"] = bool(on)
        self._app.config.save()
        return self.update_state()

    def update_install(self) -> dict:
        self._app.update_install()
        return self.update_state()


class App:
    def __init__(self, tray_only: bool, updated: bool = False) -> None:
        self.updated = updated
        self.config = Config()
        self.registry = Registry(self.config, ALL)
        self.tray = Tray(self)
        notify.set_handler(self.tray.notify)
        self.quitting = False
        self.loaded = False
        self._push_pending = False
        self._push_lock = threading.Lock()
        self._map_state: str | None = None

        appcfg = self.config["app"]
        visible = appcfg["first_run"] or (not tray_only and appcfg["open_on_start"])
        self.visible = visible
        (ui_visible.set if visible else ui_visible.clear)()
        self.window = webview.create_window(
            APP_NAME, url=str(paths.UI / "index.html"), js_api=Api(self),
            width=1280, height=800, min_size=(800, 560), hidden=not visible, maximized=True,
            background_color="#0e0f11", text_select=False,
        )
        self.window.events.closing += self._on_closing
        self.window.events.loaded += self._on_loaded
        self.window.events.minimized += lambda: self._tell_visible(False)
        self.window.events.restored += lambda: self._tell_visible(self.visible)
        self.window.events.maximized += lambda: self._tell_visible(self.visible)
        self.registry.on_change(self._changed)
        self._hint_shown = not appcfg["first_run"]
        appcfg["first_run"] = False
        self.config.save()

    # ------------------------------------------------------------ estado
    def state(self) -> dict:
        return {
            "version": __version__,
            "dev": DEV,
            "modules": self.registry.snapshot(),
            "categories": CATEGORIES,
            "app": {
                "startup": startup.is_enabled(),
                "open_on_start": bool(self.config["app"]["open_on_start"]),
                "visible": bool(self.visible),
            },
            "paths": {"data": str(paths.DATA)},
            "library": {"rev": self._lib_rev()},
            "update": self._update_brief(),
        }

    @staticmethod
    def _update_brief() -> dict:
        from .core import updater
        s = updater.state
        return {"status": s["status"], "version": s["version"], "pct": round(s["pct"])}

    @staticmethod
    def _lib_rev() -> int:
        try:
            return paths.CLIPS.stat().st_mtime_ns
        except OSError:
            return 0

    def _changed(self) -> None:
        self.tray.refresh()
        self.push()

    def push(self) -> None:
        """Manda o estado novo para a janela (agrupa várias mudanças seguidas).
        Escondida, a página fica pausada: não manda nada; show() manda o estado inteiro."""
        if not self.loaded or self.quitting or not self.visible:
            return
        with self._push_lock:
            if self._push_pending:
                return
            self._push_pending = True

        def go():
            with self._push_lock:
                self._push_pending = False
            try:
                self.window.evaluate_js(f"window.katana && katana.render({json.dumps(self.state())})")
            except Exception:
                log.debug("push falhou", exc_info=True)

        threading.Timer(0.05, go).start()

    # ------------------------------------------------------------ janela
    def _on_loaded(self) -> None:
        # 1ª carga: a página pede page_ready() e recarrega (ver lá); só a carga seguinte conta
        if self._map_state is not None:
            self._mark_loaded()

    def _mark_loaded(self) -> None:
        if self.loaded:
            return
        self.loaded = True
        self._tell_visible(self.visible)
        if not self.visible:        # abriu direto na bandeja (início com o Windows)
            threading.Timer(1.0, lambda: (not self.visible) and webmem.set_idle(self.window, True)).start()

    def page_ready(self) -> bool:
        """A página chama isto antes de tudo. Na 1ª vez liga o endereço interno do player dos clipes, que
        só vale para páginas carregadas depois: devolve True e a página se recarrega (sem pedido pendente)."""
        if self._map_state is None:
            ok = False
            try:
                from .modules.clips.editor import PREVIEW
                paths.CLIPS.mkdir(parents=True, exist_ok=True)
                PREVIEW.mkdir(parents=True, exist_ok=True)
                ok = webmem.map_clips(self.window, paths.CLIPS, PREVIEW)
            except Exception:
                log.debug("player dos clipes", exc_info=True)
            self._map_state = "ok" if ok else "falhou"
            if ok:
                return True
        self._mark_loaded()
        return False

    def _on_closing(self):
        if self.quitting:
            return True
        self.hide()
        return False  # fechar = esconder; o Katana continua na bandeja

    def _tell_visible(self, on: bool) -> None:
        """Avisa a página: com a janela escondida ou minimizada, as prévias em vídeo param e soltam o arquivo.
        Em outra thread: hide() também roda no evento 'closing' (thread da janela), e evaluate_js ali travaria.
        Cada envio manda o estado MAIS RECENTE: esconder+mostrar rápido não chega trocado na página."""
        self._vis_want = on

        def run():
            try:
                with _VIS_LOCK:                # um envio por vez, cada um lendo o estado da hora
                    now = self._vis_want
                    self.window.evaluate_js(f"window.katanaVisible && katanaVisible({'true' if now else 'false'})")
            except Exception:
                log.debug("katanaVisible", exc_info=True)
        threading.Thread(target=run, daemon=True, name="katana-visible").start()

    def show(self) -> None:
        try:
            webmem.set_idle(self.window, False)
            self.window.show()
            self.window.maximize()     # sempre abre em tela cheia (maximizada), também vindo da bandeja ou minimizada
            self.visible = True
            ui_visible.set()
            self.push()
            self._tell_visible(True)
        except Exception:
            log.debug("show falhou", exc_info=True)

    def hide(self) -> None:
        self._tell_visible(False)
        self.visible = False
        ui_visible.clear()
        self.window.hide()
        webmem.set_idle(self.window, True)
        if not self._hint_shown:
            self._hint_shown = True
            self.tray.notify("O Katana continua rodando aqui. Para fechar de vez: botão direito → Sair.")

    def set_startup(self, on: bool) -> None:
        try:
            startup.set_enabled(on)
        except Exception:
            log.exception("não consegui mudar o início com o Windows")
        self.tray.refresh()
        self.push()

    # ------------------------------------------------------------ atualização
    def update_found(self, ver: str) -> None:
        self.tray.refresh()
        self.tray.notify(f"Versão {ver} do Katana disponível. Abra o Katana e clique em Atualizar.")
        self.push()

    def update_install(self) -> None:
        from .core import updater

        def go():
            try:
                updater.install(self)
            except Exception as e:  # noqa: BLE001
                log.warning("atualização falhou: %s", e)
                self.tray.notify(f"Não deu para atualizar: {updater.state['error'] or e}")
                self.tray.refresh()
                self.push()

        if updater.state["status"] in ("available", "error") and updater._info:
            threading.Thread(target=go, name="update-install", daemon=True).start()

    def quit(self) -> None:
        if self.quitting:
            return
        self.quitting = True
        log.info("saindo")
        self.registry.stop_all()
        self.config.flush()
        self.tray.stop()
        try:
            self.window.destroy()
        except Exception:
            pass

    def _live_loop(self) -> None:
        """Medidores ao vivo: só gasta algo com a janela aberta e algum módulo mandando dados.
        O status também muda sozinho (ex.: mic no mudo), então a cada ~1 s manda o estado inteiro."""
        last_status: dict = {}
        tick = 0
        while not self.quitting:
            time.sleep(1 / 12)
            tick += 1
            if not (self.loaded and self.visible):
                continue
            data = {}
            for m in list(self.registry.modules.values()):
                if m.running:
                    try:
                        d = m.live()
                    except Exception:
                        d = None
                    if d is not None:
                        data[m.id] = d
            if data:
                try:
                    self.window.evaluate_js(f"window.katana && katana.live({json.dumps(data)})")
                except Exception:
                    pass
            if tick % 12 == 0:
                now = {m.id: m.status() for m in self.registry.modules.values() if m.running}
                if now != last_status:
                    last_status = now
                    self._changed()

    # ------------------------------------------------------------ ciclo de vida
    def _after_start(self) -> None:
        threading.Thread(target=self._live_loop, name="live", daemon=True).start()
        self.registry.start_saved()
        from .core import updater
        updater.start(self, lambda: bool(self.config["update"]["auto"]))
        if self.updated:
            self.tray.notify(f"Katana atualizado para a v{__version__}.")

    def run(self) -> None:
        single.on_show_request(self.show)
        self.tray.start()
        webview.start(self._after_start, debug=DEV, private_mode=True)
        # a janela fechou (Sair): garante que tudo parou
        self.quit()


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    logs.setup()
    if not single.acquire():
        log.info("já estava aberto; pedi para a outra instância aparecer")
        return 0
    log.info("Katana %s iniciando (%s)", __version__, "empacotado" if paths.FROZEN else "código-fonte")
    App(tray_only="--tray" in argv, updated="--updated" in argv).run()
    log.info("encerrado")
    return 0
