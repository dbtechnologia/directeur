# Pendente para a próxima rodada do Directeur

Leia antes: `rodada-2612/pou-rodada-2612.md` e `CLAUDE.md`.

## A. Ativar o repositório pkg do Directeur no pouOS (decisão do Guilherme)

- **O que já existe**: o `main` deste repositório tem os índices em `pacotes/<edição>/`. O primeiro requisito da
  rodada 25/12, levar o ramo ao `main`, está cumprido.
- **O que falta**:
  1. assinar o índice (`pkg repo pacotes/... /caminho/chave.key`) e usar `signature_type: "pubkey"`, com a chave
     pública no pouOS;
  2. colocar `/usr/local/etc/pkg/repos/Directeur.conf` em cada pouOS (exemplo em `pouos/LEIA-ME.md`). Pode ir no
     próprio pacote do Directeur ou na próxima ISO (`sistema/*/usr/local/etc/pkg/repos/` no repositório pouOS).
- **Depois disso**: as próximas versões chegam sozinhas pela Boutique e pela janela de atualizações.

## B. Testar numa VM FreeBSD 15.1 e 14.5

- **Instalação**: `doas sh entrega/instalar-pouos.sh` sobre a ISO de 16/12, em Live e no instalado.
- **Conferir**:
  - `pkg info directeur` mostra 0.7.0;
  - os `.pyc` foram recriados (flags = 1);
  - o atalho está em `/Applications`;
  - no 32 bits, a prévia toca vídeo e áudio;
  - a sincronia pelo som e o rastreamento funcionam com o `py312-numpy` da ISO.

## C. Multicâmera e rastreamento com material real

- **Sincronia**: testar com gravações de duas ou três câmeras de verdade, com ruído e eco.
- **Rastreamento**: testar com objetos que mudam de tamanho, giram ou saem do quadro. Hoje o rastreio é por
  correlação de modelo, sem escala nem rotação. Se falhar, os próximos passos são: atualizar o modelo aos poucos e
  procurar em mais de uma escala.
- **Prévia ao vivo**: durante a reprodução, tocar o som do ângulo escolhido e mostrar a região rastreada antes de
  a prévia fiel ficar pronta.

## D. Pendências do programa que continuam

- **PlixelLab e IAs**: integração com o PlixelLab e com as IAs (Governador de Sistema, Flacon, Eau, Crossfade,
  Canivete). Depende das especificações delas, que ainda não chegaram.
- **Interface em francês**, o padrão do pouOS.
- **Pan e fundo desfocado de vídeo na prévia ao vivo**: hoje só aparecem na prévia fiel e na exportação.
