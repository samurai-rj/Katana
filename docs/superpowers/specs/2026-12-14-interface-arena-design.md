# Interface nova do Katana: "Arena"

Data: 14/12/2026. Situação: aguardando aprovação.

## Por que

A interface atual funciona, mas parece amadora. Não dá gosto de usar e não passa confiança. Quem abre o Katana precisa sentir que é um produto de verdade, no nível do Medal, do Discord e da Steam (referências do usuário). O pedido é um design "mais robusto, inovador".

- **Robusto** quer dizer acabamento caprichado, movimento suave, nada com cara de improviso e o estado da gravação sempre claro.
- **Inovador** é o que separa o Katana dos outros. Aqui são as 4 ideias escolhidas (seção 3).

## Objetivos

- Quem abre o Katana sente na hora que é um app sério e bem-feito.
- A dúvida "está gravando?" se responde sozinha, em qualquer tela.
- A galeria de clipes dá vontade de mexer, como um feed, e não parece uma pasta de arquivos.
- O Katana tem uma identidade visual própria, que não é cópia do Medal.

## O que não é objetivo

- Mudar o que o Katana faz: gravação, clipes, links, editor e Ferramentas continuam iguais por dentro.
- Trocar a tecnologia: continua HTML, CSS e JS simples no pywebview, sem framework e sem etapa de build.
- As ideias que ficaram para depois: o cartão do link com visualizações (precisa de mudança no servidor) e a busca com Ctrl+K.

## Seria um fracasso se

- Algo que funciona hoje quebrar: seleção de vários clipes, editor, links, atalhos, o diálogo de apagar.
- O app ficar pesado: a prévia em vídeo travar a galeria ou gastar memória com o jogo aberto.
- As animações irritarem: demoradas, repetitivas ou atrapalhando o uso.
- Ficar com cara de "Medal pirata": a referência é a sensação, não copiar telas, logo ou cores.

## 1. Estrutura (direção "Arena", escolhida pelo usuário)

```
┌─────────────────────────────────────────────────────────────────────┐
│ ⚔ KATANA   [Clipes] Ferramentas            [▮▮▮▮▮▯ 1:24 · GTA V ● ] ⚙ │  ← barra do topo
├─────────────────────────────────────────────────────────────────────┤
│ ┌───────────────────────────────────────────────────────────────┐   │
│ │  (último clipe tocando em loop, sem som)                       │   │
│ │  ÚLTIMO CLIPE · há 2 min                                       │   │  ← destaque
│ │  Fuga na Vinewood · 0:30                                       │   │
│ │  [▶ Assistir] [Compartilhar link] [Editar]                     │   │
│ └───────────────────────────────────────────────────────────────┘   │
│ (Tudo) (Clipes) (Gravações) (Com link)  GTA V  Valorant  …  🔍 ⇅ ☐  │  ← filtros em linha
│ HOJE                                                                │
│ [mini] [mini] [mini] [mini]                                         │  ← grade por dia
│ ONTEM                                                               │
│ [mini] [mini] [mini] [mini]                                         │
│                                     Armazenamento: 3,1 GB · Abrir ▸ │
└─────────────────────────────────────────────────────────────────────┘
```

- **Barra do topo:**
  - a marca;
  - as abas **Clipes** (tela inicial) e **Ferramentas**;
  - a barra do replay ao vivo;
  - uma engrenagem que abre **Ajustes**.
  O botão de esconder na bandeja e o de sair do Katana ficam num menu da engrenagem ou no canto. Escolha do construtor, desde que fiquem fáceis de achar.
- **Ferramentas** é importante, mas abaixo dos clipes (decisão do usuário): é uma aba e nunca aparece na tela inicial.
- **Ajustes** sai do menu principal e vai para a engrenagem, como no Discord.
- **A lateral da galeria some.** O que ela tinha vai para outros lugares:
  - os filtros por tipo e por jogo viram "chips" numa linha, abaixo do destaque;
  - o armazenamento vai para o rodapé da galeria;
  - a busca, a ordem e o "Selecionar" ficam na ponta direita da linha de chips.

## 2. O que continua igual por dentro

Ficam como estão, só trocam de roupa:
- a seleção de vários clipes (Ctrl ou Shift + clique, Esc para sair, apagar com o diálogo);
- o clipe aberto (player e editor), as faixas de som, o "Criar link" e o "Copiar para o Discord";
- o aviso de atualização, os diálogos e os avisos rápidos ("toasts").

O player e o editor recebem o visual novo (cores, botões, cantos), mas o layout deles não muda nesta etapa.

## 3. As 4 ideias que tornam o visual diferente

1. **Prévia viva**
   - O clipe em destaque toca sozinho, em loop, sem som e começando em 0 s.
   - Passar o mouse numa miniatura toca aquele clipe ali mesmo.
   - Só um vídeo toca por vez. Ao sair com o mouse, para e libera o vídeo.
   - Com a janela escondida na bandeja ou minimizada, nada toca.
2. **Barra do replay ao vivo**
   - No topo, uma faixa que se enche conforme o replay acumula. Os dados já existem: o `status()` do módulo de clipes devolve o tempo gravado e o tamanho total do replay.
   - Ao lado ficam o tempo guardado, o jogo e o ponto pulsando.
   - Clicar salva o clipe na hora. O "Gravação longa" continua acessível.
   - Desligado, ela vira um botão claro: "Ligar a gravação".
3. **Cor que muda com o jogo**
   - A cor de destaque da tela inicial (o brilho do destaque, os botões principais, a faixa do replay) vem da cor dominante da miniatura do último clipe ou do ícone do jogo.
   - O vermelho do Katana é a cor padrão, quando não há clipe ou a cor é ruim: muito escura, muito clara ou cinza.
   - A cor tem que manter o texto legível.
4. **Assinatura "corte de katana"**
   - Ao salvar um clipe, aparece o aviso "✓ Clipe salvo" com um risco de luz vermelha que passa cortando em menos de meio segundo.
   - Depois, o clipe novo "cai" na primeira posição da galeria.
   - Só acontece quando um clipe novo é salvo. Nunca ao abrir o app nem ao filtrar.

## 4. Visual geral

- Fundo bem escuro, cartões com cantos arredondados e sombras suaves.
- Fonte Segoe UI Variable, que já está em uso, com títulos mais fortes.
- Animações curtas: entre 150 e 300 ms nas transições, nunca bloqueando o clique.
- Miniaturas maiores, com duração, jogo e data, e a marca "Link no ar" quando houver link.
- Estado vazio caprichado: sem clipes, o destaque vira a explicação de como gravar o primeiro, com o botão "Ligar a gravação".
- Logo: mantém o desenho atual da katana em SVG.

## 5. Abordagens consideradas

| Abordagem | Como | Troca |
|---|---|---|
| **A. Repaginar por partes (escolhida)** | Mantém o JS e as ligações com o Python e troca o visual tela por tela, em versões testáveis | Risco baixo e resultado rápido; por um tempo convivem partes antigas e novas |
| B. Refazer tudo de uma vez (HTML simples) | Reescreve a interface inteira e troca no fim | Fica uniforme, mas demora e arrisca quebrar o que já foi testado |
| C. Refazer com framework (React/Svelte) | Nova base com etapa de build | Mais poder, mas exige Node no build do PyInstaller e reescrever tudo: custo alto demais para o tamanho do app |

O usuário escolheu a **A**.

## 6. Etapas

1. **Galeria (esta etapa):** barra do topo nova, destaque, chips, grade, rodapé de armazenamento e as 4 ideias. O player e o editor recebem só cores e botões.
2. **Ferramentas:** cartões dos módulos no visual novo.
3. **Ajustes:** painel aberto pela engrenagem.

Cada etapa vira uma versão gerada e testada. Publicar continua sendo só quando o usuário pedir.

## 7. Como saber que ficou bom

- O usuário abre e sente que é um "produto de verdade". É ele quem julga.
- Todos os testes que existem continuam passando: smoke_app, library_test, editor_test e o selftest do exe.
- Com o jogo aberto, a galeria parada não gasta CPU visível: nenhum vídeo tocando fora do destaque, e o destaque para com a janela escondida.
- Nada de tela, conteúdo ou clipe real do usuário nos testes. A prévia usa os dados de teste (mock) que já existem.

## 8. Fica a critério de quem construir

- Detalhes exatos de cor, espaçamento e sombra.
- Onde ficam "Esconder na bandeja" e "Sair", desde que fiquem visíveis e fáceis de achar.
- Como extrair a cor dominante (por exemplo, um canvas pequeno com a miniatura, que já vem como `data:`).
- Quantas colunas tem a grade conforme a largura da janela.

## Decisões minhas para o usuário conferir

- Ajustes vai para a engrenagem, fora das abas.
- Os filtros da lateral viram chips, e a lateral some.
- O player e o editor só ganham cores nesta etapa, sem mudar o layout.
- A prévia ao passar o mouse toca sem som.
