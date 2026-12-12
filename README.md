<p align="center"><img src="assets/katana.png" width="96" alt="Katana"></p>
<h1 align="center">Katana</h1>
<p align="center"><b>Ferramentas afiadas para quem joga e faz call no PC.</b><br>Gratuito, em português e de código aberto.</p>

> 🚧 **Em desenvolvimento (v0.1).** A base do app está pronta; os primeiros módulos chegam nas próximas etapas.

## O que é

Um app que fica perto do relógio do Windows e junta ferramentas que fazem falta no PC de quem joga. Cada ferramenta é um **módulo** que você liga e desliga quando quiser.

| Módulo | Status |
|---|---|
| 🎙️ **Microfone Limpo**: tira o barulho de fundo e nivela a voz para o Discord e os jogos, com qualquer placa de vídeo | em construção |
| ⏪ **Replay de Áudio**: um atalho salva os últimos 30/60 s do som do PC | em construção |
| 🎮 Modo Jogo, Perfis de Áudio, Overlay de FPS, Faxina honesta | planejado |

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
  modules/          um pacote por ferramenta (subclasse de core.modules.Module)
ui/                 interface (HTML/CSS/JS puro)
tests/              teste de fumaça (abre o app e mexe em tudo) e prints
tools/make_icon.py  gera o ícone
```

- Modo desenvolvimento (mostra o módulo de teste e as ferramentas do navegador):
  `set KATANA_DEV=1` e depois `.venv\Scripts\python.exe -m katana`
- Teste de fumaça: `.venv\Scripts\python.exe tests\smoke_app.py`

## Licença

[MIT](LICENSE). Feito por **[Samurai](https://github.com/samurai-rj)**.
