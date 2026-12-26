# Directeur 0.6 — notas da versão

Entregue em 15/12/2026. Pacotes: `directeur_0.6.0_all.deb` (i386 e amd64) e `directeur-0.6.0.tar.gz`, que é o distfile do port FreeBSD `multimedia/directeur`.

## O que entrou

- **Importação**
  - Detecta e corrige automaticamente:
    - vídeo girado (celular);
    - entrelaçado (bwdif);
    - HDR PQ/HLG, convertido para SDR com zscale e tonemap;
    - pixel anamórfico (SAR).
  - Lê GIF e WebP animados, SVG e HEIC.
  - Lê sequências de imagens numeradas e arquivos com várias faixas de áudio.
  - Importa pastas inteiras e reconecta mídias que mudaram de lugar.
  - Gera sozinho uma cópia normalizada para a prévia quando o player não toca a fonte.
- **Formatos de tela**
  - Presets agrupados: horizontal, cinema, clássico, vertical, quadrado ou personalizado; botão Girar.
  - Enquadramento por projeto e por clipe: encaixar, preencher, esticar ou fundo desfocado.
  - Cor de fundo configurável.
  - Guias de áreas seguras, terços, centro e zonas da interface de apps verticais.
- **Catálogo de efeitos**
  - 80 efeitos de vídeo e 60 de áudio próprios.
  - 65 transições, 17 delas criativas por expressão do xfade.
  - Câmera lenta suave por mistura ou por interpolação.
  - Títulos animados.
- **Áudio**
  - Mixer por trilha (ganho, pan, mudo, solo, medidores) e saída geral.
  - Medição EBU R128 da mixagem e por clipe, com nivelamento.
  - Alvo de loudness na exportação.
  - Canais e faixa de áudio por clipe; amostragem do projeto.
- **Reprodução**
  - J/K/L até 8× nos dois sentidos, repetir, tocar I→O e ao redor da agulha.
  - Volume da prévia e código de tempo digitável.
  - Rolagem configurável da linha do tempo e visualizador em tela cheia.
- **Exportação**
  - Vídeo: 13 codecs em 10 contêineres.
  - GPU (NVENC, QSV, VAAPI): só aparece depois de um teste real na máquina.
  - Animação: GIF, APNG e WebP.
  - Áudio: 10 formatos, ou stems por trilha.
  - Imagem: 10 formatos, sequência de imagens e folha de contato.
  - 16 predefinições, incluindo redes sociais com reenquadramento.
- **Correção**: plugins LV2 com URI `http://` não funcionavam, porque os dois-pontos não eram escapados. Agora funcionam 171 de 176, e os plugins mono rodam uma instância por canal.

## Testes que passaram

- `tests/test_core.py` em Qt 6 e Qt 5.
- `tests/test_v06.py`, que cobre:
  - todos os efeitos e todas as transições;
  - 58 exportações;
  - mídias difíceis;
  - projeto vertical.
- Interface em 256×144, 640×360, 960×600, 1600×960 e 3840×2160, nos dois Qt.
- O .deb atualiza da 0.5.0 para a 0.6.0 e o aplicativo instalado abre.

## Limites conhecidos

- **Prévia ao vivo**:
  - o pan e o fundo desfocado de vídeos só aparecem na prévia fiel e na exportação;
  - os medidores do mixer são indicativos (vêm dos picos das ondas).
- **Transições criativas**: renderizam mais devagar, porque a expressão é calculada pixel a pixel.
- **Sem hardware real**: GPU, FreeBSD/pouOS e microfone não foram testados em máquina real.
- **Ainda não feito**:
  - integração com o PlixelLab e com as IAs (Governador de Sistema, Flacon, Eau, Crossfade, Canivete), que precisam das especificações;
  - multicâmera;
  - rastreamento de movimento;
  - máscaras desenhadas à mão;
  - editor de curvas;
  - interface em francês.
