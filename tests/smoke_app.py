"""Teste de fumaça do esqueleto: abre o app de verdade, mexe em tudo e sai.

Usa uma pasta de dados e uma pasta "Inicializar" temporárias (não mexe no seu PC).
Rode com:  .venv\\Scripts\\python.exe tests\\smoke_app.py
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
TMP = Path(tempfile.mkdtemp(prefix="katana-test-"))
os.environ["KATANA_DATA"] = str(TMP / "data")
os.environ["KATANA_STARTUP_DIR"] = str(TMP / "startup")
os.environ["KATANA_DEV"] = "1"
os.environ["KATANA_NULL_OUT"] = "1"
os.environ["KATANA_INSTANCE"] = "-test"    # não conflita com um Katana de verdade aberto
os.environ["KATANA_REPLAY_FAKE"] = "1"     # Replay grava bipes sintéticos, nunca o som de verdade
os.environ["KATANA_REPLAYS"] = str(TMP / "replays")
os.environ["KATANA_AUDIODEV_FAKE"] = "1"   # Perfis de Áudio com dispositivos de mentira (não mexe no seu som)
os.environ["KATANA_CLIPS_FAKE"] = "1"      # Clipes gravam uma imagem de teste, nunca a sua tela
os.environ["KATANA_CLIPS"] = str(TMP / "clips")
os.environ["KATANA_SHARE"] = str(TMP / "share")
os.environ["KATANA_CLIPBUF"] = str(TMP / "clipbuf")
os.environ["KATANA_CLEAN_ROOT"] = str(TMP / "win")  # Faxina olha uma pasta falsa, nunca as do Windows
os.environ["KATANA_CLEAN_FAKE"] = "1"              # e nunca mexe na Lixeira de verdade
sys.path.insert(0, str(ROOT))

import win32con  # noqa: E402
import win32gui  # noqa: E402
import win32process  # noqa: E402

from katana import app as kapp  # noqa: E402
from katana.core import logs, paths, single  # noqa: E402

results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, bool(ok), detail))
    print(("  ok  " if ok else "FALHOU"), name, ("— " + str(detail)) if detail else "", flush=True)


def wait(cond, timeout=8.0, step=0.1):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        v = cond()
        if v:
            return v
        time.sleep(step)
    return cond()


def js(app, code: str):
    return app.window.evaluate_js(code)


def js_call(app, expr: str, timeout=5.0):
    """Chama window.pywebview.api.* pela interface (igual a um clique) e espera a resposta."""
    js(app, f"window.__r = undefined; {expr}.then(r => window.__r = r, e => window.__r = 'ERR:' + e)")
    return wait(lambda: js(app, "window.__r"), timeout)


def hwnd_katana():
    found = []

    def cb(h, _):
        if (win32gui.GetWindowText(h) == "Katana" and win32gui.GetClassName(h).startswith("WindowsForms")
                and win32process.GetWindowThreadProcessId(h)[1] == os.getpid()):   # nunca a janela de um Katana seu
            found.append(h)
    win32gui.EnumWindows(cb, None)
    return found[0] if found else None


def driver(app: kapp.App) -> None:
    try:
        check("janela carregou", wait(lambda: app.loaded, 15))
        check("interface renderizou 8 módulos (7 + teste)",
              wait(lambda: js(app, "document.querySelectorAll('.mod').length") == 8))
        ver = js(app, "document.querySelector('#ver').textContent")
        check("versão aparece", ver and ver.startswith("v" + __import__("katana").__version__), ver)
        cats = js(app, "[...document.querySelectorAll('#mods .cat')].map(c => c.querySelector('h2').textContent + ':' + "
                       "[...c.querySelectorAll('.mod h3')].map(h => h.textContent).join('|')).join(' / ')")
        check("módulos separados em quadros (Áudio / Clipes e vídeo / Jogo / Outros)",
              cats and cats.startswith("Áudio:Microfone Limpo|Replay de Áudio|Perfis de Áudio / Clipes e vídeo:Clipes"
                                       " / Jogo:Overlay de FPS|Modo Jogo"), cats)
        ico = js(app, "[...document.querySelectorAll('.mod')].some(m => m.querySelector('h3').textContent === 'Overlay de FPS' "
                     "&& m.querySelector('.mod-ico').innerHTML.includes('M12 16.5l4-5'))")
        check("Overlay de FPS com ícone próprio", ico, ico)
        acc = js(app, "(() => { const c = n => [...document.querySelectorAll('.mod')].find(e => e.querySelector('h3').textContent === n);"
                      "const o = () => [...document.querySelectorAll('.mod.open')].map(e => e.querySelector('h3').textContent).join('|');"
                      "const r = [o()]; c('Clipes').querySelector('.mod-more').click(); r.push(o());"
                      "c('Replay de Áudio').querySelector('h3').click(); r.push(o());"
                      "c('Replay de Áudio').querySelector('.mod-more').click(); r.push(o());"
                      "r.push(getComputedStyle(c('Clipes').querySelector('.mod-body')).display === 'none' ? 'esc' : 'vis');"
                      "return r.join(','); })()")
        check("cartões começam recolhidos e abrem um por vez", acc == ",Clipes,Replay de Áudio,,esc", acc)
        home = js(app, "document.querySelector('.page.on').id + '|' + document.querySelector('#nav .on').textContent")
        check("abre na tela Clipes (tela inicial)", home == "page-library|Clipes", home)
        drw = js(app, "(() => { const c = [...document.querySelectorAll('.mod')].find(e => e.querySelector('h3').textContent === 'Clipes');"
                      "c.querySelector('.mod-more').click(); const r = [getComputedStyle(c.querySelector('.mod-body')).position,"
                      "!document.querySelector('#scrim').hidden];"
                      "document.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape'}));"
                      "r.push(!c.classList.contains('open'), document.querySelector('#scrim').hidden); return r.join(','); })()")
        check("opções abrem na gaveta lateral e Esc fecha", drw == "fixed,true,true,true", drw)
        capq = js(app, "(() => { const c = [...document.querySelectorAll('.mod')].find(e => e.querySelector('h3').textContent === 'Clipes');"
                       "const g = k => c.querySelector(`[data-key=\"${k}\"]`); const s = g('capture'), m = g('monitor');"
                       "if (!s || !m) return 'faltando';"
                       "const v = [...s.querySelectorAll('option')].map(o => o.value);"
                       "return [v.includes('screen'), v.includes('game'), v.some(x => x.startsWith('window:')),"
                       "m.querySelectorAll('option').length >= 1, !!s.querySelector('.sel-note').textContent].join(','); })()")
        check("Clipes: escolher tela inteira, só o jogo, uma janela e o monitor (com explicação)",
              capq == "true,true,true,true,true", capq)
        soon = js(app, "document.querySelectorAll('.mod.soon').length")
        check("nenhum módulo 'em breve' (os dois prontos)", soon == 0, str(soon))

        # ---------------- Microfone Limpo (modo sem saída)
        from katana.core import audio
        cm = app.registry.modules["clean_mic"]
        card = "[...document.querySelectorAll('.mod')].find(e => e.querySelector('h3').textContent.includes('Microfone'))"
        kinds = js(app, f"[...{card}.querySelectorAll('.field')].map(f => f.className.split(' ')[1]).join(',')")
        check("cartão tem os 6 campos (ambiente, intensidade, volume, mic, me ouvir, comparar)",
              kinds == "select,range,range,select,bool,bool", kinds)
        hint = js(app, f"{card}.querySelector('.hint').textContent")
        check("dica do Discord aparece", hint and "CABLE Output" in hint, hint)

        # recusa ligar junto com o StreamDeck (simulado: nada é aberto antes da recusa)
        real = audio.NULL_OUT, audio.streamdeck_running, audio.has_cable
        audio.NULL_OUT, audio.streamdeck_running, audio.has_cable = False, (lambda: True), (lambda: True)
        try:
            js_call(app, "window.pywebview.api.set_module('clean_mic', true)")
        finally:
            audio.NULL_OUT, audio.streamdeck_running, audio.has_cable = real
        check("recusa ligar com o StreamDeck aberto", not cm.running and "StreamDeck" in (cm.error or ""), cm.error)

        js_call(app, "window.pywebview.api.set_module('clean_mic', true)")
        check("Microfone Limpo liga", cm.running and cm.pipe and cm.pipe.ok, cm.error or "")
        check("medidores ao vivo aparecem",
              wait(lambda: js(app, f"{card}.querySelectorAll('.live .meter').length") == 2, 4))
        check("áudio passando (~100 blocos/s)", wait(lambda: cm.pipe.blocks > 150, 3), str(cm.pipe.blocks))
        js_call(app, "window.pywebview.api.set_module_setting('clean_mic', 'preset', 'radio')")
        js_call(app, "window.pywebview.api.set_module_setting('clean_mic', 'intensity', 40)")
        check("trocar ambiente e intensidade vale na hora",
              cm.chain.preset == "radio" and js(app, f"{card}.querySelector('select').value") == "radio"
              and js(app, f"{card}.querySelector('.field.range .val').textContent") == "40%")
        js_call(app, "window.pywebview.api.set_module_setting('clean_mic', 'bypass', true)")
        st = js(app, f"{card}.querySelector('.st').textContent")
        check("modo comparar aparece no status", cm.chain.bypass and "comparando" in st, st)
        js_call(app, "window.pywebview.api.set_module_setting('clean_mic', 'bypass', false)")
        js_call(app, "window.pywebview.api.set_module('clean_mic', false)")
        check("Microfone Limpo desliga e solta o mic",
              not cm.running and cm.pipe is None and js(app, f"{card}.querySelector('.live').hidden"))

        # ---------------- Replay de Áudio (bipes sintéticos)
        from katana.core import paths as kpaths
        from katana.core.hotkeys import hotkeys
        rp = app.registry.modules["replay"]
        rcard = "[...document.querySelectorAll('.mod')].find(e => e.querySelector('h3').textContent.includes('Replay'))"
        js_call(app, "window.pywebview.api.set_module_setting('replay', 'beep', false)")
        blocker = hotkeys.register("ctrl+alt+f10", lambda: None)   # finge que outro programa pegou o padrão
        js_call(app, "window.pywebview.api.set_module('replay', true)")
        hotkeys.unregister(blocker)
        check("Replay liga (atalho registrado + captura)", rp.running and rp._hid and rp.proc.poll() is None, rp.error or "")
        st = wait(lambda: "Ctrl + Alt + F9" in (js(app, f"{rcard}.querySelector('.st').textContent") or "") and
                  js(app, f"{rcard}.querySelector('.st').textContent"), 3)
        check("padrão ocupado: pega o próximo livre e mostra", rp.combo == "ctrl+alt+f9" and st, st)
        check("medidor de memória enchendo", wait(lambda: (js(app, f"{rcard}.querySelector('.meter.mem b')?.textContent") or "").startswith(("2/", "3/", "4/")), 6),
              js(app, f"{rcard}.querySelector('.meter.mem b')?.textContent"))
        hotkeys.simulate(rp._hid)
        check("atalho salva um MP3", wait(lambda: list(kpaths.REPLAYS.glob("*.mp3")), 10), str(list(kpaths.REPLAYS.glob("*"))))
        check("status mostra 'Salvo às'", wait(lambda: "Salvo às" in (js(app, f"{rcard}.querySelector('.st').textContent") or ""), 4))
        js_call(app, "window.pywebview.api.set_module_setting('replay', 'hotkey', 'ctrl+alt+f12')")
        old_ok = rp.combo == "ctrl+alt+f12"
        js_call(app, "window.pywebview.api.set_module_setting('replay', 'save_now', true)")
        n = wait(lambda: len(list(kpaths.REPLAYS.glob("*.mp3"))) >= 2, 8)
        check("trocar atalho e botão 'Salvar agora' funcionam", old_ok and n,
              f"atalho={rp.combo} arquivos={[p.name for p in kpaths.REPLAYS.glob('*')]} erro={rp.save_error}")
        # atalho livre: recusa os que atrapalham, aceita qualquer combinação razoável
        r = js_call(app, "window.pywebview.api.set_module_setting('replay', 'hotkey', 'q')")
        check("recusa atalho sem Ctrl/Alt (tecla solta)", str(r).startswith("ERR") and rp.combo == "ctrl+alt+f12", r)
        r = js_call(app, "window.pywebview.api.set_module_setting('replay', 'hotkey', 'ctrl+c')")
        check("recusa Ctrl + letra (copiar/colar)", str(r).startswith("ERR") and rp.combo == "ctrl+alt+f12", r)
        # a tela grava as teclas: clica no botão e aperta Ctrl + Shift + F7
        hk = f"{rcard}.querySelector('.field.hotkey .hk')"
        js(app, f"{hk}.click()")
        susp = wait(lambda: hotkeys._suspended, 3)
        rec = js(app, f"{hk}.textContent")
        js(app, "window.dispatchEvent(new KeyboardEvent('keydown', {code: 'ControlLeft', key: 'Control', ctrlKey: true}));"
                "window.dispatchEvent(new KeyboardEvent('keydown', {code: 'F7', key: 'F7', ctrlKey: true, shiftKey: true}))")
        ok = wait(lambda: rp.combo == "ctrl+shift+f7", 4)
        shown = wait(lambda: js(app, f"{hk}.textContent") == "Ctrl + Shift + F7" and js(app, f"{hk}.textContent"), 3)
        check("gravar atalho na tela: solta os atalhos, pega Ctrl + Shift + F7 e mostra",
              susp and "Aperte" in (rec or "") and ok and shown and not hotkeys._suspended,
              f"suspenso={susp} texto={rec!r} combo={rp.combo} mostra={shown!r}")
        hotkeys.simulate(rp._hid)
        n = wait(lambda: len(list(kpaths.REPLAYS.glob("*.mp3"))) >= 3, 8)
        check("atalho novo funciona", n, str([p.name for p in kpaths.REPLAYS.glob("*")]))
        # tempo livre: 5 min 3 s
        js_call(app, "window.pywebview.api.set_module_setting('replay', 'secs', '5:03')")
        val = wait(lambda: js(app, f"{rcard}.querySelector('.field.duration .val').textContent") == "5 min 3 s"
                   and js(app, f"{rcard}.querySelector('.field.duration .val').textContent"), 3)
        st = js(app, f"{rcard}.querySelector('.st').textContent") or ""
        check("tempo livre: 5 min 3 s vale e aparece", rp.secs == 303 and val and ("5 min 3 s" in st or "Salvo às" in st), f"{rp.secs} {val!r} {st!r}")
        r = js_call(app, "window.pywebview.api.set_module_setting('replay', 'secs', '20:00')")
        check("recusa tempo acima de 10 min", str(r).startswith("ERR") and rp.secs == 303, r)
        js_call(app, "window.pywebview.api.set_module_setting('replay', 'secs', '30')")
        pid = rp.proc.pid
        rp.proc.kill()
        check("captura reabre sozinha se cair", wait(lambda: rp.proc and rp.proc.pid != pid and rp.proc.poll() is None, 8))
        js_call(app, "window.pywebview.api.set_module('replay', false)")
        check("Replay desliga e solta o atalho", not rp.running and rp._hid is None and rp.proc is None)

        # ---------------- Clipes (imagem e som de teste)
        cl = app.registry.modules["clips"]
        ccard = "[...document.querySelectorAll('.mod')].find(e => e.querySelector('h3').textContent === 'Clipes')"
        js_call(app, "window.pywebview.api.set_module_setting('clips', 'beep', false)")
        js_call(app, "window.pywebview.api.set_module_setting('clips', 'secs', '15')")
        js_call(app, "window.pywebview.api.set_module('clips', true)")
        check("Clipes liga (gravação + som + atalho)", cl.running and cl.video.alive and cl.audio.alive and cl._hid,
              f"rodando={cl.running} video={cl.video.alive} som={cl.audio.alive} atalho={cl._hid} erro={cl.error!r}")
        check("status 'Gravando'", wait(lambda: "Gravando" in (js(app, f"{ccard}.querySelector('.st').textContent") or ""), 4))
        bar = wait(lambda: (lambda t: "Clipando agora" in t and t)(js(app, "document.querySelector('#rec').textContent") or ""), 4)
        check("barra do topo: 'Clipando agora' com os atalhos do clipe e da gravação longa",
              bar and js(app, "document.querySelectorAll('#hk-chips kbd').length >= 4 && !document.querySelector('#rec-save').hidden"
                             " && !document.querySelector('#rec-long').hidden"), bar)
        fill = wait(lambda: (lambda w: w and w != "0%" and w)(js(app, "document.querySelector('#rec-fill')?.style.width")), 8)
        check("barra do topo: replay ao vivo enche e mostra o tempo",
              fill and "/" in (js(app, "document.querySelector('#rec-time')?.textContent") or ""), fill)
        check("Ajustes, esconder e sair ficam na engrenagem",
              js(app, "!!document.querySelector('#gear [data-page=settings]') && !!document.querySelector('#gear #btn-hide')"
                      " && !!document.querySelector('#gear #btn-quit') && !document.querySelector('#side')"))
        check("gravação longa tem atalho próprio (registrado)", cl._rec_hid is not None, cl.rec_combo)
        r = js_call(app, f"window.pywebview.api.set_module_setting('replay', 'hotkey', '{cl.combo}')")
        check("recusa atalho que já é do outro módulo (Clipes)", str(r).startswith("ERR") and "Clipes" in str(r)
              and rp.combo == "ctrl+shift+f7", r)
        check("medidor mostra o que já está gravado", wait(lambda: (js(app, f"{ccard}.querySelector('.meter.mem b')?.textContent") or "")[:2] in ("4/", "5/", "6/", "7/"), 10),
              js(app, f"{ccard}.querySelector('.meter.mem b')?.textContent"))
        hotkeys.simulate(cl._hid)
        check("atalho salva um MP4", wait(lambda: list(kpaths.CLIPS.glob("Clipe *.mp4")), 12),
              f"{[p.name for p in kpaths.CLIPS.glob('*')] if kpaths.CLIPS.exists() else '-'} erro={cl.save_error}")
        from katana.modules.clips import ingame
        check("aviso no jogo: 'Clipe salvo' com a duração", wait(lambda: ingame.last.get("title") == "Clipe salvo", 6)
              and ingame.last.get("sub", "").endswith(" s"), ingame.last)
        cut = wait(lambda: js(app, "window.__lastCut === true"), 8)
        check("salvar clipe: aviso com o corte de katana", cut, js(app, "document.querySelector('#toast').textContent"))
        mp4s = list(kpaths.CLIPS.glob("Clipe *.mp4"))
        if mp4s:
            pr = json.loads(subprocess.run([str(kpaths.FFPROBE), "-v", "error", "-show_streams", "-show_format", "-of", "json",
                                            str(mp4s[0])], capture_output=True, text=True).stdout or "{}")
            kinds = [(s["codec_type"], s.get("tags", {}).get("handler_name", "") if s["codec_type"] == "audio" else "")
                     for s in pr.get("streams", [])]
            check("clipe tem vídeo + faixas 'Tudo junto', 'Som do PC' e 'Microfone' (sem jogo em tela cheia)",
                  kinds == [("video", ""), ("audio", "Tudo junto"), ("audio", "Som do PC"), ("audio", "Microfone")], kinds)
            dur = float(pr.get("format", {}).get("duration", 0))
            check("clipe tem a duração pedida (até 1 s a mais)", 4 <= dur <= 16.2, f"{dur:.2f} s (gravado há ~6 s)")
        check("status mostra 'Salvo às'", wait(lambda: "Salvo às" in (js(app, f"{ccard}.querySelector('.st').textContent") or ""), 4))
        if mp4s:                               # "Copiar para o Discord" (sem mexer na sua área de transferência)
            from katana.modules.clips import share as kshare
            copied = []
            kshare.copy_file = copied.append
            r = js_call(app, f"window.pywebview.api.clip_discord({json.dumps(mp4s[0].name)})", timeout=120)
            check("Copiar para o Discord: cópia leve até 19,5 MB e vai para a área de transferência",
                  isinstance(r, dict) and r.get("size", 1e9) <= kshare.LIMIT and copied == [r.get("path")]
                  and Path(r["path"]).exists() and mp4s[0].exists(), r)
            check("botão 'Copiar para o Discord' no player", js(app, "!!document.querySelector('#player-discord')"))
            js(app, "go('library')")
            card = wait(lambda: js(app, "document.querySelectorAll('#lib-grid .clip').length") >= 1, 6)
            js(app, "document.querySelector('#lib-grid .clip').click()")
            opened = wait(lambda: js(app, "!document.querySelector('#player').hidden && document.querySelector('#player-title').textContent"), 4)
            check("clipe novo aparece em Clipes e abre ao clicar", card and opened and opened.startswith("Clipe"), opened)
            hero = wait(lambda: js(app, "document.querySelector('#hero-title')?.textContent"), 4)
            check("destaque mostra o clipe mais novo", hero and hero == js(app, "Arena.hero(LIB.list).title"), hero)
            chips = js(app, "[...document.querySelectorAll('#gal-chips .gchip')].map(c => c.querySelector('.t').textContent).join('|')")
            check("filtros viram chips (começa em Tudo)", chips and chips.startswith("Tudo"), chips)
            check("lateral da galeria saiu; armazenamento no rodapé",
                  js(app, "!document.querySelector('.gal-side') && !!document.querySelector('#lib-foot #lib-folder')"))
            pv = wait(lambda: js(app, "(v => !!v && v.muted && v.loop)(document.querySelector('#hero-media video.pv'))"), 4)
            check("destaque tem vídeo de prévia sem som", pv, pv)
            js(app, "katanaVisible(false)")
            check("janela escondida: nenhuma prévia tocando nem carregada",
                  js(app, "[...document.querySelectorAll('video.pv')].every(v => v.paused && !v.getAttribute('src'))"))
            js(app, "katanaVisible(true)")
            check("janela de volta: o destaque volta a tocar",
                  wait(lambda: js(app, "!!document.querySelector('#hero-media video.pv')?.getAttribute('src')"), 4))
            acc = wait(lambda: (lambda v: v.startswith("#") and v)(js(app, "document.body.style.getPropertyValue('--accent').trim()") or ""), 4)
            check("cor de destaque definida pelo clipe em destaque (ou o vermelho padrão)", acc and len(acc) == 7, acc)
            # ver e editar na mesma tela: faixas no painel, régua de tempo, "Salvar" só depois de editar
            ntr = wait(lambda: js(app, "document.querySelectorAll('#ed-tracks .ed-track').length"), 4)
            check("clipe aberto já é o editor: faixas de som, régua e 'Salvar' escondido sem edição",
                  ntr and js(app, "document.querySelector('#ed-export').hidden && !!document.querySelector('#ed-ruler i.M')"), ntr)
            js(app, "document.querySelector('#ed-tracks input').click()")
            check("desligar uma faixa mostra 'Salvar clipe editado'",
                  wait(lambda: js(app, "!document.querySelector('#ed-export').hidden && !document.querySelector('#pl-edit').hidden"), 3))
            js(app, "document.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape'}))")
            check("Esc fecha o clipe aberto", wait(lambda: js(app, "document.querySelector('#player').hidden"), 3))
            # clipe salvo com a janela escondida (jogando): ao abrir, ele entra com o corte e a marca "Novo"
            import shutil
            js(app, "window.__lastCut = false")
            app.hide()
            time.sleep(0.5)
            extra = kpaths.CLIPS / "Clipe 2099-01-01 00-00-00.mp4"
            shutil.copy(mp4s[0], extra)
            time.sleep(0.3)
            app.show()
            sel = f"[...document.querySelectorAll('#lib-grid .clip')].find(e => e.dataset.name === {json.dumps(extra.name)})"
            newc = wait(lambda: js(app, f"(el => !!el && el.classList.contains('new') && !!el.querySelector('.new-tag'))({sel})"), 6)
            check("clipe salvo com a janela fechada: ao abrir aparece com 'Novo' e o corte",
                  newc and js(app, "window.__lastCut === true"), js(app, "document.querySelector('#toast').textContent"))
            seen = wait(lambda: (app.config["app"].get("clips_seen") or 0) >= extra.stat().st_mtime - 1, 3)
            check("o Katana lembra o último clipe visto", seen, app.config["app"].get("clips_seen"))
            js(app, "katanaVisible(false)")
            js(app, "katanaVisible(true)")
            check("a marca 'Novo' some depois que a janela é escondida de novo",
                  wait(lambda: js(app, f"(el => !!el && !el.classList.contains('new'))({sel})"), 3))
            check("o clipe novo está tocando no destaque (segura o arquivo)",
                  wait(lambda: js(app, f"(document.querySelector('#hero-media video.pv')?.getAttribute('src') || '').includes({json.dumps(quote(extra.name))})"), 4))
            js(app, "pvFree()")                 # o que a tela faz antes de apagar/renomear
            freed = False
            for _ in range(30):
                try:
                    extra.unlink()
                    freed = True
                    break
                except PermissionError:
                    time.sleep(0.1)
            check("antes de apagar, a prévia solta o arquivo (o Windows deixa apagar)", freed)
            js(app, "loadLibrary()")
            check("depois, o destaque volta a tocar o mais novo",
                  wait(lambda: js(app, "!!document.querySelector('#hero-media video.pv')?.getAttribute('src')"), 4))
            info = js_call(app, "window.pywebview.api.share_info()")
            check("links: vem ligado, sem endereço de servidor na tela e nada é enviado sem clicar",
                  isinstance(info, dict) and info["on"] and "server" not in info and "links" not in info
                  and not info["agreed"] and not js(app, "!!document.querySelector('#share-server')"), info)
            # desliga pelo interruptor de Ajustes → Compartilhar, como a pessoa faria
            shown = js(app, "!document.querySelector('#player-share').hidden")
            js(app, "document.querySelector('#share-on').click()")
            hid = wait(lambda: js(app, "document.querySelector('#player-share').hidden"), 4)
            off = js_call(app, "window.pywebview.api.share_info()")
            check("links: desligar em Ajustes esconde o botão Criar link", shown and hid and isinstance(off, dict) and not off["on"], off)
            js(app, "document.querySelector('#share-on').click()")
            check("links: ligar de novo mostra o botão", wait(lambda: js(app, "!document.querySelector('#player-share').hidden"), 4))
        js_call(app, "window.pywebview.api.set_module_setting('clips', 'fps', '30')")
        check("trocar para 30 fps recomeça a gravação", wait(lambda: cl.video.alive and cl.video.buffered > 1, 8))
        wait(lambda: len(cl.video.segs) >= 3, 6)
        ffpid = cl.video.proc.pid
        n_before = len(cl.video.segs)
        t_kill = time.time()
        cl.video.proc.kill()
        back = wait(lambda: cl.video.proc and cl.video.proc.pid != ffpid and cl.video.alive, 8)
        check("gravação reabre sozinha se cair (em até 2 s)", back and time.time() - t_kill < 2, f"{time.time() - t_kill:.1f} s")
        check("ao reabrir, guarda o que já estava gravado", len(cl.video.segs) >= n_before > 0,
              f"{n_before} pedaços antes, {len(cl.video.segs)} depois")
        js_call(app, "window.pywebview.api.set_module_setting('clips', 'secs', '303')")
        note = js(app, f"{ccard}.querySelector('.field.duration .dur-note').textContent") or ""
        check("Clipes: tempo livre muda a gravação na hora (sem reiniciar) e mostra o custo",
              cl.secs == 303 and cl.video.keep == int(305 / 1) + 3 and cl.video.proc.pid != ffpid and cl.video.alive
              and "no disco" in note, f"keep={cl.video.keep} nota={note!r}")
        js_call(app, "window.pywebview.api.set_module_setting('clips', 'secs', '15')")
        js_call(app, "window.pywebview.api.set_module('clips', false)")
        check("Clipes desliga: solta atalho, fecha FFmpeg e apaga os pedaços",
              not cl.running and cl._hid is None and not cl.video.alive and not kpaths.CLIPBUF.exists())

        # ---------------- Perfis de Áudio (dispositivos de mentira)
        ap = app.registry.modules["audio_profiles"]
        pcard = "[...document.querySelectorAll('.mod')].find(e => e.querySelector('h3').textContent.includes('Perfis'))"
        js_call(app, "window.pywebview.api.set_module('audio_profiles', true)")
        check("Perfis de Áudio liga", ap.running, ap.error or "")
        check("lista vazia com explicação", wait(lambda: js(app, f"!!{pcard}.querySelector('.pempty')"), 3))
        # cria "Fone" (estado atual do fake) pela caixa de texto, como a pessoa faria
        js(app, f"{pcard}.querySelector('.pnew input').value = 'Fone para call'; "
                f"{pcard}.querySelector('.pnew button').click()")
        check("cria perfil pelo formulário", wait(lambda: len(ap.profiles) == 1, 4), [p["name"] for p in ap.profiles])
        ap.dev.call({"cmd": "apply", "out": "o2", "in": "i2", "comm": True, "vol_out": 80, "vol_in": 100})  # muda "no Windows"
        js_call(app, "window.pywebview.api.set_module_setting('audio_profiles', 'create', 'Caixa de som')")
        check("segundo perfil guarda outra saída e volumes",
              len(ap.profiles) == 2 and ap.profiles[1]["out"]["name"] == "Caixa de som (Teste)" and ap.profiles[1]["vol_out"] == 80,
              ap.profiles[1] if len(ap.profiles) > 1 else "")
        r = js_call(app, "window.pywebview.api.set_module_setting('audio_profiles', 'create', 'caixa de SOM')")
        check("recusa nome repetido", isinstance(r, str) and "Já existe" in r, r)
        fone = ap.profiles[0]["id"]
        js(app, f"[...{pcard}.querySelectorAll('.prow')][0].querySelector('[data-act=apply]').click()")
        check("botão 'Usar' troca saída, mic e volume",
              wait(lambda: ap.state.get("default_out") == "o1" and ap.state.get("vol_out") == 50, 4), ap.state.get("default_out"))
        check("perfil ativo marcado na lista",
              wait(lambda: js(app, f"{pcard}.querySelector('.prow.active .pname')?.textContent") == "Fone para call", 4))
        items = ap.tray_items()
        check("menu da bandeja lista os perfis com o ativo marcado",
              [i[0] for i in items] == ["Fone para call", "Caixa de som"] and items[0][2] and not items[1][2])
        js_call(app, "window.pywebview.api.set_module_setting('audio_profiles', 'hotkeys', true)")
        check("atalhos Ctrl+Alt+1.. registrados", len(ap._hids) + len(ap._hk_skipped) == 2, ap._hk_skipped)
        if len(ap._hids) == 2:
            hotkeys.simulate(ap._hids[1])
            check("Ctrl+Alt+2 aplica o segundo perfil", wait(lambda: ap.state.get("default_out") == "o2", 4))
        js_call(app, "window.pywebview.api.set_module_setting('audio_profiles', 'move', {id: '%s', delta: 1})" % fone)
        js_call(app, "window.pywebview.api.set_module_setting('audio_profiles', 'rename', {id: '%s', name: 'Fone'})" % fone)
        check("mover e renomear", [p["name"] for p in ap.profiles] == ["Caixa de som", "Fone"], [p["name"] for p in ap.profiles])
        ap.profiles[0]["out"] = {"id": "zz", "name": "Headset sumido"}
        r = js_call(app, "window.pywebview.api.set_module_setting('audio_profiles', 'apply', '%s')" % ap.profiles[0]["id"])
        check("aparelho desconectado: erro claro", isinstance(r, str) and "Headset sumido" in r and "não está conectado" in r, r)
        js_call(app, "window.pywebview.api.set_module_setting('audio_profiles', 'delete', '%s')" % ap.profiles[0]["id"])
        check("excluir perfil", [p["name"] for p in ap.profiles] == ["Fone"])
        js_call(app, "window.pywebview.api.set_module('audio_profiles', false)")
        check("Perfis desliga e solta atalhos e o processo auxiliar", not ap.running and not ap._hids and ap.dev.proc is None)

        # ---------------- Faxina honesta (pasta falsa)
        old = TMP / "win" / "temp" / "velho.tmp"
        old.parent.mkdir(parents=True, exist_ok=True)
        old.write_bytes(b"x" * 3000)
        os.utime(old, (time.time() - 3 * 86400,) * 2)
        fx = app.registry.modules["cleanup"]
        fcard = "[...document.querySelectorAll('.mod')].find(e => e.querySelector('h3').textContent === 'Faxina honesta')"
        check("Faxina no quadro Outros com ícone próprio",
              js(app, f"{fcard}?.closest('.cat').querySelector('h2').textContent === 'Outros' && "
                      f"{fcard}.querySelector('.mod-ico svg') !== null"))
        js_call(app, "window.pywebview.api.set_module('cleanup', true)")
        check("Faxina liga sem fazer nada sozinha", fx.running and not fx.items and not fx.scanning)
        check("botão Analisar aparece", wait(lambda: js(app, f"!!{fcard}.querySelector('.cl-scan')"), 3))
        js(app, f"{fcard}.querySelector('.cl-scan').click()")
        check("Analisar lista os itens com tamanho",
              wait(lambda: not fx.scanning and js(app, f"{fcard}.querySelectorAll('.cl-row').length") >= 8
                   and js(app, f"!{fcard}.querySelector('.cl-scan').disabled"), 8),
              js(app, f"{fcard}.querySelectorAll('.cl-row').length"))
        sz = js(app, f"[...{fcard}.querySelectorAll('.cl-row')].find(r => r.querySelector('.cl-name').textContent === "
                     f"'Arquivos temporários').querySelector('.cl-size').textContent")
        check("tamanho dos temporários na tela", sz == "3 KB", sz)
        check("botão Limpar mostra o total marcado",
              "(3 KB)" in (js(app, f"{fcard}.querySelector('.cl-go').textContent") or ""))
        js(app, f"[...{fcard}.querySelectorAll('.cl-row input')].find(i => i.dataset.id === 'temp').click()")
        check("desmarcar pela tela salva", wait(lambda: fx.cfg.get("checked", {}).get("temp") is False, 3))
        js(app, f"[...{fcard}.querySelectorAll('.cl-row input')].find(i => i.dataset.id === 'temp').click()")
        wait(lambda: fx.cfg.get("checked", {}).get("temp") is True, 3)
        js_call(app, "window.pywebview.api.set_module_setting('cleanup', 'clean', true)")   # o confirm() fica na tela
        check("Limpar apaga e mostra o relatório",
              wait(lambda: not old.exists() and js(app, f"{fcard}.querySelector('.cl-report').textContent")
                   .startswith("Liberou 3 KB"), 8), js(app, f"{fcard}.querySelector('.cl-report').textContent"))
        # registros do Windows: 2 confirmações na tela (o confirm() do navegador é trocado por um contador)
        wer = TMP / "win" / "local" / "Microsoft" / "Windows" / "WER" / "ReportArchive" / "r1" / "Report.wer"
        wer.parent.mkdir(parents=True, exist_ok=True)
        wer.write_bytes(b"x" * 700)
        js(app, f"{fcard}.querySelector('.cl-scan').click()")
        wait(lambda: not fx.scanning and js(app, f"!{fcard}.querySelector('.cl-scan').disabled"), 8)
        werbox = f"[...{fcard}.querySelectorAll('.cl-row input')].find(i => i.dataset.id === 'wer')"
        check("relatórios de erro aparecem desmarcados e com aviso de registro",
              js(app, f"!{werbox}.checked && {werbox}.closest('.cl-row').querySelector('.cl-tag')?.textContent") ==
              "REGISTRO DO WINDOWS")
        js(app, "window._asks = []; window.confirm = (m) => { window._asks.push(m); return false; }")
        js(app, f"{werbox}.click()")
        time.sleep(0.6)
        check("cancelar a 1ª confirmação deixa desmarcado", "wer" not in fx._logs_on and
              js(app, f"!{werbox}.checked && window._asks.length === 1 && window._asks[0].includes('1 de 2')"))
        js(app, "window._asks = []; window.confirm = (m) => { window._asks.push(m); return true; }")
        js(app, f"{werbox}.click()")
        check("aceitar a 1ª marca o registro", wait(lambda: "wer" in fx._logs_on, 3))
        wait(lambda: js(app, f"!{fcard}.querySelector('.cl-go').disabled"), 3)
        js(app, "window._asks = []; window.confirm = (m) => { window._asks.push(m); return window._asks.length < 2; }")
        js(app, f"{fcard}.querySelector('.cl-go').click()")
        time.sleep(0.8)
        check("Limpar pede 2 confirmações; cancelar a 2ª não apaga nada",
              wer.exists() and js(app, "window._asks.length === 2 && window._asks[1].includes('2 de 2')"),
              js(app, "window._asks.length"))
        js(app, "window._asks = []; window.confirm = (m) => { window._asks.push(m); return true; }")
        js(app, f"{fcard}.querySelector('.cl-go').click()")
        check("com as 2 confirmações, apaga e desmarca", wait(lambda: not wer.exists() and not fx.cleaning, 8)
              and wait(lambda: "wer" not in fx._logs_on, 3))
        js_call(app, "window.pywebview.api.set_module('cleanup', false)")

        # ---------------- Modo Jogo (a detecção fica desligada: um jogo seu aberto não pode mexer no teste)
        from katana.modules import game_mode as kgm
        kgm.GameMode.detect = staticmethod(lambda *a: None)
        gmm = app.registry.modules["game_mode"]
        gcard = "[...document.querySelectorAll('.mod')].find(e => e.querySelector('h3').textContent === 'Modo Jogo')"
        check("Modo Jogo com ícone próprio", js(app, f"{gcard}.querySelector('.mod-ico').innerHTML.includes('M8 10.5v3')"))
        # programa aberto DEPOIS de abrir as opções aparece na lista sozinho (sem fechar e abrir o Katana)
        import psutil as _ps
        from types import SimpleNamespace as _NS
        _real_iter = _ps.process_iter

        class _Fake:
            info = {"name": "katana_teste_novo.exe", "exe": r"C:\Teste\katana_teste_novo.exe", "memory_info": _NS(rss=9_000_000_000)}

        js(app, f"{gcard}.querySelector('.mod-more').click()")
        has = f"[...{gcard}.querySelectorAll('.ap-add option')].some(o => o.value === 'katana_teste_novo.exe')"
        before = js(app, has)
        _ps.process_iter = lambda *a, **k: [*_real_iter(*a, **k), _Fake()]
        try:
            appeared = wait(lambda: js(app, has), 9)
        finally:
            _ps.process_iter = _real_iter
        gone = wait(lambda: not js(app, has), 9)
        js(app, "document.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape'}))")
        check("Modo Jogo: programa aberto depois entra na lista sozinho, e sai quando fecha", not before and appeared and gone,
              f"antes={before} apareceu={appeared} sumiu={gone}")
        js_call(app, "window.pywebview.api.set_module('game_mode', true)")
        check("Modo Jogo liga e espera um jogo", gmm.running and
              wait(lambda: js(app, f"{gcard}.querySelector('.st').textContent") == "Esperando um jogo em tela cheia", 3))
        check("lista de jogos vazia explica o que fazer",
              wait(lambda: "Abra um jogo" in (js(app, f"{gcard}.querySelector('.gm-list').textContent") or ""), 3))
        opts = js(app, f"[...{gcard}.querySelectorAll('select')][0].options.length")
        check("perfil ao jogar lista 'Não trocar' + os perfis salvos", opts == 1 + len(app.registry.modules['audio_profiles'].profiles), opts)
        gmm.cfg.setdefault("games", {})["teste.exe"] = {"name": "Jogo de teste", "on": True, "profile": "default", "first": 1}
        js_call(app, "window.pywebview.api.set_module_setting('game_mode', 'overlay', true)")
        check("jogo aparece na lista com liga/desliga e perfil",
              wait(lambda: js(app, f"{gcard}.querySelector('.gm-row .gm-name')?.textContent") == "Jogo de teste", 3))
        js(app, f"{gcard}.querySelector('.gm-row input').click()")
        check("desligar o jogo pela lista salva", wait(lambda: gmm.cfg["games"]["teste.exe"]["on"] is False, 3))
        js_call(app, "window.pywebview.api.set_module('game_mode', false)")
        check("Modo Jogo desliga", not gmm.running)

        # liga o módulo de teste pela interface
        js_call(app, "window.pywebview.api.set_module('demo', true)")
        demo = app.registry.modules["demo"]
        check("módulo liga", demo.running)
        time.sleep(2.3)
        st = js(app, "[...document.querySelectorAll('.mod')].find(e => e.querySelector('h3').textContent.includes('teste')).querySelector('.st').textContent")
        check("status ao vivo chega na interface", st and st.startswith("Ligado há") and not st.endswith(" 0 s"), st)
        check("card fica verde", js(app, "document.querySelectorAll('.mod.running').length") == 1)

        # erro ao ligar
        js_call(app, "window.pywebview.api.set_module('demo', false)")
        check("módulo desliga", not demo.running)
        js_call(app, "window.pywebview.api.set_module_setting('demo', 'fail', true)")
        js_call(app, "window.pywebview.api.set_module('demo', true)")
        check("falha ao ligar vira erro visível", demo.error and js(app, "document.querySelectorAll('.mod.error').length") == 1,
              demo.error)
        js_call(app, "window.pywebview.api.set_module_setting('demo', 'fail', false)")
        js_call(app, "window.pywebview.api.set_module('demo', true)")
        check("liga de novo depois de corrigir", demo.running and not demo.error)

        # iniciar com o Windows
        js_call(app, "window.pywebview.api.set_startup(true)")
        lnk = paths.STARTUP_LNK
        check("atalho de inicialização criado", lnk.exists(), str(lnk))
        if lnk.exists():
            import win32com.client
            s = win32com.client.Dispatch("WScript.Shell").CreateShortcut(str(lnk))
            check("atalho aponta para pythonw -m katana --tray",
                  s.TargetPath.lower().endswith("pythonw.exe") and "--tray" in s.Arguments, f"{s.TargetPath} {s.Arguments}")
        js_call(app, "window.pywebview.api.set_startup(false)")
        check("atalho removido", not lnk.exists())

        # botão X esconde em vez de fechar
        h = wait(hwnd_katana)
        check("janela visível", h and win32gui.IsWindowVisible(h))
        check("janela abre maximizada (tela cheia)", h and win32gui.GetWindowPlacement(h)[1] == win32con.SW_SHOWMAXIMIZED,
              h and win32gui.GetWindowPlacement(h))
        win32gui.PostMessage(h, win32con.WM_CLOSE, 0, 0)
        check("X esconde a janela", wait(lambda: not win32gui.IsWindowVisible(h), 4))
        check("app continua rodando", not app.quitting and demo.running)

        # segunda instância: sai e traz a primeira de volta
        env = dict(os.environ)
        r = subprocess.run([sys.executable, "-m", "katana"], cwd=ROOT, env=env, timeout=30)
        check("segunda instância sai sozinha", r.returncode == 0, f"código {r.returncode}")
        check("primeira janela reaparece", wait(lambda: win32gui.IsWindowVisible(h), 5))
        check("volta da bandeja maximizada",
              wait(lambda: win32gui.GetWindowPlacement(h)[1] == win32con.SW_SHOWMAXIMIZED, 3), win32gui.GetWindowPlacement(h))
        win32gui.ShowWindow(h, win32con.SW_MINIMIZE)
        time.sleep(0.5)
        app.show()
        check("minimizada e aberta de novo: maximizada",
              wait(lambda: win32gui.GetWindowPlacement(h)[1] == win32con.SW_SHOWMAXIMIZED, 3), win32gui.GetWindowPlacement(h))

        # config salva
        app.config.flush()
        cfg = json.loads(paths.CONFIG.read_text(encoding="utf-8"))
        check("config lembra o módulo ligado", cfg["modules"]["demo"]["enabled"] is True)
        cmc = cfg["modules"].get("clean_mic", {})
        check("config lembra ambiente/intensidade e não salva o 'comparar'",
              cmc.get("preset") == "radio" and cmc.get("intensity") == 40 and "bypass" not in cmc, str(cmc))
        check("first_run desligado após a 1ª vez", cfg["app"]["first_run"] is False)
    except Exception as e:
        check("driver sem exceção", False, repr(e))
    finally:
        js(app, "window.pywebview.api.quit()")


def main() -> int:
    logs.setup()
    assert single.acquire(), "já existe um Katana aberto: feche antes de testar"
    app = kapp.App(tray_only=False)
    orig = app._after_start

    def after():
        orig()
        threading.Thread(target=driver, args=(app,), daemon=True).start()
    app._after_start = after
    t0 = time.monotonic()
    app.run()
    check("Sair fecha o app", True, f"{time.monotonic() - t0:.1f}s de teste")
    log = (paths.LOGS / "katana.log").read_text(encoding="utf-8")
    check("log sem erro não tratado", "erro não tratado" not in log)
    bad = [r for r in results if not r[1]]
    print(f"\n{len(results) - len(bad)}/{len(results)} ok  (dados de teste em {TMP})")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
