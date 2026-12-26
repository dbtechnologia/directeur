# Directeur 0.7.0

Directeur 0.7.0 — código-fonte e pacotes pouOS da entrega de 26/12/2026, aprovada em 26/12/2026.
Todo o trabalho do Directeur acontece neste repositório; o `main` guarda sempre a última entrega aprovada.
Editor de vídeo não linear do pouOS. Também roda no FreeBSD, no Debian e no Ubuntu (i386 e x86_64), com Python 3,
Qt 6 ou Qt 5 e FFmpeg.

## O que está aqui

| Pasta | Conteúdo |
|---|---|
| `directeur/`, `data/`, `docs/`, `tests/` | Código-fonte do programa e testes. Parte da versão em vigor no pouOS 1.0 (a 0.6.0 com os caches de sistema da rodada de 16/12) e junta a ela os recursos da outra linha 0.5.0, de 07/12: multicâmera, rastreamento de movimento, máscaras desenhadas à mão e curvas de cor. Em `tests/` também estão o que a ISO do pouOS traz para os testes: o Directeur 0.6.0 como a ISO instala (`pouos-iso/`) e a camada PyQt6→PyQt5 do 32 bits (`pouos-i386-shim/`). |
| `pacotes/freebsd15-amd64/` | Pacote `.pkg` para o **pouOS 1.0, 64 bits** (FreeBSD 15.1, Plasma, PyQt6) e o índice do repositório pkg dessa edição. |
| `pacotes/freebsd14-i386/` | Pacote `.pkg` para o **pouOS Légère, 32 bits** (FreeBSD 14.5, XFCE, PyQt5) e o índice do repositório pkg dessa edição. |
| `pouos/` | Gerador dos pacotes (`gerar-pacotes.py`), simulação da atualização como o `pou-maj-aide` faz (`simular-atualizacao.sh`), caches de sistema de cada edição e as listas de pacotes do pouOS usadas para fixar as versões das dependências. |
| `entrega/` | Instalador (`instalar-pouos.sh`) e manifesto de cada entrega (`manifeste-DDMM.txt`: parte, arquivo, bytes, SHA-256). |
| `rodada-DDMM/` | Notas de cada rodada: pedidos com horário, causas medidas e correções, o que não foi testado, pendências. |
| `packaging/` | Pacote `.deb` (Debian/Ubuntu) e port do FreeBSD. |
| `historico/` | Todas as entregas anteriores, guardadas como chegaram: Tesoura 0.4.0, Ciseaux 0.5.0, as duas linhas da 0.5.0 e a 0.6.0, com capturas, linha do tempo das rodadas (`historico/LEIA-ME.md`) e manifesto SHA-256. |
| `CLAUDE.md` | Regras de trabalho deste repositório, lidas por toda sessão do Claude. |

## O que não está aqui (e por quê)

- As dependências (Python 3.12, PyQt, Qt Multimedia, numpy, FFmpeg, plugins frei0r, LADSPA e LV2): são pacotes oficiais do
  FreeBSD, já instalados nas duas edições do pouOS 1.0 e listados em `pouos/pacotes-pouos/`.
- O bytecode (`.pyc`): é gerado na instalação pelo próprio pacote, no mesmo modo da ISO (hash sem verificação).
- A gravação de narração da linha 0.5.0 de 07/12: a linha atual já tem a sua, então ela não foi copiada. Os
  outros recursos daquela linha (as três trilhas de sobreposição, por exemplo) já estavam cobertos aqui, com
  até 16 trilhas de vídeo e 16 de áudio.
- O `.deb` e o código compactado da 0.7.0: saem de `make deb` e do port; a entrega para o pouOS é o `.pkg`.

## Instalar ou atualizar no pouOS

```sh
doas sh entrega/instalar-pouos.sh
```

O instalador reconhece a edição (64 ou 32 bits) e instala o pacote certo. Se uma versão anterior já estiver no
sistema, inclusive a 0.6.0 da ISO, ele a substitui. Para conferir um pacote antes:

```sh
pkg info -F pacotes/freebsd15-amd64/All/directeur-0.7.0.pkg
sha256 pacotes/*/All/directeur-0.7.0.pkg     # compare com entrega/manifeste-2612.txt
```

## Gerar os pacotes

```sh
python3 pouos/gerar-pacotes.py            # no FreeBSD/pouOS, com o pkg do sistema
python3 pouos/gerar-pacotes.py --pkg /opt/pkg292/sbin/pkg   # no Linux (veja pouos/LEIA-ME.md)
```

Antes de entregar, simule a atualização a partir da versão anterior:

```sh
PKG=/opt/pkg292/sbin/pkg sh pouos/simular-atualizacao.sh        # a partir da 0.6.0 da ISO (tests/pouos-iso/)
PKG=/opt/pkg292/sbin/pkg sh pouos/simular-atualizacao.sh historico/0.6.1/freebsd15-amd64/directeur-0.6.1.pkg
```

---

## O programa

## Recursos

- **Linha do tempo**: V1 magnética, trilhas de sobreposição V2…V16 e de áudio A1…A16, títulos na trilha T. Cada trilha
  pode ficar muda, em solo ou travada, e ter altura própria. O zoom do tempo e o das trilhas usam barras de rolagem
  com zoom (arraste as pontas), deslizantes, Ctrl+roda e Alt+roda.
- **Edição**: cortar, aparar, mover, duplicar, seleção múltipla, ímã, marcadores, intervalo I/O, desfazer ilimitado,
  congelar quadro, velocidade 0,25×–4×, de trás para frente, separar e extrair áudio (WAV, FLAC, MP3, AAC).
  Menus de contexto em clipes, transições, trilhas e áreas vazias.
- **Importação ampla**: vídeo de celular gravado em pé (rotação), entrelaçado (vira progressivo), HDR PQ/HLG
  (convertido para SDR), pixel anamórfico, GIF e WebP animados, SVG, HEIC, sequências de imagens numeradas e
  arquivos com várias faixas de áudio. Dá para importar uma pasta inteira e reconectar mídias que mudaram de lugar.
  Fontes que o player não toca direto ganham uma cópia normalizada para a prévia, sozinhas.
- **Formatos de tela**: horizontal, cinema, clássico, vertical (9:16, 4:5, 3:4, 2:3), quadrado ou personalizado.
  O botão Girar troca horizontal por vertical. Cada clipe pode encaixar, preencher, esticar ou usar fundo desfocado.
  Ao importar o primeiro vídeo em pé, o Directeur oferece mudar a tela. Há guias de áreas seguras, terços, centro e
  das zonas cobertas pela interface dos apps de vídeo vertical.
- **Transições**: 65 tipos, 17 delas criativas (persianas, xadrez, relógio, espiral, coração, íris suave…), como
  objetos na linha do tempo. Clique para selecionar, arraste as bordas para mudar a duração e use o botão direito
  para trocar o tipo. Há um navegador com miniaturas e um botão "+" sobre cada corte.
- **Efeitos**: 80 de vídeo e 60 de áudio próprios, mais os plugins livres instalados (frei0r, LADSPA, LV2), numa
  pilha por clipe com ordem, liga/desliga e parâmetros. Entre eles: looks prontos, níveis, exposição, manter uma
  cor, duotone, glow, tilt-shift, neon, desenho animado, câmera térmica, glitch, caleidoscópio, câmera tremida, zoom
  no ritmo, vídeo 360° para plano, correção de perspectiva e de grande-angular, stop-motion; no áudio, equalizador
  paramétrico e de 18 bandas, nivelador, multibanda, de-clique, de-clip, remoção de zumbido, voz de podcast,
  karaokê, bitcrusher, auto-pan. Os plugins são testados automaticamente, e os incompatíveis ficam ocultos.
- **Cor e imagem**: brilho, contraste, saturação, gama, rodas de cor, temperatura, matiz, LUT .cube e escopos
  (forma de onda, parada RGB, vetorscópio, histograma).
- **Multicâmera**:
  - sincroniza os ângulos pelo som ou pelo início dos arquivos;
  - o painel Ângulos mostra uma miniatura de cada ângulo na agulha;
  - um clique ou as teclas 1 a 9 cortam ao vivo durante a reprodução;
  - o som pode vir sempre do mesmo ângulo (o microfone principal); onde esse ângulo não cobre, vale o som do
    próprio trecho;
  - no inspetor, dá para trocar o ângulo de um trecho inteiro.
- **Rastreamento de movimento**:
  - marque um objeto num quadro e o Directeur o acompanha do início ao fim do clipe;
  - a região pode ser desfocada ou pixelizada (rostos, placas), com intensidade e tamanho ajustáveis;
  - um título, uma seta ou um selo na sobreposição pode seguir o objeto, com keyframes criados sozinhos.
- **Máscaras**: elipse, retângulo, retângulo arredondado ou desenhada à mão (pontos suavizados), com borda suave e
  inversão.
- **Cor**: brilho, contraste, saturação, gama, rodas de sombras, meios-tons e luzes, e editor visual de curvas
  (geral, vermelho, verde e azul).
- **Composição**: keyframes de posição e escala com interpolação suave, keyframes de volume e chroma key.
  Câmera lenta com repetição de quadros, mistura suave ou interpolação de movimento.
- **Títulos e legendas**: modelos, animações (subir, entrar pelos lados, créditos rolando), SRT (importar e
  exportar) e legendas automáticas da fala com whisper.cpp, offline.
- **Áudio**: mixer com ganho, pan, mudo, solo e medidores por trilha e saída geral; medição de loudness EBU R128 da
  mixagem e de cada clipe (com nivelamento automático); alvo de loudness na exportação (−14, −16, −23, −24 LUFS);
  canais (mono, só esquerdo, só direito, inverter) e faixa de áudio por clipe; amostragem do projeto em 44,1, 48 ou
  96 kHz.
- **Reprodução**: J/K/L com 1×, 2×, 4× e 8× nos dois sentidos, repetir, tocar o intervalo I→O e ao redor da agulha,
  volume e mudo da prévia, código de tempo digitável (01:02:03:04, 10204, +2s, −15), rolagem da linha do tempo por
  página, contínua ou parada, e visualizador em tela cheia.
- **Prévia fiel**: renderização em trechos, em segundo plano, com o mesmo motor da exportação.
- **Exportação**, em segundo plano e com fila:
  - vídeo: H.264, H.265, AV1, VP9, ProRes (Proxy a 4444), DNxHR (LB a 444), FFV1, Ut Video, MPEG-2, MPEG-4,
    Motion JPEG, Theora e WMV, em MP4, MOV, MKV, WebM, MXF, AVI, MPG, TS, OGV ou WMV;
  - GPU: NVENC, Quick Sync e VAAPI, que só aparecem depois de um teste real na máquina;
  - animação: GIF, APNG e WebP;
  - áudio: MP3, AAC, Opus, Vorbis, FLAC, WAV (16, 24 ou 32 bits), AIFF, ALAC, AC-3 e WMA, ou um arquivo por
    trilha (stems);
  - imagem: PNG, JPEG, WebP, TIFF, AVIF, JPEG XL, BMP, QOI, DPX e EXR; também sequência de imagens e folha de
    contato.

  Há predefinições para YouTube, Reels, TikTok, Shorts, Instagram, WhatsApp, master ProRes, Avid, arquivo sem perdas,
  DVD, GIF, podcast e estúdio. Exportar em outro formato de tela reenquadra o projeto, por exemplo com fundo
  desfocado.
- **Assistentes**: detectar cenas, remover silêncios, legendas automáticas e conexão com assistentes do sistema
  (veja `docs/assistentes.md`).
- **Interface responsiva de 144p a 4K**, guiada por um sistema de design único (veja `docs/sistema-de-design.md`).
  Tem layouts prontos (Edição, Cor, Áudio, Legendagem), tamanho da interface de 75 % a 200 %, temas claro e escuro.
- **Atualizações pelo sistema**: os metadados AppStream fazem o Directeur aparecer na Boutique do pouOS, no Discover e
  no GNOME Software. A janela Ajuda → Componentes e atualizações mostra os componentes e abre a central de
  atualizações.

## Instalação

- **pouOS**: `doas sh entrega/instalar-pouos.sh` instala ou atualiza com o pacote da sua edição (veja acima). Depois
  que o repositório pkg do Directeur estiver ativo no sistema, as versões novas chegam pela Boutique e pela janela de
  atualizações.
- **FreeBSD**: o port em `packaging/freebsd/multimedia/directeur`, ou `sudo sh install.sh`.
- **Debian / Ubuntu**: `sudo apt install ./directeur_0.7.0_all.deb` (substitui os pacotes antigos `ciseaux` e `tesoura`), ou
  `sudo sh install.sh`.
- **Sem instalar**: `make run`.

Projetos de versões anteriores (`.ciseaux` e `.tesoura`) abrem normalmente.

## Testes

`make test` gera mídia sintética e exercita edição, efeitos, plugins, trechos da prévia e exportação.
`tests/test_v07.py` testa multicâmera (sincronia pelo som, corte, som de um ângulo fixo), rastreamento (seguir,
desfocar, pixelizar), máscara à mão e curvas. `tests/test_pouos.py` testa a integração com o pouOS: a camada PyQt6→PyQt5 da edição de 32 bits e os caches de
sistema.
`tests/test_v06.py` testa também:

- importação de mídias difíceis;
- tela vertical com todos os enquadramentos;
- cada efeito e cada transição do catálogo;
- cada formato de exportação disponível.
