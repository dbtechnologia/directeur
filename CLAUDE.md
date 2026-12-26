# Directeur: como trabalhar neste repositório

Directeur é o editor de vídeo não linear do pouOS (FreeBSD, Python 3, Qt 6 ou 5, FFmpeg). Responda e escreva em
português do Brasil. Os nomes do programa e das ferramentas do sistema seguem o pouOS (em francês).

## Formato de trabalho (o mesmo do repositório pouOS)

- **Repositório único**: desde 26/12/2026, todo o trabalho do Directeur acontece neste repositório
  (`dbtechnologia/directeur`). Não leia nem altere o repositório do pouOS para trabalhar no Directeur.

- **Ramos**
  - Cada rodada vai num ramo `rodada-DDMM`, com a data do pedido.
  - O ramo só entra no `main` com o aval do Guilherme.
  - Um commit por etapa, com a mensagem no padrão
    `Directeur X.Y.Z — <assunto> da entrega de DD/MM/AAAA`.
- **Notas da rodada**: `rodada-DDMM/pou-rodada-DDMM.md`, com:
  - o pedido com dia e horário, e a leitura adotada quando o pedido deixa margem;
  - as causas medidas e as correções (como reproduziu, o que mudou, números de antes e depois);
  - o que foi medido e testado;
  - o que não foi testado;
  - a entrega.
- **Pendências**: `rodada-DDMM/pou-pendente.md` guarda o que fica para a próxima sessão. Comece a próxima rodada
  lendo o último.
- **README.md e LEIA-ME.txt**: dizem o que está aqui e o que não está (e por quê). Atualize os dois quando a
  estrutura mudar.
- **Nunca apague entregas**: o que sai de uso vai para `historico/`, com uma linha em `historico/LEIA-ME.md` e no
  `historico/manifeste-historico.txt`.
- **Base do código**: o `main` deste repositório, que guarda a última entrega aprovada (hoje a 0.7.0, aprovada em
  26/12/2026). Cada rodada parte dele.
- **O que a ISO do pouOS traz** já está aqui, para os testes:
  - `tests/pouos-iso/`: o Directeur 0.6.0 como a ISO de 16/12 o instala;
  - `tests/pouos-i386-shim/`: a camada PyQt6→PyQt5 do 32 bits;
  - `pouos/pacotes-pouos/`: as versões dos pacotes de cada edição;
  - `pouos/cache-sistema/`: os caches de sistema.
- **Testes de interface**: nas duas versões do Qt e de 144p a 4K.

## Formato dos arquivos gerados (exceção ao pouOS)

A ISO do pouOS é entregue em partes `.tar.xz` com juntador. O Directeur **não** é: ele sai em pacotes `.pkg` do
FreeBSD, que entram pela Boutique e pela janela de atualizações (`pkg update`, `pkg upgrade`).

- **Gerar**:

  ```sh
  SOURCE_DATE_EPOCH=<data da entrega> python3 pouos/gerar-pacotes.py --pkg <pkg 2.9.2> --data DDMM
  ```

  Cria um pacote por edição e o índice do repositório pkg:
  - `pacotes/freebsd15-amd64/`: pouOS 1.0, FreeBSD 15.1, PyQt6;
  - `pacotes/freebsd14-i386/`: pouOS Légère, FreeBSD 14.5, PyQt5 (por baixo da camada que o sistema chama de
    PyQt6).
- **Manifesto**: o script grava `entrega/manifeste-DDMM.txt` (`parte|arquivo|bytes|sha256`).
- **Versão do pkg**: use a mesma do pouOS (2.9.2). Como compilar no Linux está em `pouos/LEIA-ME.md`.
- **Antes de entregar**:
  1. simule a atualização numa raiz (`pkg -r`) com a versão anterior instalada: `pouos/simular-atualizacao.sh`
     (sem argumento, parte da 0.6.0 da ISO, em `tests/pouos-iso/`; com o caminho de um `.pkg` do `historico/`,
     parte dele);
  2. confira que a linha `nome antiga -> nova` sai de `pkg upgrade -n`, como o `pou-maj-aide` lê;
  3. rode o programa a partir da raiz instalada.
- **Dependências**: vêm das listas `pouos/pacotes-pouos/<edição>.txt`, que retratam a ISO de 16/12. Se o Guilherme
  avisar de uma ISO nova, atualize as listas e `tests/pouos-iso/` com o que ele entregar.
- **Bytecode**: não vai no pacote. O script de pós-instalação apaga o antigo e recompila em hash sem verificação.
- **Outros formatos**: `.deb` (`make deb`) e o port do FreeBSD continuam existindo para fora do pouOS, mas a
  entrega para o pouOS é o `.pkg`.

## Testes

```sh
make test     # test_core, test_v06, test_v07, test_pouos (precisa de ffmpeg e numpy)
DIRECTEUR_QT=5 PYTHONPATH=. QT_QPA_PLATFORM=offscreen python3 tests/test_core.py
```

`tests/pouos-i386-shim/` é a camada PyQt6→PyQt5 copiada da ISO de 32 bits. Não a troque por uma imitação.

## Código

- **Pacote `directeur/`**:
  - `model.py`: projeto, clipes e trilhas;
  - `render.py`: grafo do FFmpeg;
  - `preview.py`: prévia ao vivo e prévia fiel;
  - `effects.py`: catálogo de efeitos;
  - `formats.py`: exportação;
  - `mainwindow.py`: janela;
  - `ui/`: sistema de design, painéis, mixer e diálogos;
  - `qt/`: compatibilidade entre PyQt5 e PyQt6.
- **Interface**: respeita `ui/tokens.py` e `docs/sistema-de-design.md`.
- **Efeitos novos**: seguem `docs/sistema-de-design.md`, inclusive contexto, estágio e rótulos `{u}`.
- **Nada de marcas, ícones ou textos de produtos de terceiros**: o Directeur é original.
