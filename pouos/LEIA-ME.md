# Pacotes do Directeur para o pouOS

`gerar-pacotes.py` gera um `.pkg` para cada edição do pouOS e o índice do repositório pkg de cada uma.

| Edição | ABI | Interface | Pasta de saída |
|---|---|---|---|
| pouOS 1.0, 64 bits (FreeBSD 15.1, Plasma) | `FreeBSD:15:amd64` | PyQt6 + Qt 6 Multimedia | `pacotes/freebsd15-amd64/` |
| pouOS Légère, 32 bits (FreeBSD 14.5, XFCE) | `FreeBSD:14:i386` | PyQt5 + Qt 5 Multimedia | `pacotes/freebsd14-i386/` |

O código é o mesmo nas duas edições (Python puro). O que muda são as dependências e os caches de sistema.

## O que vai em cada pacote

- O programa em `/usr/local/share/directeur`, com o lançador `/usr/local/bin/directeur`, que usa `python3.12`
  como o pouOS.
- Atalho, ícone, tipo MIME dos projetos e metadados AppStream. Os metadados fazem o Directeur aparecer na
  Boutique.
- Os caches de sistema da edição, em `/usr/local/share/directeur/cache-sistema`:
  - `ffmpeg.json` (versão e filtros, com a chave de tamanho e data do executável);
  - plugins frei0r lidos e plugins validados;
  - 246 miniaturas de efeitos.

  Com isso, a primeira abertura numa sessão Live nova abre o FFmpeg 4 vezes, e não 231. Se o FFmpeg do sistema
  mudar, a chave deixa de bater e o Directeur recalcula sozinho.
- **Dependências** nas versões das listas do pouOS (`pacotes-pouos/`): `python312`, PyQt, Qt Multimedia, Qt SVG
  e `ffmpeg`.
- **Recomendados** (anotação `pouos_suggests`): frei0r, swhplugins, lilv e swh-lv2. O pouOS 1.0 já traz todos.

## Scripts do pacote

- **Depois de instalar**:
  - apaga todo o bytecode antigo e recompila em hash sem verificação, como na ISO;
  - atualiza MIME, atalhos e ícones;
  - o gatilho do pouOS (`pouos-applications.ucl`) refaz `/Applications`.

  Apagar o bytecode antigo é obrigatório. A ISO de 16/12 traz `.pyc` em hash sem verificação, e eles continuariam
  valendo no lugar do código novo depois de uma atualização.
- **Antes de remover**: apaga o bytecode, para não sobrar nada em `share/directeur`.
- **Instalação numa raiz** (`pkg -r`, construção da ISO): não recompila. As ferramentas da ISO gravam o bytecode.

## Gerar

No FreeBSD ou no pouOS:

```sh
python3.12 pouos/gerar-pacotes.py
```

No Linux, com o pkg do FreeBSD compilado na mesma versão do pouOS (2.9.2):

```sh
sudo apt install build-essential libarchive-dev libbsd-dev libmd-dev libssl-dev liblzma-dev libbz2-dev zlib1g-dev libzstd-dev
git clone --depth 1 --branch 2.9.2 https://github.com/freebsd/pkg && cd pkg
mkdir _b && cd _b && ../configure --prefix=/opt/pkg292 && make -j2 && sudo make install
cd - && python3 pouos/gerar-pacotes.py --pkg /opt/pkg292/sbin/pkg
```

Para pacotes idênticos byte a byte entre duas gerações, fixe a data com `SOURCE_DATE_EPOCH`. Sem ela, vale a data
do último commit. O manifesto da entrega (`entrega/manifeste-DDMM.txt`) traz parte, arquivo, bytes e SHA-256.

## Atualizar pela Boutique e pela janela de atualizações

A janela de atualizações (`pou-maj-aide verifier`) roda `pkg update` e `pkg upgrade -n` e lista as linhas
`nome antiga -> nova`. Num teste com o pkg 2.9.2 numa raiz com o Directeur 0.6.0 da ISO, o índice de
`pacotes/freebsd15-amd64` produziu exatamente `directeur 0.6.0 -> 0.6.1`, e o `pkg upgrade` instalou sem avisos.

Para que isso aconteça nos computadores com pouOS, o sistema precisa conhecer o repositório. Isso pede um arquivo
`/usr/local/etc/pkg/repos/Directeur.conf`, com o caminho fixo de cada edição. No 64 bits:

```
Directeur: {
  url: "https://raw.githubusercontent.com/dbtechnologia/directeur/main/pacotes/freebsd15-amd64",
  signature_type: "none",
  enabled: yes
}
```

No 32 bits, troque o fim do endereço por `freebsd14-i386`.

O arquivo ainda não está ativo, por dois motivos:

1. O `pou-maj-aide` trata qualquer falha de `pkg update` como "erreur reseau". Um endereço que ainda não existe,
   antes de este ramo entrar no `main`, faria a janela de atualizações acusar falta de rede para tudo.
2. O repositório não é assinado. Para ativá-lo em todas as máquinas, o certo é assinar o índice (`pkg repo … chave`)
   e trocar `signature_type` por `pubkey`.
