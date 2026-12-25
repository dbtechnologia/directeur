# Pendente para a próxima rodada do Directeur

## A. Ativar o repositório pkg do Directeur no pouOS (decisão do Guilherme)

- **O que falta**: o índice já sai em `pacotes/<edição>/`. Para as versões novas chegarem sozinhas pela Boutique
  e pela janela de atualizações, cada pouOS precisa de `/usr/local/etc/pkg/repos/Directeur.conf`, apontando para o
  `main` deste repositório (exemplo em `pouos/LEIA-ME.md`).
- **Antes de ativar**:
  1. levar este ramo para o `main`; senão, `pkg update` falha e o `pou-maj-aide` mostra "erreur reseau" para tudo;
  2. assinar o índice (`pkg repo pacotes/... /caminho/chave.key`) e usar `signature_type: "pubkey"` com a chave
     pública no pouOS.
- **Onde entra o `.conf`**: no próprio pacote do Directeur, ou no repositório pouOS
  (`sistema/*/usr/local/etc/pkg/repos/`), na próxima ISO.

## B. Testar numa VM FreeBSD 15.1 e 14.5

- `doas sh entrega/instalar-pouos.sh` sobre a ISO de 16/12, em Live e no instalado.
- Conferir:
  - `pkg info directeur` mostra 0.6.1;
  - os `.pyc` foram recriados (flags = 1);
  - o atalho está em `/Applications`;
  - o Directeur abre rápido na sessão Live;
  - no 32 bits, a prévia toca vídeo e áudio.

## C. Pendências do programa que continuam (das notas da 0.6)

- Integração com o PlixelLab e com as IAs (Governador de Sistema, Flacon, Eau, Crossfade, Canivete). Depende das
  especificações delas.
- Multicâmera, rastreamento de movimento, máscaras desenhadas à mão, editor de curvas.
- Interface em francês (padrão do pouOS).
- Pan e fundo desfocado de vídeo na prévia ao vivo, que hoje só aparecem na prévia fiel e na exportação.
