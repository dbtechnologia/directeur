# Rodada de 26/12/2026 — Directeur 0.7.0: junção das duas linhas, histórico completo e regras de trabalho

Pedido (26/12, 12h04): "contine migrando o projeto".

Leitura adotada: o pedido veio em resposta à pergunta da rodada anterior ("Quer que eu leve o ramo `rodada-2512`
para o `main`?"), então "migrar" foi lido como trazer para o repositório tudo o que ainda estava fora dele e
publicar o resultado:

1. **Histórico**: todas as entregas anteriores para `historico/`, com linha do tempo e manifesto.
2. **Regras**: o formato de trabalho num `CLAUDE.md` do repositório, para as próximas sessões seguirem.
3. **Recursos**: o que só existia na outra linha 0.5.0 (a de 07/12, que estava no `main`) entra na versão atual,
   que passa a ser a 0.7.0, com testes e pacotes `.pkg` novos.
4. **Publicação**: o ramo vai para o `main`. A pergunta da rodada anterior foi respondida com "continue", e isso foi
   tomado como o aval para o `main`.

## Ponto de partida

- **Remoto**: `main` = `37327eb` (07/12, "DVW Directeur", outra linha 0.5.0) e `rodada-2512` = `da4bd23` (0.6.1).
- **Outra linha 0.5.0**: código em `historico/0.5.0/directeur-0.5.0.tar.gz`. Comparada arquivo a arquivo com a
  versão em vigor, tem quatro recursos que a nossa não tinha: multicâmera, rastreamento de movimento, máscaras
  desenhadas à mão e editor de curvas. A gravação de narração ela também tem, mas a nossa já tem a sua.
- **Formato dos projetos**: as duas linhas gravam `"format": "directeur-project"`, versão 2. A leitura ignora
  chaves desconhecidas, então só faltava o modelo conhecer as novas.

## Etapas e commits

| Commit | Etapa |
|---|---|
| `e533c81` | Histórico completo (`historico/`, 25 itens no manifesto) e `CLAUDE.md` |
| `d511fd1` | Junção dos quatro recursos, testes e numpy como dependência |
| `43a29d8` | Editor de curvas no sistema de design, pacotes 0.7.0, simulação da atualização, notas, README |
| (este) | Aval da 0.7.0, repositório único e simulação sem depender do repositório pouOS |

## O que entrou da outra linha (e como foi adaptado)

- **`directeur/analysis.py`** (novo):
  - sincroniza os ângulos pela correlação cruzada do envelope de energia do som (FFT, numpy);
  - rastreia o objeto por correlação de modelo em 320 px de largura e 12 quadros por segundo.

  Adaptação: a leitura passa por `media.input_args`, então sequências de imagens, proxies e arquivos com
  correções de compatibilidade da 0.6 também funcionam.
- **Modelo** (`model.py`):
  - grupos multicâmera no projeto (`project.multicam`) e, em cada trecho, o grupo e o ângulo;
  - criar o grupo, cortar para outro ângulo na agulha, trocar o ângulo de um trecho inteiro, escolher o som;
  - rastreamento (`track`, efeito `blur` ou `pixelate`, intensidade, tamanho) e "seguir o objeto", que cria
    keyframes de posição para um clipe na sobreposição;
  - máscara `path` com pontos e inversão;
  - curvas (geral, vermelho, verde, azul).

  Adaptação: a conversão de coordenadas leva em conta o modo de ajuste da 0.6 (encaixar, preencher, esticar), que
  a outra linha não tinha.
- **Renderização** (`render.py`):
  - região rastreada: split, crop, desfoque ou pixelização e overlay, com a posição quadro a quadro em expressões;
  - máscara à mão em PNG suavizado (Catmull-Rom), invertida se pedida;
  - curvas pelo filtro `curves` do FFmpeg;
  - som do trecho vindo do ângulo escolhido para o som.

  Adaptação: a largura da fonte considera o SAR, porque a 0.6 aceita pixels não quadrados.
- **Interface**:
  - painel **Ângulos**, com miniaturas e teclas 1 a 9;
  - no inspetor, as caixas Curvas, Rastreamento e Multicâmera, e a máscara "Desenhada à mão";
  - diálogos para marcar o objeto, desenhar a máscara e criar o grupo;
  - na linha do tempo, `[N] grupo ·` no nome do trecho e `◎` quando está rastreado;
  - no menu Mídia: Criar clipe multicâmera (Ctrl+Alt+M), Painel de ângulos, Cortar para o ângulo (1 a 9), Rastrear
    objeto (Ctrl+Alt+T), Seguir o objeto rastreado, Desenhar máscara à mão.

  Adaptação: tudo passa pela camada `directeur/qt` (Qt 6 e Qt 5) e pelos tokens do sistema de design.

## Causas medidas e correções

### Exportação multicâmera parava quando o ângulo do som acabava antes

- **Causa**: na outra linha, o som de um trecho vem do ângulo escolhido para o som, deslocado pela sincronia. Se
  esse ângulo não cobre o trecho, o FFmpeg recebe um `-ss` depois do fim do arquivo. Quando o deslocamento é
  negativo, o trecho fica mudo.
- **Reprodução**: no teste de interface, com o som fixo na câmera B (1,5 s mais curta no fim) e o último corte na
  câmera A, a exportação parava com "Invalid data found when processing input" (DTS não monotônico).
- **Correção** (`model.clip_audio_source`): onde o ângulo do som não cobre o trecho, nem no começo nem no fim, o
  som vem do próprio ângulo do trecho.
- **Depois**: a exportação completa (17,0 s) sai com código 0. `tests/test_v07.py` confere os dois casos: o meio do
  clipe usa o som da B, o fim usa o som da A.

### Painel Ângulos passava da largura em telas estreitas

- **Causa**: o tamanho das miniaturas da outra linha era fixo.
- **Correção**: a miniatura agora vai de 80 a 320 px e acompanha a largura do painel. O painel usa uma coluna
  abaixo de 260 px, duas até 520 px ou até 4 ângulos, e três acima disso.
- **Depois**: o painel não rola na horizontal em 640×360 (micro) nem em 960×600.

### Editor de curvas com tamanho fixo

- **Causa**: o editor vinha com 150×150 px fixos, os mesmos do micro ao 4K.
- **Correção**: o lado mínimo agora é 5 × o token `row`: 100 px no micro, 140 no padrão e 190 no ultra. O tamanho
  muda junto com o modo de tela. O componente está descrito em `docs/sistema-de-design.md`, com o quadro de
  desenho e o painel Ângulos.

### Dependência nova: numpy

- **O que é**: o `analysis.py` precisa do numpy.
- **Onde foi declarado**:
  - pacote pouOS: `py312-numpy`, na versão das listas do pouOS (2.4.6_1,1 no amd64; 2.4.6_2,1 no i386);
  - `.deb`: `python3-numpy` em Recommends;
  - port: `${PYNUMPY}`.
- **Efeito na atualização**: as duas ISOs já trazem o `py312-numpy`, então a atualização não baixa nada além do
  Directeur.
- **Sem numpy**: fora do pouOS, o resto do programa funciona; só a sincronia pelo som e o rastreamento avisam que
  falta o numpy.

## Pacotes pouOS

- `pacotes/freebsd15-amd64/All/directeur-0.7.0.pkg` (3 869 775 bytes) e
  `pacotes/freebsd14-i386/All/directeur-0.7.0.pkg` (3 869 709 bytes), com o pkg 2.9.2 e
  `SOURCE_DATE_EPOCH=1798297200` (26/12/2026, 12h). Gerar de novo dá os mesmos SHA-256.
- **Manifesto**: `entrega/manifeste-2612.txt`.
- **Pacotes da 0.6.1**: foram para `historico/0.6.1/`, com o `manifeste-2512.txt`. Nada foi apagado.
- **Simulação**: o roteiro saiu de `/tmp` e agora fica no repositório, como `pouos/simular-atualizacao.sh`. O
  `CLAUDE.md` pede essa simulação antes de cada entrega.

## Medido e testado

- **Atualização simulada com o pkg 2.9.2** (`pouos/simular-atualizacao.sh`), em duas raízes:
  - **Partindo da 0.6.0 da ISO de 16/12**, com 34 `.pyc` (33 do pacote e um solto):
    - `pkg upgrade -n`, lido com o `awk` do `pou-maj-aide`: `directeur 0.6.0 -> 0.7.0`;
    - `pkg upgrade -y` sem avisos e sem nenhum `.pyc` antigo;
    - as seis dependências, o lançador `python3.12` e os caches de sistema estão no lugar;
    - o `pkg delete` não deixa nada em `share/directeur`.
  - **Partindo da 0.6.1** (`historico/0.6.1/`): `directeur 0.6.1 -> 0.7.0`, com o mesmo resultado.
- **Programa rodando da raiz instalada**:
  - amd64: PyQt6 6.12, multimídia ativa, painel Ângulos presente;
  - i386, pela camada PyQt6→PyQt5 da ISO: PyQt5 5.15, multimídia ativa, painel Ângulos presente;
  - `tests/test_v07.py` também passou rodando o código instalado pelo pacote.
- **Testes do programa**:
  - `tests/test_core.py` em Qt 6 e Qt 5;
  - `tests/test_v06.py`: 139 efeitos, 65 transições, 58 exportações;
  - `tests/test_v07.py` em Qt 6 e Qt 5 (detalhe abaixo);
  - `tests/test_pouos.py`.
- **O que o `tests/test_v07.py` confere**:
  - sincronia de duas câmeras com 1,5 s de diferença: medida em 1,50 s;
  - corte e som de um ângulo fixo, com o recuo descrito acima;
  - rastreamento de uma caixa em movimento: 48 pontos, com desfoque e pixelização na exportação;
  - seguir o objeto;
  - máscara à mão, normal e invertida;
  - curvas que clareiam a imagem;
  - salvar e abrir.
- **Interface, roteiro completo em Qt 6 (1600×960 e 640×360) e Qt 5 (960×600)**:
  - criar o grupo (deslocamentos 0,0 e 1,5 s) e cortar: V1 = A, B em 2,5 s, A em 11,5 s;
  - trocar o ângulo no inspetor;
  - rastrear (48 pontos, desfoque), seguir (7 keyframes), curvas e máscara à mão (3 pontos);
  - desfazer;
  - exportar tudo (código 0, 17,0 s);
  - miniaturas dos ângulos e reabrir o projeto;
  - resultado: 0 erros.
- **Tamanhos de tela**: de 256×144 a 3840×2160 (micro, compacto, padrão, ultra), em Qt 6 e Qt 5, com 0 erros.
- **Projetos da outra linha**: um projeto salvo pelo próprio código de 07/12 (multicâmera com o som no ângulo 2,
  curvas, máscara à mão invertida e rastreamento com pixelização) abre na 0.7.0 com tudo preservado. A exportação
  sai com código 0 e 12,0 s, a duração esperada.
- **Capturas**: em `rodada-2612/capturas/`.

## Não testado

- **FreeBSD de verdade**: como na rodada anterior, a instalação foi simulada com o pkg 2.9.2 no Linux. Os scripts
  do pacote não rodaram num FreeBSD real.
- **Material real**: a sincronia e o rastreamento foram testados com vídeos sintéticos (cliques de som, caixa em
  movimento). Faltam vídeos de câmeras de verdade, com ruído, eco e objetos que mudam de forma ou saem do quadro.
- **Prévia ao vivo**: durante a reprodução, antes de os trechos da prévia fiel ficarem prontos, as câmeras tocam
  com o som de cada uma e sem curvas, máscara à mão nem região rastreada. Com a reprodução parada, o quadro exato
  já mostra tudo, e os trechos prontos também. É o mesmo comportamento dos outros efeitos da 0.6.

## Aval e repositório único (26/12, 13h04 e 13h05)

- **Pedidos**:
  - 13h04: "atualize o repositório do Directeur com a ultima entrega aprovada. Daqui em diante trabalharemos sempre
    nesse repositório.";
  - 13h05, quando comecei a olhar o repositório do pouOS para procurar outra entrega: "Não, voce vai usar o
    repositorio dp Directeur".
- **Leitura adotada**: a última entrega aprovada é esta 0.7.0, que já estava no `main`. A partir de agora, a base do
  código é o `main` deste repositório, e não mais o `sistema/` do pouOS.
- **Conferência**: um clone novo do `main` (`43a29d8`) bate com `entrega/manifeste-2612.txt` (os dois `.pkg`) e
  com os 28 itens de `historico/manifeste-historico.txt`.
- **O que mudou**:
  - `CLAUDE.md`: o repositório é único e a base é o `main`;
  - README e LEIA-ME: dizem qual é a entrega aprovada;
  - `historico/LEIA-ME.md`: registra o aval;
  - simulação: o Directeur 0.6.0 da ISO de 16/12 foi para `tests/pouos-iso/directeur-0.6.0-iso1612.pkg` (os
    arquivos como a ISO instala, com os 33 `.pyc`). Com isso, `pouos/simular-atualizacao.sh` roda sem o clone do
    pouOS.
- **Teste**: a simulação, rodando só com o que está neste repositório, deu de novo `directeur 0.6.0 -> 0.7.0`, sem
  `.pyc` antigo e sem sobras ao remover.

## Entrega

- **Ramo**: `rodada-2612`, levado ao `main` e aprovado em 26/12, 13h04.
- **Pacotes**: `pacotes/freebsd15-amd64/All/directeur-0.7.0.pkg` e `pacotes/freebsd14-i386/All/directeur-0.7.0.pkg`.
- **Índices do repositório pkg**: em cada uma dessas pastas.
- **Manifesto**: `entrega/manifeste-2612.txt`.
- **Instalação**: `doas sh entrega/instalar-pouos.sh`.
