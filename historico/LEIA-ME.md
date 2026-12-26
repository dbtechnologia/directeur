# Histórico do Directeur

As entregas anteriores ficam aqui como chegaram, sem alterações. O código em vigor está na raiz do repositório.
O manifesto `manifeste-historico.txt` traz arquivo, bytes e SHA-256 de cada item.

Os horários das entregas são os dos próprios arquivos (UTC−3). Antes de 25/12, os horários das mensagens com os
pedidos não ficaram registrados.

## Linha do tempo

| Data | Versão | Pasta | Origem |
|---|---|---|---|
| 07/12, 10h04 | Tesoura 0.4.0 | `0.4.0-tesoura/` | Linha deste projeto (conversa no Claude) |
| 07/12, 13h11 | Directeur 0.5.0 (outra linha) | `0.5.0/` | Primeiro commit do repositório (`37327eb`, "DVW Directeur", autor dBTech) |
| 09/12, 11h23 | Ciseaux 0.5.0 | `0.5.0-ciseaux/` | Linha deste projeto |
| 09/12, 11h32 | Directeur 0.5.0 | `0.5.0-linha-0912/` | Linha deste projeto, só com o nome trocado para Directeur |
| 15/12, 11h32 | Directeur 0.6.0 | `0.6.0/` | Linha deste projeto; foi a que entrou na ISO pouOS 1.0 |
| 16/12 | 0.6.0 + caches de sistema | (raiz, rodada 25/12) | Rodada de 16/12 do pouOS (`media.py`, `plugins.py`, `ui/browser.py`) |
| 25/12, 11h20 | Directeur 0.6.1 | `0.6.1/` (pacotes `.pkg` e manifesto) | Primeira rodada no repositório: `rodada-2512/` |
| 26/12, 12h04 | Directeur 0.7.0 | (raiz) | Junção das duas linhas: `rodada-2612/`. Aprovada em 26/12, 13h04 |

## Duas linhas da 0.5.0

Há duas versões diferentes com o número 0.5.0. Os arquivos não são iguais, e os SHA-256 estão no manifesto.

### `0.5.0/` — já estava no repositório em 07/12

- **Base**: Python 3, Qt 5 e numpy, com pacotes `.pkg` para FreeBSD 13, 14 e 15. O instalador
  `instalar-freebsd.sh` espera os pacotes ao lado, mas eles não vieram no commit.
- **Recursos que a outra linha ainda não tinha**:
  - edição multicâmera, com sincronização dos ângulos pelo áudio;
  - rastreamento de movimento, com desfoque ou pixelização da região e clipes que seguem o objeto;
  - máscaras desenhadas à mão;
  - editor visual de curvas de cor;
  - gravação de narração.
- **Destino**: os quatro primeiros entraram na 0.7.0 (rodada 26/12), adaptados à versão atual. Projetos salvos
  por essa linha abrem na 0.7.0 com multicâmera, rastreamento, máscaras e curvas.

### `0.4.0-tesoura/` → `0.5.0-ciseaux/` → `0.5.0-linha-0912/` → `0.6.0/`

- **Base**: Python 3 com Qt 6 ou Qt 5.
- **Recursos**:
  - camada de compatibilidade Qt;
  - prévia fiel;
  - sistema de design de 144p a 4K;
  - painéis redimensionáveis e barras de rolagem com zoom;
  - trilhas dinâmicas;
  - transições como objetos;
  - pilha de efeitos com plugins frei0r, LADSPA e LV2;
  - integração com o pouOS (AppStream, Boutique, atualizações);
  - na 0.6, o catálogo grande de efeitos e transições, o mixer e a exportação em mais de 50 formatos.

## Pedidos de cada rodada (resumo)

- **Até 07/12 (Tesoura 0.1 → 0.4)**
  - Pedido de um "clone idêntico do Final Cut" para FreeBSD, Debian e Ubuntu, em i386 e x86_64. Um clone idêntico
    foi recusado, por causa da marca e da aparência da Apple. A escolha ficou na opção 2: um editor original,
    inspirado no fluxo de trabalho.
  - Em seguida: "implemente todos os demais recursos", "implemente tudo que ainda falta" e "resolver todas as
    limitações da pré-visualização". Isso trouxe a prévia fiel da 0.4.
- **Até 09/12 (Ciseaux 0.5 → Directeur 0.5.0)**
  - Pedidos de interface:
    - zoom pela barra de rolagem e por deslizante, como no Logic 9, na horizontal e na vertical;
    - controle total do tamanho dos painéis, com recolher e expandir;
    - responsividade de 144p a 4K, com um padrão único de design para ferramentas e plugins.
  - Pedidos de recursos:
    - transições utilizáveis, com tipos e duração;
    - extrair o áudio;
    - plugins, efeitos, codecs e formatos;
    - integração com o pouOS, o PlixelLab e as IAs (Governador de Sistema, Flacon, Eau, Crossfade, Canivete);
    - atualização pela loja unificada e pela janela de atualizações;
    - funcionamento online e offline.
  - Nome definido: "Ele não se chama Tesoura, se chama Directeur."
- **15/12 (0.6.0)**: melhorar todas as ferramentas, com mais filtros, efeitos, transições, controles de áudio e de
  reprodução, compatibilidade, formatos de tela verticais e horizontais, e importação e exportação de imagens,
  áudios e vídeos. As notas da versão estão em `0.6.0/notas-0.6.md`.
- **25/12, 11h20 (0.6.1)**: trabalhar no repositório no formato do pouOS, com arquivos gerados em formatos
  compatíveis com o pouOS. Notas em `../rodada-2512/`.
- **26/12, 12h04 (0.7.0)**: "contine migrando o projeto". Notas em `../rodada-2612/`.
- **26/12, 13h04**: aval da 0.7.0 e repositório único: "atualize o repositório do Directeur com a ultima entrega
  aprovada. Daqui em diante trabalharemos sempre nesse repositório." Às 13h05: "voce vai usar o repositorio do
  Directeur".
