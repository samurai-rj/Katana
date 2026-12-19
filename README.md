<p align="center"><img src="assets/katana.png" width="96" alt="Katana"></p>
<h1 align="center">Katana</h1>
<p align="center"><b>Ferramentas afiadas para quem joga e faz call no PC.</b><br>Gratuito, em português e de código aberto.<br><a href="https://katana-app.pages.dev">katana-app.pages.dev</a></p>

<p align="center"><img src="docs/katana-demo.gif" width="640" alt="Ctrl+Alt+F9 no meio do jogo: o Katana avisa &quot;Clipe salvo&quot; e o clipe aparece na galeria"></p>

## ⬇️ Baixar

O jeito mais fácil: **[katana-app.pages.dev](https://katana-app.pages.dev)**, um clique em **Baixar para Windows** e o instalador da versão mais nova já vem.

Ou pegue o **`Katana-Setup-v0.7.1.exe`** na página de [Releases](https://github.com/samurai-rj/Katana/releases) e abra. Ele instala o Katana (sem pedir administrador) e, se você quiser, o VB-Cable do Microfone Limpo. Depois de instalado, o próprio Katana avisa quando sai versão nova: um clique em **Atualizar** baixa o instalador oficial daqui, confere o SHA-256, fecha, atualiza e abre de novo.

Prefere sem instalar? Pegue o **`Katana-v0.7.1-windows.zip`**, extraia a pasta e abra **`Katana.exe`**.

> Se o Windows mostrar "O Windows protegeu o computador": **Mais informações → Executar assim mesmo**. Acontece com todo programa novo sem certificado pago; o código está todo aqui e o SHA-256 de cada arquivo está no Release.

## O que é

Um app que fica perto do relógio do Windows e junta ferramentas que fazem falta no PC de quem joga. Cada ferramenta é um **módulo** que você liga e desliga quando quiser.

| Módulo | Status |
|---|---|
| 🎙️ **Microfone Limpo**: tira o barulho de fundo e nivela a voz para o Discord e os jogos, com qualquer placa de vídeo | ✅ pronto |
| ⏪ **Replay de Áudio**: um atalho salva os últimos segundos (até 10 min) do som do PC (e da sua voz) em MP3 | ✅ pronto |
| 🎬 **Clipes**: grava a tela o tempo todo (só os últimos minutos) e um atalho salva um MP4 com o som do jogo, a call do Discord e a sua voz em faixas separadas | ✅ pronto |
| 🎚️ **Perfis de Áudio**: um clique troca fone/caixa, microfone e volumes (`Fone para call`, `Caixa para filme`...) | ✅ pronto |
| 📊 **Overlay de FPS**: FPS, 1% low, CPU e GPU num canto da tela enquanto você joga, sem mexer no jogo | ✅ pronto |
| 🧹 **Faxina honesta**: mostra o que ocupa espaço (temporários, caches de jogo, Discord, FiveM, clipes antigos), explica cada item e limpa só o que você marcar | ✅ pronto |
| 🎮 **Modo Jogo**: quando um jogo abre em tela cheia, pausa os programas que você escolher, troca o perfil de áudio e liga o Overlay e os Clipes; quando ele fecha, volta tudo como estava | ✅ pronto |
| 🔗 **Compartilhar clipes por link**: um clique manda uma cópia leve do clipe e copia um link que toca dentro do Discord; some sozinho em até 15 dias. Só sai do PC o clipe que você compartilhar | ✅ pronto |

## 🎙️ Microfone Limpo

Sua voz passa por uma cadeia de estúdio antes de chegar no Discord:

**corta-graves → [RNNoise](https://github.com/xiph/rnnoise) (IA que tira ruído) → portão de voz → nivelador → equalizador → compressor → limitador**

- **4 ambientes:** Natural, Teclado barulhento, Ventilador / ar-condicionado e Voz de rádio FM.
- **Intensidade** e **volume** ajustáveis, **"me ouvir no fone"** e **"comparar"**, que desliga o efeito na hora para você ouvir a diferença.
- Medidores ao vivo de entrada, saída, voz detectada e compressão.
- Roda no processador, em blocos de 10 ms: **não precisa de placa NVIDIA** e usa pouco PC.

Medido na bancada de testes (fala + ruído, `tests/dsp_bench.py`): o ventilador cai de −38 para −55 dB e o teclado de −34 para −54 dB nas pausas, a voz sai no mesmo volume, e, depois de alguns segundos falando, voz baixinha ou alta (20 dB de diferença) sai praticamente no mesmo volume.

**Como usar**
1. Instale o **[VB-Cable](https://vb-audio.com/Cable/)** (grátis) e reinicie o PC.
2. No Katana, ligue o **Microfone Limpo** e escolha seu microfone e o ambiente.
3. No **Discord** (Configurações → Voz e vídeo → Dispositivo de entrada) e nos jogos, escolha **CABLE Output**.
4. No Discord, desligue a *Supressão de ruído* dele: o Katana já faz isso, e dois filtros juntos deixam a voz robótica.

> O Katana não grava nem envia sua voz para lugar nenhum: o som entra, é limpo e sai direto para o cabo virtual.

## ⏪ Replay de Áudio

Aconteceu algo engraçado na call ou no jogo? Aperte o atalho (de fábrica **Ctrl + Alt + F10**) e os últimos segundos viram um MP3.

- Salva **o tempo que você quiser, de 5 s a 10 min** (ex.: 5 min 3 s), com ou sem a sua voz (com volume da voz ajustável).
- MP3 leve: 1 minuto dá uns 350 KB, cabe tranquilo no Discord.
- Os arquivos vão para a pasta **`Katana Replays`** dentro da sua pasta de usuário (botão *Abrir pasta dos replays*).
- Bipe e aviso perto do relógio quando salva, para você saber mesmo no meio do jogo.
- **Você escolhe o atalho**: clique nele e aperte a combinação que quiser. O Katana recusa as que atrapalham (tecla solta, Ctrl + C...), avisa quando outro programa ou outro módulo já usa a combinação e alerta sobre Ctrl + Alt + letra (igual ao AltGr do teclado ABNT).

> **Privacidade:** o som fica só na memória do PC, sempre por cima dos últimos segundos que você escolheu. Nenhum arquivo é criado até você apertar o atalho, e nada sai do seu computador. Avise quem está na call se for gravar.

O atalho usa o `RegisterHotKey` do Windows: o Katana **não lê o seu teclado**, o Windows só avisa quando aquela combinação é apertada. Só na hora de escolher um atalho novo a janela do Katana olha a tecla que você aperta dentro dela.

## 🎬 Clipes

Aconteceu algo bom no jogo? Aperte o atalho (de fábrica **Ctrl + Alt + F9**, troque pelo que quiser) e os últimos segundos viram um vídeo MP4, **só no seu PC** (nada é postado).

- Salva **o tempo que você quiser, de 5 s a 10 min**, em 1080p, a **60 ou 30 quadros por segundo**. A tela mostra quanto isso ocupa enquanto grava (5 min em qualidade Média ≈ 450 MB temporários no disco e ≈ 200 MB de memória).
- **O que gravar** (nas opções dos Clipes): a **tela inteira** de um monitor (escolha qual, se tiver mais de um), **só o jogo** (o Katana acha o jogo em tela cheia sozinho; janelas por cima dele, como o Discord, não aparecem no clipe) ou **uma janela** escolhida da lista. No **Alt+Tab** o jogo continua sendo o vídeo: se ele for minimizado ou parar de desenhar, fica a última imagem dele (o som segue normal) até você voltar. Com o jogo ou a janela fechados, grava o monitor, e a troca não apaga o replay. O vídeo sai sempre do tamanho do monitor.
- O som vem em **faixas separadas**: *Tudo junto* (a que qualquer player toca), *Jogo*, *Discord*, *Outros sons* (música, navegador...) e *Microfone*. No editor dá para tirar a música e deixar só a call, ou tirar a call e deixar só o jogo.
- **Biblioteca** (página *Clipes*): miniaturas, player dentro do Katana, renomear, mostrar na pasta e apagar (vai para a Lixeira). Para apagar vários de uma vez: **Selecionar** (ou Ctrl+clique num clipe), marque os que quiser (Shift+clique marca um intervalo) e **Apagar**.
- **Editor**: arraste as alças vermelhas (ou *Começo aqui* / *Fim aqui*, teclas I e O), ligue/desligue faixas ouvindo a prévia e salve. Sai um clipe **novo**; o original não muda. Um clipe de 30 s em 1080p60 fica pronto em ~5 s numa GTX 1070.
- A faixa *Jogo* é o som só do programa que está em **tela cheia**, pego pela captura por programa do Windows 10/11, sem injetar nada no jogo (sem risco com anti-cheat). Sem jogo em tela cheia nem Discord aberto, vem uma faixa *Som do PC* no lugar de *Jogo* + *Outros sons*.
- A faixa *Discord* é o som do Discord aberto (a call), pego do mesmo jeito. *Outros sons* junta programa por programa o que toca no PC, **sem** o que vai para cabos virtuais (VB-Cable, Voicemeeter...): se você usa o StreamDeck ou o Microfone Limpo, a sua voz fica só na faixa *Microfone*, sem sair duplicada. Sons do próprio Windows (avisos) não entram nessas faixas.
- **Volume automático** (pode desligar): cada faixa é ajustada por inteiro ao salvar, até +40 dB. Ajuda em PCs onde o Windows entrega o som do jogo bem mais baixo do que você ouve (comum em fones USB com software próprio, como o Xear). Dica: volume alto dentro do jogo e mais baixo no fone deixa o som do jogo melhor em qualquer gravação.
- Alguns jogos ficam mudos quando você dá Alt+Tab; esse trecho também fica mudo no clipe.
- Usa o **chip de vídeo da placa**: no teste com o GTA aberto numa GTX 1070, a placa ficou com a mesma carga, o processador subiu 0,2% e nenhum quadro foi perdido. Placas AMD e Intel usam o codificador delas (ainda não testado).
- Som e imagem sincronizados: no teste com flash + clique, a diferença ficou abaixo de 1 quadro.
- Os arquivos vão para a pasta **`Katana Clipes`** dentro da sua pasta de usuário.

> **Privacidade:** os últimos minutos ficam numa pasta temporária (`%LOCALAPPDATA%\Katana\clipbuf`), onde cada pedaço antigo é apagado assim que sai do tempo escolhido, e são apagados quando você desliga o módulo. Nada sai do seu computador.

O Katana usa o [FFmpeg](https://ffmpeg.org) (licença LGPL, build de [BtbN](https://github.com/BtbN/FFmpeg-Builds)) para gravar e montar os vídeos. A licença vai junto, na pasta `ffmpeg`.

- **Copiar para o Discord** (no player ou no cartão do clipe): faz uma cópia de até 20 MB (o limite do Discord grátis) em H.264, 720p ou 480p conforme a duração, com o som "Tudo junto", e copia o arquivo. No Discord ou no WhatsApp é só **Ctrl+V**. O original não muda e nada é enviado pelo Katana: quem envia é você, ao colar.
- **Link** (no cartão do clipe) ou **Compartilhar link** (no player): manda essa mesma cópia leve e já copia um link. Colado no Discord, o vídeo aparece tocando na conversa. Depois de enviado, o botão vira **Copiar link**, e o mesmo clipe não sobe de novo. Na primeira vez você vê os termos de uso e só envia se aceitar. Os links somem sozinhos em 7 dias (ou 1, 3 ou 15, em Ajustes → Compartilhar), e quem abrir pode denunciar um clipe que quebre as regras. **Apagou o clipe, o link some junto**: na hora, se for pelo Katana; se for pelo Explorer, 10 minutos depois de o Katana notar. Ficar sem internet ou desligar o PC não mexe no link; renomear o clipe ou um programa mudar a data do arquivo também não. Para esconder o botão: Configurações → Compartilhar clipes por link.

## 🎚️ Perfis de Áudio

Chega de abrir as configurações de som do Windows toda vez que troca o fone pela caixa.

1. Deixe o som do Windows do jeito que quer (saída, microfone e volumes).
2. No Katana, dê um nome (ex.: *Fone para call*) e clique em **Salvar o áudio atual**.
3. Depois é só trocar: botão **Usar**, menu do ícone perto do relógio (*Trocar perfil de áudio*) ou **Ctrl + Alt + 1, 2, 3…** (opcional).

- Troca também o *dispositivo de comunicação*, que é o que o Discord usa no modo padrão (dá para desligar).
- Se o fone estiver desconectado, o Katana avisa em vez de trocar pela metade. Se ele mudar de porta USB, o perfil acha pelo nome.
- Mostra qual perfil está ativo, mesmo se você trocou o som pelo próprio Windows.
- Até 9 perfis. Não precisa de administrador.

## 📊 Overlay de FPS

Um quadrinho num canto da tela com o **FPS** do jogo, o **1% low** (a média dos quadros mais lentos, que mostra os engasgos), o uso de **CPU** e de **GPU** (com temperatura nas placas NVIDIA).

- Mede pelos eventos de desempenho do próprio Windows, o mesmo jeito do PresentMon e do CapFrameX: **nada entra no jogo**, então não há risco com anti-cheat.
- Aparece só com jogo em tela cheia (ou sempre, no programa em primeiro plano, se preferir). Um atalho que você escolhe mostra e esconde.
- Fica **fora dos clipes e gravações** (dá para ligar se quiser que apareça). Não pega o clique nem o foco do jogo.
- Escolha o canto, o tamanho e o que mostrar.
- Funciona em jogos em janela sem borda e na tela cheia normal do Windows 10/11. Em jogos com tela cheia *exclusiva* antiga, nenhuma janela aparece por cima.
- Jogos DirectX 9 a 12 aparecem; alguns jogos OpenGL/Vulkan podem ficar sem FPS (CPU e GPU continuam).
- Precisa que a sua conta esteja no grupo **Usuários de log de desempenho** do Windows. Se não estiver, o Katana avisa e mostra só CPU e GPU.

## 🎮 Modo Jogo

Abriu o jogo, o Katana se arruma sozinho; fechou o jogo, tudo volta como estava.

- **Pausa os programas que você escolher** (navegador, launcher, sincronizador de arquivos...): o programa congela e volta de onde parou quando o jogo fecha. A tela mostra o que foi pausado e quanto de CPU ele usava. A memória dele continua reservada; o que se libera é a CPU e a placa de vídeo.
  - Programas do Windows, o Katana, o jogo e o launcher dele nunca são pausados. Discord, OBS e Steam podem, mas com aviso (a call cai, a gravação para, o jogo pode reclamar).
  - **Retomar agora**: no cartão ou no menu do ícone perto do relógio, a qualquer momento.
  - Programa aberto durante o jogo não é pausado (foi você que abriu).
- **Ao abrir um jogo em tela cheia** (ou se ele já estiver aberto quando você liga o Modo Jogo, mesmo com outro programa na frente): troca para o Perfil de Áudio que você escolher e liga o Overlay de FPS e/ou os Clipes.
- **Ao fechar o jogo:** retoma os programas pausados, desliga só o que ele mesmo ligou e devolve o som de antes, inclusive o dispositivo de comunicação que o Discord usa. Alt+Tab não desfaz nada: só conta quando o jogo fecha de verdade.
- Se você mexer no som durante o jogo, ele respeita e não volta o som por cima da sua mudança.
- **Por jogo:** cada jogo aparece sozinho na lista na primeira vez que abre. Dá para desligar o Modo Jogo num jogo ou escolher outro perfil só para ele.
- Se o Katana fechar ou cair no meio de um jogo, ele desfaz tudo (inclusive retoma os pausados) ao sair ou na próxima vez que abrir.
- Não fecha programas nem mexe em "Não perturbe" ou plano de energia.

## 🧹 Faxina honesta

Mostra **quanto** cada coisa ocupa, **o que é** e **o que acontece se limpar**. Você marca, confere a lista e confirma.

- **Marcados de fábrica** (não atrapalham nada): temporários parados há mais de 1 dia e sobras do Katana.
- **Registros do Windows** (relatórios de erro): nunca vêm marcados e pedem **duas confirmações**, uma ao marcar e outra ao limpar. A marcação não fica salva.
- **Desmarcados de fábrica** (você decide): caches de shaders do DirectX, NVIDIA e AMD (os jogos refazem, mas podem engasgar na primeira vez), miniaturas do Explorer, cache do Discord, cache do FiveM, clipes e replays com mais de 30 dias (vão para a **Lixeira**) e a própria Lixeira (essa apaga de vez).
- Discord e FiveM só limpam **com eles fechados**. Arquivo em uso fica onde está e aparece no relatório.
- Nunca sai das pastas da lista (não segue atalhos nem junções) e não precisa de administrador.
- Não roda sozinha: só trabalha quando você clica em **Analisar** e **Limpar**.
- **O que ela não faz, de propósito:** apagar o Prefetch (deixa o PC mais lento), "limpar o registro" (não acelera nada e pode quebrar programas), "liberar RAM" (RAM livre é RAM parada) e os arquivos do Windows Update (use a Limpeza de Disco do Windows).

## Regras da casa

- **Não desliga sua proteção.** Defender, Firewall, Windows Update e UAC ficam como estão.
- **Nada de mágica.** Só faz o que dá para medir e mostrar.
- **Tudo volta atrás.** Desligou o módulo, o PC fica como era.
- **Sem administrador** para as ferramentas do dia a dia.
- **Nada sai do seu PC sem você pedir.** Sem conta, sem coleta de dados. Só vai para a internet o clipe que você compartilhar por link.

## Gerar o .exe

```
.venv\Scripts\pip install pyinstaller
.venv\Scripts\pyinstaller build\katana.spec --noconfirm --distpath dist --workpath build\work
dist\Katana\Katana.exe --selftest resultado.json
```

O `--selftest` confere dentro do `.exe` se cada peça veio junto (interface, RNNoise, PortAudio, MP3, captura do PC, atalho, o processo do replay e a leitura dos dispositivos de som). `tests\exe_run.py` abre o `.exe` de verdade com os dois módulos ligados, sem tocar som.

### Instalador

```
.venv\Scripts\python.exe installer\build.py dist\Katana
```

Gera `dist\Katana-Setup-vX.Y.Z.exe` ([Inno Setup 7](https://jrsoftware.org/isinfo.php)):
- Instala só para o usuário, em `%LOCALAPPDATA%\Programs\Katana`, sem pedir administrador. Cria o atalho no Menu Iniciar e aparece em *Adicionar ou remover programas*.
- Se o VB-Cable não estiver no PC, oferece instalar junto (só ele pede administrador, porque é um driver, e depois pede para reiniciar).
- Atualizar é rodar o instalador novo por cima; ele recusa enquanto o Katana estiver aberto.
- Desinstalar tira o programa, os atalhos e os caches. Configurações, replays e clipes ficam.

Precisa de:
- Inno Setup 7 em `tools\InnoSetup7`;
- `VBCABLE_Driver_Pack46.zip` em `vendor\vbcable`, extraído em `vendor\vbcable\pack46`. O `build.py` confere o SHA-256 e que nada foi mudado.

`tests\installer_test.py` instala, atualiza e desinstala numa pasta de teste, sem mexer no Katana que você usa nem no VB-Cable.

## Rodar a partir do código

Requisitos: Windows 10/11, [Python 3.12+](https://www.python.org/downloads/) (marque *Add python.exe to PATH*).

1. Baixe o projeto e extraia numa pasta simples (ex.: `C:\Katana`).
2. Dê dois cliques em **`instalar.bat`**.
3. Abra com **`Katana.bat`**.

Fechar a janela só esconde o Katana; para sair de vez, use o ícone perto do relógio → **Sair**.
Configurações e log ficam em `%APPDATA%\Katana`.

## Para desenvolvedores

```
katana/
  app.py            janela (pywebview) + ponte com a interface + ciclo de vida
  core/             config, log, instância única, bandeja, iniciar com Windows, sistema de módulos
  core/audio.py     motor de áudio em tempo real (mic → processamento → VB-Cable)
  modules/          um pacote por ferramenta (subclasse de core.modules.Module)
    clean_mic/      Microfone Limpo: dsp.py (filtros) + rnnoise.py (ponte para a DLL do RNNoise)
    replay/         Replay de Áudio: worker.py (processo separado que guarda o som na memória)
    clips/          Clipes: recorder.py (FFmpeg gravando a tela em pedaços de 1 s + montagem do MP4)
    audio_profiles/ Perfis de Áudio: devworker.py (processo separado que fala com o Windows via pycaw)
    fps_overlay/    Overlay de FPS: overlay.py (janela transparente por cima do jogo)
    game_mode/      Modo Jogo: detecta o jogo, aplica e desfaz (perfil, Overlay, Clipes)
    cleanup/        Faxina honesta: scan.py (o que medir, onde e como apagar com segurança)
  core/fps.py       FPS pelos eventos do Windows (ETW: Present do DXGI/D3D9) + CPU/GPU
  core/audiohub.py  um processo de captura de som dividido entre Replay e Clipes
  core/hotkeys.py   atalhos globais via RegisterHotKey
  core/webmem.py    janela escondida na bandeja devolve memória (~150 → ~80 MB)
ui/                 interface (HTML/CSS/JS puro)
tests/              teste de fumaça, bancada de áudio, teste do motor e prints
tools/make_icon.py  gera o ícone
```

- Modo desenvolvimento (mostra o módulo de teste e as ferramentas do navegador):
  `set KATANA_DEV=1` e depois `.venv\Scripts\python.exe -m katana`
- `set KATANA_NULL_OUT=1`: o Microfone Limpo processa o mic mas não manda som para o VB-Cable nem para o fone (bom para testar sem atrapalhar uma call).
- Testes:
  - `tests\smoke_app.py`: abre o app de verdade e mexe em tudo (não toca som).
  - `tests\dsp_bench.py`: bancada offline com a voz do Windows + ruídos; grava antes/depois em WAV.
  - `tests\audio_engine.py`: abre o microfone por 3 s sem tocar nada e confere o ritmo dos blocos.
  - `tests\replay_test.py`: Replay com bipes sintéticos (salva e confere MP3/WAV), captura real só medindo níveis, e atalhos.
  - `tests\profiles_real_noop.py`: troca o áudio do Windows de verdade para o mesmo estado atual (confere a troca sem mudar nada).
  - `tests\memory_idle.py`: mede a memória da janela aberta e escondida.
  - `tests\clips_sync.py`: monta clipes com imagem e som de teste e mede a sincronia (sem gravar a sua tela).
  - `tests\fps_overlay_test.py`: contas de FPS com horários sintéticos e a janela do overlay conferida pelo Windows (sem print da tela).
  - `tests\cleanup_test.py`: Faxina numa pasta falsa cheia de armadilhas (junção para fora, arquivo aberto, arquivo novo).
  - `tests\game_pause_test.py`: pausa e retoma programas de teste de verdade (cópias do Python), nunca os seus.
  - `tests\game_mode_test.py`: Modo Jogo com um jogo de mentira e dispositivos de som de mentira.
  - `tests\audiohub_test.py`: Replay e Clipes dividindo o mesmo processo de som (bipes sintéticos).
  - `tests\installer_test.py`: o instalador de verdade numa pasta de teste.
  - `tests\update_test.py`: atualizador contra um GitHub de mentira (hash errado, arquivo adulterado, sem internet).
  - `tests\update_e2e_test.py`: atualização de verdade numa pasta de teste (instala, acha versão nova, atualiza e reabre).
  - `tests\share_test.py`: cópia leve para o Discord com clipes de teste (imagem e bipes gerados).
- `set KATANA_REPLAY_FAKE=1`: o Replay grava bipes sintéticos em vez do som de verdade (para testes).
- `set KATANA_AUDIODEV_FAKE=1`: os Perfis de Áudio usam dispositivos de mentira (para testes).
- `set KATANA_CLIPS_FAKE=1`: os Clipes gravam uma imagem de teste em vez da tela.
- `set KATANA_CLEAN_ROOT=pasta`: a Faxina olha essa pasta no lugar das do Windows (para testes).
- Para rodar do código, os Clipes precisam do FFmpeg em `vendor\ffmpeg` (BtbN, `ffmpeg-n8.1-latest-win64-lgpl-8.1.zip`; a versão *master* exige driver NVIDIA 610+).

## Licença

[MIT](LICENSE). Feito por **[Samurai](https://github.com/samurai-rj)**.

O instalador leva junto o **VB-Cable**, da VB-Audio ([www.vb-cable.com](https://www.vb-cable.com)), sem modificação, como a [licença da VB-Audio](https://vb-audio.com/Services/licensing.htm) permite. O VB-Cable é *donationware*: se ele for útil para você, apoie o autor.
