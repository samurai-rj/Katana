# Interface "Arena": etapa 1 (Galeria) – Plano de construção

> **Para agentes:** sub-skill obrigatória: use superpowers:subagent-driven-development ou superpowers:executing-plans para executar este plano tarefa por tarefa. Os passos usam caixas (`- [ ]`) para acompanhar o andamento.

**Objetivo:** trocar o visual da tela de Clipes pela direção "Arena":
- barra do topo com o replay ao vivo;
- destaque do último clipe;
- filtros em chips;
- as 4 ideias: prévia viva, barra do replay, cor por jogo e corte de katana.

Tudo isso sem mudar o que o Katana faz por dentro.

**Arquitetura:**
- Continua em HTML, CSS e JS simples no pywebview.
- As contas puras (cor de destaque, enchimento do replay, clipe em destaque) vão para um arquivo novo, `ui/arena.js`, testado com Node.
- O resto é troca de marcação e estilo em `ui/index.html`, `ui/app.css` e `ui/app.js`, mantendo os IDs que os testes e o JS já usam.
- O Python ganha só um aviso para a página quando a janela some ou volta.

**Tecnologia:** pywebview (WebView2), JS sem framework, Node (só nos testes), Python 3 (smoke_app).

**Design:** `docs/superpowers/specs/2026-12-14-interface-arena-design.md`. Quem executar lê o design e este plano.

## Restrições globais

- Nada que funciona hoje pode quebrar:
  - seleção de vários clipes (Ctrl ou Shift + clique, Esc, apagar com o diálogo);
  - o player e o editor;
  - "Criar link" e "Copiar para o Discord";
  - os atalhos;
  - o aviso de atualização.
- Os IDs abaixo continuam existindo, com o mesmo papel, porque o JS e o `tests/smoke_app.py` dependem deles:
  - `#nav` (com `data-page`, e `#nav .on` mostra "Clipes" na tela inicial);
  - `#rec`, `#now-sub`, `#rec-text`, `#hk-chips`, `#rec-save`, `#rec-long`, `#rec-on`;
  - `#ver`, `#btn-hide`, `#btn-quit`;
  - `#lib-grid` (com `.clip`), `#lib-search`, `#lib-sort`;
  - `#sel-*`, `#lib-folder`, `#disk-bar`, `#lib-sum`, `#lib-empty`, `#lib-none`;
  - `#player` e tudo dentro dele.
- Animações de 150 a 300 ms nas transições. O corte de katana leva menos de meio segundo. Com `prefers-reduced-motion: reduce`, nada se mexe.
- Só um vídeo de prévia toca por vez. Com a janela escondida ou minimizada, nenhum toca.
- Cor padrão: o vermelho do Katana, `#e5322d`. A cor por jogo só vale se o texto continuar legível: contraste de pelo menos 4,5 contra `#0b0c0e`.
- Visual: referência de "sensação Medal" sem copiar telas, logo ou cores. O logo continua sendo o SVG atual da katana.
- Testes nunca usam a tela, os clipes ou o conteúdo reais do usuário. A prévia visual usa o mock de `scratchpad\uiprev\make.py`, e se ele tiver sumido, quem executar recria um mock equivalente. O smoke_app usa as pastas de teste que ele mesmo cria.
- Não gerar build, não enviar e não publicar. Só commits locais, um por tarefa.
- Toda a interface em pt-BR.

## Pontos de atenção na revisão

1. **Nenhum clipe ainda:** o destaque mostra como gravar o primeiro, com o botão "Ligar a gravação" (ou o atalho, se já estiver gravando). Sem erro no console e sem chips vazios.
2. **Vídeo que não carrega** (arquivo apagado por fora ou formato estranho): o destaque e a prévia ficam na miniatura parada, sem ícone de erro nem tela preta.
3. **Gravação desligada ou com erro:** a barra do replay mostra "Gravação desligada" e "Ligar a gravação", ou o texto do erro. Nunca `NaN` nem barra estourada (`secs` = 0, `buf` > `secs`).
4. **Miniatura escura ou cinza** (cena noturna, menu do jogo): a cor de destaque volta para o vermelho, sem ficar marrom-escuro ilegível.
5. **Janela estreita** (largura mínima do app): a barra do topo não quebra em duas linhas e os chips rolam para o lado.

---

### Tarefa 1: as contas da Arena (`ui/arena.js`)

**Arquivos:**
- Criar: `ui/arena.js`
- Criar: `tests/arena_test.mjs`

**Interfaces:**
- Produz `globalThis.Arena`, que também é `module.exports` quando existir `module`, com:
  - `Arena.fill(buf: number, secs: number) -> { pct: number, label: string }`
    - `pct` entre 0 e 100;
    - `label` no formato `"0:24 / 0:30"`;
    - com `secs <= 0` devolve `{ pct: 0, label: "" }`.
  - `Arena.accentFromPixels(data: Uint8ClampedArray) -> string | null`
    - recebe pixels RGBA;
    - devolve `"#rrggbb"` legível ou `null` (escuro, claro ou cinza demais).
  - `Arena.accentFromImage(src: string) -> Promise<string | null>`
    - desenha `src` num canvas 24×24 e chama `accentFromPixels`;
    - `null` se der erro.
  - `Arena.hero(list: Clip[]) -> Clip | null`: o de maior `mtime`.
  - `Arena.DEFAULT_ACCENT = "#e5322d"`.

- [ ] **Passo 1: escrever o teste que falha** em `tests/arena_test.mjs`:
  - carrega com `createRequire(import.meta.url)("../ui/arena.js")`;
  - imprime `OK`/`FALHOU` por verificação, como os outros testes do projeto;
  - termina com código 1 se algo falhar.

  Verificações:
  - `fill(12, 30)` → `{ pct: 40, label: "0:12 / 0:30" }`
  - `fill(45, 30)` → `pct` 100, `label` `"0:30 / 0:30"`
  - `fill(5, 0)` → `{ pct: 0, label: "" }`
  - `fill(NaN, 30)` → `pct` 0
  - `accentFromPixels` de 576 pixels todos `[200, 30, 120, 255]` → string `#` com contraste ≥ 4,5 contra `#0b0c0e`
  - `accentFromPixels` de pixels todos `[20, 20, 22, 255]` → `null` (escuro)
  - `accentFromPixels` de pixels todos `[128, 128, 128, 255]` → `null` (cinza)
  - `accentFromPixels` de pixels todos `[250, 250, 250, 255]` → `null` (claro)
  - `hero([])` → `null`; `hero([{mtime: 1}, {mtime: 3}, {mtime: 2}]).mtime` → 3

- [ ] **Passo 2: rodar e ver falhar.** `node tests/arena_test.mjs` deve falhar com "Cannot find module".

- [ ] **Passo 3: implementar `ui/arena.js`.**
  - Envolva o arquivo em `(function (g) { … })(globalThis)`.
  - `accentFromPixels`:
    - considere só pixels com saturação HSL ≥ 0,35 e luminosidade entre 0,2 e 0,8;
    - se forem menos de 8% do total, devolva `null`;
    - senão, tire a média em RGB, converta para HSL e suba a luminosidade em passos de 0,04 até o contraste contra `#0b0c0e` chegar a 4,5 (fórmula de luminância relativa do WCAG).

- [ ] **Passo 4: rodar e ver passar.** `node tests/arena_test.mjs` deve imprimir só `OK` e terminar com código 0.

- [ ] **Passo 5: incluir o script na página.** Em `ui/index.html`, coloque `<script src="arena.js"></script>` antes de `app.js`.

- [ ] **Passo 6: commit.** `git add -- ui/arena.js tests/arena_test.mjs ui/index.html` e `git commit -m "Arena: contas da cor, do replay e do destaque (com teste)"`.

### Tarefa 2: casca nova e barra do topo com o replay ao vivo

**Arquivos:**
- Modificar: `ui/index.html` (sai o `<aside id="side">`; o `<header id="top">` vira a barra Arena)
- Modificar: `ui/app.css` (`body` deixa de ter a coluna do trilho; estilos da barra)
- Modificar: `ui/app.js` (`paintNow`, `renderRec`, `liveNow`, `go`)
- Teste: `tests/smoke_app.py`

**Interfaces:**
- Consome `Arena.fill`.
- Produz:
  - `#rec-fill`, um `<i>` dentro de `#rec` cuja largura é `Arena.fill(d.buf, d.secs).pct + "%"`;
  - `#rec-time` com o `label`;
  - um menu da engrenagem `#gear` com `[data-page=settings]`, `#btn-hide`, `#btn-quit` e `#ver`.

Como fica a barra, da esquerda para a direita:
1. a marca, com o SVG da katana e "KATANA";
2. `#nav`, com os botões `data-page="library"` ("Clipes") e `data-page="modules"` ("Ferramentas");
3. um espaço;
4. `#rec`, a pílula do replay: ponto pulsando, `#now-sub`, `#rec-text`, a faixa `#rec-fill` e `#rec-time`;
5. `#hk-chips` (`#rec-save` e `#rec-long`);
6. `#rec-on`;
7. a engrenagem `#gear`.

O botão "Ajustes" com `data-page="settings"` fica dentro do menu da engrenagem. O `go(page)` já cuida de qualquer `[data-page]`, então confira que ele marca `.on` só nos botões de `#nav`.

- [ ] **Passo 1: escrever os testes que falham** em `tests/smoke_app.py`, logo depois de "barra do topo: 'Clipando agora'…":

  ```python
  fill = wait(lambda: (lambda w: w and w != "0%" and w)(js(app, "document.querySelector('#rec-fill').style.width")), 8)
  check("barra do topo: replay ao vivo enche e mostra o tempo",
        fill and "/" in (js(app, "document.querySelector('#rec-time').textContent") or ""), fill)
  check("Ajustes, esconder e sair ficam na engrenagem",
        js(app, "!!document.querySelector('#gear [data-page=settings]') && !!document.querySelector('#gear #btn-hide')"
                " && !!document.querySelector('#gear #btn-quit') && !document.querySelector('#side')"))
  ```

- [ ] **Passo 2: rodar e ver falhar.**
  - Comando: `.\.venv\Scripts\python.exe tests\smoke_app.py`
  - Esperado: as duas verificações novas FALHAM.
  - Também aparecem as 3 falhas já conhecidas e que não têm relação com isto:
    - "gravação longa tem atalho próprio", quando o Katana do usuário está aberto;
    - 2 da Faxina, que oscilam.

- [ ] **Passo 3: implementar** a marcação, os estilos e:
  - `liveNow(d)` atualiza `#rec-fill` e `#rec-time` com `Arena.fill(d.buf, d.secs)`;
  - `renderRec` zera a faixa quando a gravação está desligada ou com erro (ponto de atenção 3);
  - o menu da engrenagem abre no clique e fecha com clique fora ou com Esc;
  - largura mínima: nada quebra linha. O texto de `#rec-text` corta com reticências (ponto de atenção 5).

- [ ] **Passo 4: rodar e ver passar.** `.\.venv\Scripts\python.exe tests\smoke_app.py`: as verificações novas e as antigas da barra ("Clipando agora", "abre na tela Clipes") dão OK. Só sobram as 3 falhas conhecidas.

- [ ] **Passo 5: olhar no navegador.** Gere a prévia com o mock (`scratchpad\uiprev\make.py`, servindo na porta 8799, nunca na 8765) e confira:
  - a barra em largura cheia e na largura mínima;
  - o menu da engrenagem;
  - a gravação desligada.

  Pare o servidor da prévia no fim.

- [ ] **Passo 6: commit** dos arquivos da tarefa: `"Arena: barra do topo com replay ao vivo e engrenagem"`.

### Tarefa 3: galeria Arena (destaque, chips, grade e rodapé)

**Arquivos:**
- Modificar: `ui/index.html` (sai a `.gal-side`; entram `#lib-hero`, `#gal-chips` e `#lib-foot`)
- Modificar: `ui/app.css`
- Modificar: `ui/app.js` (`renderSide` vira `renderChips`; `renderLibrary` chama `renderHero`)
- Teste: `tests/smoke_app.py`

**Interfaces:**
- Consome `Arena.hero`.
- Produz:
  - `renderHero()`, que preenche `#lib-hero` com:
    - `#hero-title`;
    - `#hero-when` (via `fmtAgo`);
    - os botões `#hero-play` (abre o player), `#hero-share` (o mesmo que `shareClip`, ou "Copiar para o Discord" se o compartilhamento estiver desligado) e `#hero-edit` (abre o player);
    - `#hero-media`, o contêiner onde a Tarefa 4 coloca o vídeo, com a miniatura como fundo.
  - `renderChips()`, que preenche `#gal-chips` com um `button.chip` por tipo (mesmas regras de `KINDS` de hoje) e por jogo (com ícone). O chip ativo tem `.on`.
  - `#lib-foot` contém `#disk-bar`, `#lib-sum` e `#lib-folder`.
  - `#lib-search`, `#lib-sort` e `#sel-start` ficam na ponta direita da linha de chips.

- [ ] **Passo 1: escrever os testes que falham** em `tests/smoke_app.py`, logo depois de "clipe novo aparece em Clipes e abre ao clicar":

  ```python
  js(app, "go('library')")
  hero = wait(lambda: js(app, "document.querySelector('#hero-title')?.textContent"), 4)
  check("destaque mostra o clipe mais novo", hero and hero == js(app, "Arena.hero(LIB.list).title"), hero)
  chips = js(app, "[...document.querySelectorAll('#gal-chips .chip')].map(c => c.textContent.trim().split(/\\d/)[0].trim()).join('|')")
  check("filtros viram chips (começa em Tudo)", chips and chips.startswith("Tudo"), chips)
  check("lateral da galeria saiu; armazenamento no rodapé",
        js(app, "!document.querySelector('.gal-side') && !!document.querySelector('#lib-foot #lib-folder')"))
  ```

- [ ] **Passo 2: rodar e ver falhar** (`.\.venv\Scripts\python.exe tests\smoke_app.py`). Esperado: as 3 verificações novas FALHAM.

- [ ] **Passo 3: implementar.**
  - Os chips mantêm as regras de hoje: "Com link" só com compartilhamento ligado e algum link, "Gravações" e "Editados" só se existirem.
  - Os chips rolam para o lado em janela estreita.
  - Sem clipes (ponto de atenção 1), `#lib-hero` vira o estado vazio:
    - o texto de `#lib-empty-how`;
    - `#rec-on`, ou o atalho se já estiver gravando;
    - os chips e o rodapé ficam escondidos.
  - Cartões `.clip` maiores, com o visual novo. As ações de hoje continuam lá (`data-act`) e a seleção também (`.pick` e `.sel`).

- [ ] **Passo 4: rodar e ver passar.** smoke_app: as verificações novas dão OK. Também `.\.venv\Scripts\python.exe tests\library_test.py` dá OK.

- [ ] **Passo 5: olhar no navegador com o mock.** Confira:
  - galeria cheia;
  - filtro por jogo;
  - modo seleção (Ctrl + clique, Shift + clique, Esc);
  - estado vazio, com o mock sem clipes;
  - janela estreita.

  Pare o servidor no fim.

- [ ] **Passo 6: commit:** `"Arena: galeria com destaque, chips e rodapé"`.

### Tarefa 4: prévia viva e pausa com a janela escondida

**Arquivos:**
- Modificar: `ui/app.js` (`renderHero` e `clipCard`; nova `katanaVisible`)
- Modificar: `katana/app.py`:
  - `show()` e `hide()` chamam `katanaVisible(true/false)` na página;
  - novos ganchos `events.minimized` e `events.restored`.
- Teste: `tests/smoke_app.py`

**Interfaces:**
- Consome `#hero-media` (Tarefa 3) e `c.url` (`https://clipes.katana/<arquivo>`, que já vem de `list_clips`).
- Produz `window.katanaVisible(on: boolean)`, global: com `false` pausa e descarrega todo vídeo de prévia; com `true` volta a tocar o destaque. O Python chama assim: `self.window.evaluate_js("window.katanaVisible && katanaVisible(false)")`, dentro de `try`.

Regras:
- **Destaque:** `<video muted loop playsinline preload="metadata">` com `src = c.url`. Toca ao renderizar se a janela estiver visível. No `error` do vídeo, remove o `<video>` e fica a miniatura (ponto de atenção 2).
- **Miniatura:** com o mouse parado 250 ms sobre `.thumb`, cria um `<video muted loop>` dentro dela e toca. No `mouseleave`, `pause()`, `removeAttribute("src")`, `load()` e remove o elemento.
- Antes de criar uma prévia nova, para a anterior. Enquanto ela toca, o destaque pausa e volta depois.
- Prévias são marcadas com a classe `.pv`. O `#player-video` nunca é afetado.
- Nada toca no modo seleção.

- [ ] **Passo 1: escrever os testes que falham** em `tests/smoke_app.py`, depois das verificações da Tarefa 3:

  ```python
  check("destaque tem vídeo de prévia sem som", js(app, "(v => !!v && v.muted && v.loop)(document.querySelector('#hero-media video.pv'))"))
  js(app, "katanaVisible(false)")
  check("janela escondida: nenhuma prévia tocando nem carregada",
        js(app, "[...document.querySelectorAll('video.pv')].every(v => v.paused && !v.getAttribute('src'))"))
  js(app, "katanaVisible(true)")
  ```

- [ ] **Passo 2: rodar e ver falhar** (smoke_app). Esperado: as 2 verificações novas FALHAM.

- [ ] **Passo 3: implementar** as regras acima e os ganchos no `app.py`.

- [ ] **Passo 4: rodar e ver passar** (smoke_app).

- [ ] **Passo 5: medir.**
  1. Rode o smoke_app.
  2. Com a galeria aberta e o mouse parado, anote a CPU do processo `msedgewebview2` do teste pelo `tests\memory_idle.py`, ou pela leitura de CPU que ele já faz.
  3. Esconda a janela e meça de novo: deve cair para perto de zero.
  4. Anote os dois números no commit.

- [ ] **Passo 6: commit:** `"Arena: prévia viva (destaque e miniaturas) e pausa com a janela escondida"`.

### Tarefa 5: cor que muda com o jogo

**Arquivos:**
- Modificar: `ui/app.js` (`renderHero`)
- Modificar: `ui/app.css` (troca `var(--red)` por `var(--accent)` no destaque, nos botões principais, nos chips `.on` e em `#rec-fill`)
- Teste: `tests/smoke_app.py`

**Interfaces:**
- Consome `Arena.accentFromImage` e `Arena.DEFAULT_ACCENT`.
- Produz a variável CSS `--accent` em `document.body`. Ela vale `Arena.DEFAULT_ACCENT` até a conta terminar ou quando der `null`.
- Fonte da cor: a miniatura do clipe em destaque (`LIB.thumbs`). Se ela não existir, usa o ícone do jogo (`GAMEICON[c.game]`).
- A cor muda com transição de 300 ms. Botões de perigo (apagar) continuam vermelhos, sempre.

- [ ] **Passo 1: escrever o teste que falha:**

  ```python
  acc = wait(lambda: js(app, "getComputedStyle(document.body).getPropertyValue('--accent').trim()"), 4)
  check("cor de destaque definida (do clipe ou o vermelho padrão)", acc and acc.startswith("#") and len(acc) == 7, acc)
  ```

- [ ] **Passo 2: rodar e ver falhar** (smoke_app).

- [ ] **Passo 3: implementar.**

- [ ] **Passo 4: rodar e ver passar.** Também `node tests/arena_test.mjs` dá OK.

- [ ] **Passo 5: olhar no navegador com o mock.** Troque a miniatura do destaque por uma colorida, uma escura e uma cinza. Confira que a escura e a cinza ficam no vermelho (ponto de atenção 4).

- [ ] **Passo 6: commit:** `"Arena: cor de destaque vem do jogo/clipe"`.

### Tarefa 6: corte de katana ao salvar e cores do player e do editor

**Arquivos:**
- Modificar: `ui/app.js` (`loadLibrary`, no ramo `notify && !first`)
- Modificar: `ui/app.css` (keyframes `cut` e `drop`; botões e cores do `#player` usando `--accent` e o visual novo, sem mudar o layout)
- Teste: `tests/smoke_app.py`

**Interfaces:**
- Quando um clipe novo chega pelo atalho:
  - `#toast` ganha a classe `cut` (o risco de luz passa uma vez, em menos de 500 ms) e o texto continua "Clipe salvo: …";
  - o cartão do clipe novo em `#lib-grid` ganha a classe `drop` (cai para o lugar em 300 ms);
  - as duas classes saem quando a animação termina (`animationend`).
- Nada disso acontece ao abrir o app, ao filtrar ou ao recarregar a lista.
- Com `prefers-reduced-motion: reduce`, só aparece o aviso, sem animação.

- [ ] **Passo 1: escrever o teste que falha**, logo depois de "atalho salva um MP4":

  ```python
  cut = wait(lambda: js(app, "document.querySelector('#toast').classList.contains('cut') || window.__lastCut === true"), 6)
  check("salvar clipe: aviso com o corte de katana", cut, cut)
  ```

  Para a verificação não depender de pegar a classe no meio da animação, o JS marca `window.__lastCut = true` quando aplica o corte.

- [ ] **Passo 2: rodar e ver falhar** (smoke_app).

- [ ] **Passo 3: implementar** o corte, a queda e as cores do player e do editor.

- [ ] **Passo 4: rodar e ver passar.** Rode também, todos com OK:
  - `.\.venv\Scripts\python.exe tests\editor_test.py`
  - `.\.venv\Scripts\python.exe tests\library_test.py`
  - `node tests/arena_test.mjs`

- [ ] **Passo 5: olhar no navegador com o mock.** Dispare o aviso pelo console da prévia: `toast(...)` com a classe `cut` e um cartão com `drop`. Abra o player e confira as cores novas.

- [ ] **Passo 6: commit:** `"Arena: corte de katana ao salvar e cores novas no player"`.

### Tarefa 7: conferência final

**Arquivos:** nenhum novo. Ajustes pequenos, se algum teste apontar.

- [ ] **Passo 1:** rodar tudo:
  - `node tests/arena_test.mjs`
  - `.\.venv\Scripts\python.exe tests\smoke_app.py` (só as 3 falhas conhecidas)
  - `tests\library_test.py`
  - `tests\editor_test.py`
  - `tests\clips_sync.py`

- [ ] **Passo 2:** prévia com o mock, mostrando ao usuário a galeria cheia, o estado vazio, a seleção, o player e a janela estreita. Pare o servidor da prévia no fim.

- [ ] **Passo 3:** conferir os pontos de atenção 1 a 5, um a um, na prévia.

- [ ] **Passo 4:** varredura de vazamento antes de qualquer envio futuro (o mesmo `git grep` de sempre). Neste plano não se envia nada.

- [ ] **Passo 5:** contar ao usuário o que mudou e perguntar se ele quer gerar a versão para testar.
