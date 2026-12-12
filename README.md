<p align="center"><img src="assets/katana.png" width="96" alt="Katana"></p>
<h1 align="center">Katana</h1>
<p align="center"><b>Ferramentas afiadas para quem joga e faz call no PC.</b><br>Gratuito, em português e de código aberto.</p>

> 🚧 **Em desenvolvimento (v0.1).** O Microfone Limpo já funciona; o Replay de Áudio chega na próxima etapa.

## O que é

Um app que fica perto do relógio do Windows e junta ferramentas que fazem falta no PC de quem joga. Cada ferramenta é um **módulo** que você liga e desliga quando quiser.

| Módulo | Status |
|---|---|
| 🎙️ **Microfone Limpo**: tira o barulho de fundo e nivela a voz para o Discord e os jogos, com qualquer placa de vídeo | ✅ pronto |
| ⏪ **Replay de Áudio**: um atalho salva os últimos 30/60 s do som do PC | em construção |
| 🎮 Modo Jogo, Perfis de Áudio, Overlay de FPS, Faxina honesta | planejado |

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

## Regras da casa

- **Não desliga sua proteção.** Defender, Firewall, Windows Update e UAC ficam como estão.
- **Nada de mágica.** Só faz o que dá para medir e mostrar.
- **Tudo volta atrás.** Desligou o módulo, o PC fica como era.
- **Sem administrador** para as ferramentas do dia a dia.
- **Nada sai do seu PC.** Sem conta, sem coleta de dados.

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

## Licença

[MIT](LICENSE). Feito por **[Samurai](https://github.com/samurai-rj)**.
