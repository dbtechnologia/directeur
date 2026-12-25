# Rodada de 25/12/2026 — Directeur no repositório, no formato pouOS, com pacotes pouOS

Pedido (25/12, 11h20):

- trabalhar no repositório `dbtechnologia/directeur` daqui em diante, no mesmo formato de trabalho do projeto pouOS;
- exceção: a forma e o formato dos arquivos gerados, que devem ser compatíveis com o pouOS.

Leitura adotada, tirada do repositório pouOS (commit 7e79e96, de 25/12):

- o código-fonte da entrega fica no repositório;
- LEIA-ME/README dizem o que está aqui e o que não está (e por quê);
- notas por rodada: pedidos, causas medidas e correções, o que não foi testado, pendências;
- manifesto da entrega com SHA-256.

Exceção aplicada: em vez das partes `.tar.xz` com juntador, que valem para a ISO, o Directeur sai em `.pkg` do
FreeBSD, um por edição do pouOS, com índice de repositório pkg. É o formato que a Boutique e a janela de
atualizações (`pou-maj-aide`: `pkg update`, `pkg upgrade`, `pkg install`) já usam.

## Ponto de partida

- **Código em vigor**: a versão em vigor no pouOS 1.0 é a de `sistema/` no repositório pouOS. É a 0.6.0
  (`apps/directeur-0.6.0`) mais três arquivos da rodada de 16/12 (`media.py`, `plugins.py`, `ui/browser.py`),
  que trazem os caches de sistema. Foi esse código que veio para cá.
- **Arquivos que já estavam no repositório**: os três arquivos da 0.5.0 (`.deb`, `.tar.gz` e o instalador do
  FreeBSD) foram para `historico/0.5.0/`, sem alteração e sem apagar nada.
- **Caches de sistema** (`cache-sistema`): copiados das duas edições da ISO para `pouos/cache-sistema/`. As 246
  miniaturas são iguais nas duas e ficam uma vez só, em `comum/`.

## Causas medidas e correções

### 32 bits: Directeur sem player da prévia (pouOS Légère)

- **Causa**: a edição de 32 bits traz `site-packages/PyQt6`, uma camada que expõe o PyQt5 com o nome PyQt6 para as
  ferramentas do sistema. O Directeur procurava o PyQt6 primeiro, achava a camada e passava a usar a API do Qt 6.
  Com isso, `HAVE_MULTIMEDIA` ficava falso e o player da prévia não abria.
- **Reprodução**: a camada real do pouOS rodou sobre o PyQt5 no Linux. Antes da correção:
  `API PyQt6 QT6 True multimedia False`, e o `MediaPlayer` dava "QtMultimedia indisponível".
- **Correção** (`directeur/qt/__init__.py`): o PyQt6 só vale se `QT_VERSION_STR` começar com 6. Na camada, o
  Directeur usa o PyQt5 de verdade.
- **Depois**: `PyQt5 False True`, e o `MediaPlayer` funciona.
- **Teste novo**: `tests/test_pouos.py`, com a camada copiada da ISO.

### Bytecode antigo valendo depois de atualizar

- **Causa**: a ISO de 16/12 traz 33 `.pyc` em hash sem verificação (flags = 1). Nesse modo, o Python não confere o
  `.py`. Uma atualização que só trocasse os `.py` continuaria rodando o código antigo.
- **Correção**: o script de pós-instalação do pacote apaga todos os `__pycache__` de `share/directeur`, inclusive
  os que não pertencem a nenhum pacote, e recompila com `python3.12 -m compileall -f --invalidation-mode
  unchecked-hash`. Fica a mesma velocidade da ISO, já com o código novo.
- **Por que depois de instalar, e não antes**: no teste, apagar antes de instalar fazia o pkg avisar "missing file"
  ao remover a versão anterior. Depois de instalar, a atualização sai limpa.

### Lançador

- **Causa**: o `data/directeur.in` chamava `python3`. O pouOS só tem `python3.12`; o lançador da ISO tinha sido
  ajustado à mão.
- **Correção**: o Python agora vem do empacotamento (`@PYTHON@`):
  - `python3.12` no pacote pouOS;
  - `python3` no `.deb`;
  - `${PYTHON_CMD}` no port.

## Pacotes pouOS (`pouos/gerar-pacotes.py`)

- **Gerados** com o pkg 2.9.2, a mesma versão do pouOS, compilado no Linux a partir do código oficial:
  - `pacotes/freebsd15-amd64/All/directeur-0.6.1.pkg` (ABI `FreeBSD:15:amd64`, depende de PyQt6 e Qt 6 Multimedia);
  - `pacotes/freebsd14-i386/All/directeur-0.6.1.pkg` (ABI `FreeBSD:14:i386`, depende de PyQt5 e Qt 5 Multimedia).

  As versões das dependências vêm das listas do pouOS (`pouos/pacotes-pouos/`). Os arquivos são `root:wheel` e a
  compressão é zstd (`tzst`).
- **Índice do repositório pkg** em cada pasta: `meta.conf`, `packagesite.pkg`, `data.pkg`.
- **Data fixa**: os pacotes foram gerados com `SOURCE_DATE_EPOCH=1798210800` (25/12/2026, 12h). Gerar de novo com
  a mesma data dá arquivos idênticos byte a byte (conferido com `cmp`).
- **Manifesto**: `entrega/manifeste-2512.txt`.
- **Instalador**: `entrega/instalar-pouos.sh`.
  - reconhece a edição e instala as dependências que faltarem;
  - roda `pkg add`;
  - refaz `/Applications` e mantém a instalação no Live com armazenamento persistente, como a Boutique.

## Medido e testado

- **Simulação da atualização** com o pkg 2.9.2 numa raiz com as dependências e o Directeur 0.6.0 da ISO, com os
  33 `.pyc` mais um que não pertence a pacote nenhum:
  - `pkg upgrade -n`, lido com o mesmo `awk` do `pou-maj-aide`, deu `directeur 0.6.0 -> 0.6.1`;
  - o `pkg upgrade -y` saiu sem avisos, não sobrou nenhum `.pyc` antigo, e o lançador, a correção da camada e os
    caches estão no lugar;
  - o `pkg delete` não deixou nada em `share/directeur`;
  - `pkg add` do 0.6.1 por cima do 0.6.0 também substitui a versão.
- **Programa instalado pelo pacote de 32 bits**, rodando a partir da raiz de teste: abriu com PyQt6 e, pela camada
  do pouOS, com PyQt5. Nos dois casos, multimídia ativa, cache de sistema encontrado, janela aberta e clipe na
  linha do tempo.
- **Testes do programa**:
  - `tests/test_core.py` em Qt 6 e Qt 5;
  - `tests/test_v06.py` (139 efeitos, 65 transições, 58 exportações);
  - `tests/test_pouos.py`.

## Não testado

- **Hardware real e VM FreeBSD**: a instalação foi simulada com o pkg 2.9.2 no Linux. Os scripts do pacote
  (compileall, update-mime-database etc.) não rodaram num FreeBSD de verdade.
- **Live com armazenamento persistente**: não foi testado depois de instalar pelo instalador.
- **Repositório pkg pela internet**: ainda não está ativo nas máquinas (veja as pendências).
