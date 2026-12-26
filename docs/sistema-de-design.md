# Sistema de design do Directeur

Todas as janelas, ferramentas e plugins do Directeur seguem este padrão. Ele segue a linguagem visual do pouOS:
vidro claro ou escuro, cantos arredondados, fonte Inter e destaque azul-índigo.
O código-fonte do padrão está em `directeur/ui/tokens.py`, e nenhum componente deve usar
tamanhos fixos fora dele.

## 1. Modos de tela

O modo é escolhido pela área útil da janela, em pixels lógicos. A escala do sistema
(HiDPI) é aplicada antes pelo Qt.

| Modo | Janela | Organização |
|---|---|---|
| **micro** | menor que 640 × 400 (de 256 × 144 em diante) | Um painel por vez, ocupando a janela. Barra de ícones no topo com ≡ (todos os menus) e um botão por painel. Sem barra de menus nem de status. |
| **compact** | até 1200 × 700 | Visualizador sobre a linha do tempo. Biblioteca, efeitos, transições, áudio, títulos, inspetor e escopos numa gaveta lateral com abas (só ícones quando estreita). |
| **standard** | até 1800 × 1000 | Biblioteca/efeitos à esquerda, visualizador ao centro, inspetor/escopos à direita, linha do tempo embaixo. |
| **wide** | até 2800 × 1600 | Como standard, com os escopos em coluna própria. |
| **ultra** | acima (4K sem escala do sistema) | Como wide, com tipografia, ícones e trilhas ampliados. |

A troca de modo acontece ao vivo, enquanto a janela é redimensionada. Os tamanhos das
divisórias ficam salvos por modo e por layout.

## 2. Tokens

Valores-base por modo. O usuário multiplica todos pela escala (Janela → Tamanho da
interface, de 75 % a 200 %). A densidade "Compacta" reduz em 20 % os espaçamentos e as
alturas de linha e de trilha.

| Token | micro | compact | standard | wide | ultra | Uso |
|---|---|---|---|---|---|---|
| `font` (px) | 9 | 11 | 12 | 13 | 16 | texto base (`body`) |
| `icon` (px) | 14 | 16 | 18 | 20 | 26 | ícones de botões e abas |
| `space` (px) | 3 | 4 | 6 | 8 | 10 | margens e espaços entre controles |
| `radius` (px) | 6 | 8 | 10 | 12 | 16 | cantos de painéis e cartões |
| `track` (px) | 30 | 48 | 64 | 72 | 96 | altura-base das trilhas |
| `header` (px) | 34 | 96 | 128 | 150 | 190 | largura dos cabeçalhos de trilha |
| `ruler` (px) | 18 | 22 | 26 | 28 | 34 | altura da régua de tempo |
| `handle` (px) | 5 | 6 | 7 | 8 | 10 | espessura das divisórias e barras de zoom |
| `row` (px) | 20 | 24 | 28 | 30 | 38 | altura de linhas, abas e barras |

Escala tipográfica (multiplica `font`): `caption` 0,85 · `label` 0,92 · `body` 1,0 ·
`title` 1,18 · `display` 1,6. Nenhum texto fica abaixo de 7 px.

## 3. Cores

Os temas Claro e Escuro, e o Automático, que segue o sistema, estão em `directeur/theme.py`. Os
componentes usam os papéis abaixo, nunca cores soltas.

| Papel | Claro | Escuro |
|---|---|---|
| `win` (fundo da janela) | #ECEFF6 | #1E2027 |
| `panel` (painéis, cartões) | #F7F8FC | #24262E |
| `base` (campos, listas) | #FFFFFF | #16171C |
| `text` | #1A1C24 | #E6E7EC |
| `dim` (texto secundário) | #5F6475 | #9A9FB0 |
| `border` | #D5D9E6 | #353845 |
| `accent` (destaque) | #3B47C4 | #6C78F0 |

Cores de conteúdo na linha do tempo:
- vídeo #3868A0
- sobreposição #288C96
- imagem #8C60A0
- áudio #34845C
- título #B07828
- seleção #FFC440
- agulha #EB4646
- marcador #5AAAFF

## 4. Componentes

- **Painéis**: grupos com abas e botão de maximizar (tecla `). Abas mostram ícone e nome,
  e só o ícone quando falta largura (o nome vai para a dica).
- **Divisórias**: visíveis, com pegador e destaque ao passar o mouse. Duplo clique recolhe
  o painel menor e restaura depois. O visualizador e a linha do tempo nunca chegam a zero.
- **Barras de zoom** (`ui/zoombar.py`): o polegar é o trecho visível. O meio rola, as pontas
  dão zoom com a outra ponta ancorada, e o duplo clique encaixa tudo. São idênticas na
  horizontal (tempo) e na vertical (trilhas).
- **Ícones** (`ui/icons.py`): traço único e arredondado, desenhados em vetor na cor do tema,
  nítidos em qualquer densidade de tela.
- **Formulários de parâmetros** (`ui/paramform.py`): número com deslizante e campo,
  inteiro, liga/desliga, lista e cor. Abaixo de 300 px de largura, o rótulo vai para cima do
  controle.
- **Mixer** (`ui/mixer.py`):
  - um canal por trilha, com pan, medidor estéreo, fader em dB, mudo e solo;
  - a saída geral fica à direita, com o alvo de loudness;
  - a largura mínima dos canais segue o token `row`, e a fileira rola na horizontal quando não cabe.
- **Editor de curvas** (`CurveEditor` em `widgets.py`): quadrado com lado mínimo de 5 × `row`
  (100 px no micro, 190 no ultra), grade em quartos, uma curva por canal (geral, vermelho, verde,
  azul) na cor do canal. Clique cria um ponto, arrastar move, botão direito apaga.
- **Quadro de desenho** (`FrameCanvas` em `widgets.py`): mostra um quadro do clipe para marcar o
  objeto a rastrear (retângulo) ou desenhar uma máscara (pontos, fechada com duplo clique). As
  coordenadas são salvas em fração da imagem, então valem em qualquer tamanho de tela.
- **Painel Ângulos** (`ui/angles.py`): grade de miniaturas do grupo multicâmera na agulha, com
  número e nome do ângulo. Uma coluna abaixo de 260 px, duas até 520 px ou até 4 ângulos, três
  acima disso; a miniatura vai de 80 a 320 px e nunca passa da largura do painel. O ângulo ativo
  tem a borda na cor de destaque. Clique ou teclas 1 a 9 cortam.
- **Listas agrupadas**: formatos de tela, transições e formatos de exportação usam cabeçalhos
  "— Grupo —" não selecionáveis dentro da própria lista, em vez de submenus.
- **Código de tempo**: é um campo que mostra o tempo e aceita digitação. A largura mínima vem da
  fonte monoespaçada do token `title`, então o campo nunca corta dígitos.

## 5. Regra para ferramentas e plugins

Ferramentas e plugins **não desenham a própria interface**. Eles declaram parâmetros (tipo,
faixa, padrão, unidade) e o Directeur gera o formulário com os componentes acima. Por isso,
frei0r, LADSPA, LV2 e os efeitos nativos ficam iguais e se adaptam juntos, do micro ao ultra.

Para um efeito novo:

```python
from directeur.effects import register, Effect, F
register(Effect("v.meu", "Meu efeito", "Estilo", "video",
                [F("forca", "Força", 0.5, 0, 1)],
                lambda p: f"eq=contrast={1 + p['forca']:.2f}"))
```

Recursos avançados de um efeito:

- **Contexto**: uma função com dois parâmetros obrigatórios, `lambda p, ctx: ...`, recebe
  `ctx = {"W", "H", "FPS", "SR"}`, que são o tamanho da tela, os quadros por segundo e a amostragem.
- **Estágio**: `stage="post"` aplica o efeito depois do enquadramento, já no tamanho final. Use
  em tremidos, zooms rítmicos e código de tempo. O padrão `pre` atua na fonte, antes de encaixar
  na tela.
- **Vários ramos**: efeitos com mais de um ramo de filtros usam rótulos com `{u}`, por exemplo
  `split[a{u}][b{u}];[b{u}]gblur[c{u}];[a{u}][c{u}]blend`. O Directeur troca `{u}` por um
  identificador único a cada uso, então o mesmo efeito pode aparecer várias vezes no projeto.
- **Disponibilidade**: `filter_name="nome"` e `min_ffmpeg=N` escondem o efeito quando o FFmpeg
  instalado não oferece aquele filtro.

## 6. Verificação

Cada versão é conferida em 256×144, 640×360, 960×600, 1280×720, 1920×1080 e 3840×2160. Em
todos esses tamanhos, nenhum texto pode ser cortado sem dica e nenhum controle pode
ficar inacessível.
