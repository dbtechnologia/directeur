#!/usr/bin/env python3
"""pouOS — gera os pacotes .pkg do Directeur para as duas edições e o índice do repositório pkg.

Uso:  python3 pouos/gerar-pacotes.py [--pkg /caminho/do/pkg] [--saida pacotes] [--edicoes amd64,i386]

Roda no FreeBSD (usa o pkg do sistema) ou no Linux com o pkg do FreeBSD compilado
(https://github.com/freebsd/pkg; veja pouos/LEIA-ME.md). Para cada edição:

  amd64  pouOS 1.0 (FreeBSD 15.1, Plasma)       ABI FreeBSD:15:amd64  PyQt6 + Qt 6 Multimedia
  i386   pouOS Légère (FreeBSD 14.5, XFCE)       ABI FreeBSD:14:i386   PyQt5 + Qt 5 Multimedia

  1. instala o programa numa árvore temporária (make install, PYTHON=python3.12, como o pouOS);
  2. junta os caches de sistema da edição (pouos/cache-sistema): versão e filtros do FFmpeg, plugins
     validados e miniaturas dos efeitos, para a primeira abertura numa sessão Live ser rápida;
  3. escreve o +MANIFEST com as dependências nas versões das listas do pouOS (pouos/pacotes-pouos);
  4. pkg create → <saida>/<edição>/All/directeur-<versão>.pkg  e  pkg repo → índice do repositório;
  5. grava o manifesto da entrega (entrega/manifeste-<ddmm>.txt): parte|arquivo|bytes|sha256.

Os scripts do pacote apagam o bytecode antigo e recompilam (hash sem verificação, como na ISO),
atualizam MIME, atalhos e ícones; o gatilho do pouOS (pouos-applications.ucl) refaz /Applications.
"""
import argparse
import datetime
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)

EDICOES = {
    "amd64": dict(abi="FreeBSD:15:amd64", osversion="1501000", nome="pouOS 1.0 (64 bits, FreeBSD 15.1)", pasta="freebsd15-amd64",
                  deps=["python312", "py312-qt6-pyqt", "qt6-multimedia", "qt6-svg", "py312-numpy", "ffmpeg"]),
    "i386": dict(abi="FreeBSD:14:i386", osversion="1405000", nome="pouOS Légère (32 bits, FreeBSD 14.5)", pasta="freebsd14-i386",
                 deps=["python312", "py312-qt5-pyqt", "qt5-multimedia", "qt5-svg", "py312-numpy", "ffmpeg"]),
}
# recomendados: ampliam efeitos e plugins; o pouOS 1.0 já traz todos
SUGERIDOS = ["frei0r", "swhplugins", "lilv", "swh-lv2"]
PYTHON = "python3.12"
PREFIX = "/usr/local"


def versao():
    for linha in open(os.path.join(RAIZ, "directeur", "__init__.py")):
        if linha.startswith("__version__"):
            return linha.split('"')[1]
    sys.exit("versão não encontrada em directeur/__init__.py")


def lista_pouos(ed):
    """{nome: (versão, origem)} da lista de pacotes instalados na edição."""
    out = {}
    with open(os.path.join(AQUI, "pacotes-pouos", ed + ".txt"), encoding="utf-8") as f:
        for linha in f:
            p = linha.split()
            if len(p) >= 3:
                out[p[0]] = (p[1], p[2])
    return out


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def montar_arvore(ed, stage):
    subprocess.run(["make", "-s", "install", f"DESTDIR={stage}", f"PREFIX={PREFIX}", f"PYTHON={PYTHON}"],
                   cwd=RAIZ, check=True)
    dados = os.path.join(stage, PREFIX.lstrip("/"), "share", "directeur")
    cache = os.path.join(dados, "cache-sistema")
    shutil.copytree(os.path.join(AQUI, "cache-sistema", "comum"), cache)
    for f in sorted(os.listdir(os.path.join(AQUI, "cache-sistema", ed))):
        shutil.copy2(os.path.join(AQUI, "cache-sistema", ed, f), cache)
    for r, ds, fs in os.walk(stage):            # nada de bytecode da máquina que gerou
        for d in list(ds):
            if d == "__pycache__":
                shutil.rmtree(os.path.join(r, d))
                ds.remove(d)


def plist(stage):
    """Lista de arquivos (root:wheel) e diretórios próprios do Directeur."""
    linhas, flat = [], 0
    base = os.path.join(stage, PREFIX.lstrip("/"))
    for r, ds, fs in os.walk(base):
        ds.sort()
        for f in sorted(fs):
            p = os.path.join(r, f)
            caminho = "/" + os.path.relpath(p, stage)
            modo = "0755" if caminho.startswith(PREFIX + "/bin/") else "0644"
            linhas.append(f"@({'root'},{'wheel'},{modo}) {caminho}")
            flat += os.path.getsize(p)
    proprios = set()
    for r, ds, fs in os.walk(base):
        rel = "/" + os.path.relpath(r, stage)
        if rel.startswith((PREFIX + "/share/directeur", PREFIX + "/share/doc/directeur")):
            proprios.add(rel)
    for d in sorted(proprios, key=lambda x: -x.count("/")):
        linhas.append(f"@dir(root,wheel,0755) {d}")
    return linhas, flat


SCRIPT_POS = r"""# bytecode: a ISO traz .pyc em hash sem verificação, que continuariam valendo no lugar do código novo.
# Apaga todos (depois que o pkg já removeu os arquivos da versão anterior) e recompila no mesmo modo.
find "${PKG_ROOTDIR}%(p)s/share/directeur" -type d -name __pycache__ -prune -exec rm -rf {} + 2>/dev/null || true
if [ -z "${PKG_ROOTDIR}" ] && [ -x %(p)s/bin/%(py)s ]; then
  %(p)s/bin/%(py)s -m compileall -q -f -j 0 --invalidation-mode unchecked-hash %(p)s/share/directeur/directeur >/dev/null 2>&1 || true
fi
update-mime-database "${PKG_ROOTDIR}%(p)s/share/mime" >/dev/null 2>&1 || true
update-desktop-database -q "${PKG_ROOTDIR}%(p)s/share/applications" >/dev/null 2>&1 || true
gtk-update-icon-cache -q -t -f "${PKG_ROOTDIR}%(p)s/share/icons/hicolor" >/dev/null 2>&1 || true
"""
SCRIPT_DEL = r"""find "${PKG_ROOTDIR}%(p)s/share/directeur" -type d -name __pycache__ -prune -exec rm -rf {} + 2>/dev/null || true
"""
SCRIPT_POSDEL = r"""update-mime-database "${PKG_ROOTDIR}%(p)s/share/mime" >/dev/null 2>&1 || true
update-desktop-database -q "${PKG_ROOTDIR}%(p)s/share/applications" >/dev/null 2>&1 || true
"""


def manifesto(ed, ver, flat):
    e = EDICOES[ed]
    lst = lista_pouos(ed)
    deps = {}
    for n in e["deps"]:
        if n not in lst:
            sys.exit(f"{ed}: dependência {n} não está na lista do pouOS")
        deps[n] = {"origin": lst[n][1], "version": lst[n][0]}
    faltam = [n for n in SUGERIDOS if n not in lst]
    v = {"p": PREFIX, "py": PYTHON}
    return {
        "name": "directeur", "version": ver, "origin": "multimedia/directeur",
        "comment": "Editor de vídeo não linear do pouOS",
        "desc": ("Directeur " + ver + ": editor de vídeo não linear do pouOS. Linha do tempo magnética, trilhas "
                 "ilimitadas, multicâmera sincronizada pelo som, rastreamento de movimento, 140 efeitos e 65 "
                 "transições próprios, plugins frei0r, LADSPA e LV2, curvas de cor, máscaras desenhadas à mão, "
                 "títulos animados, keyframes, chroma key, mixer com loudness EBU R128, formatos de tela verticais e "
                 "horizontais e exportação em mais de 50 formatos de vídeo, áudio e imagem."),
        "maintainer": "dbtechnologia@proton.me", "www": "https://github.com/dbtechnologia/directeur",
        "abi": e["abi"],
        "prefix": PREFIX, "flatsize": flat,
        "licenselogic": "single", "licenses": ["MIT"], "categories": ["multimedia", "python"],
        "deps": deps,
        "annotations": {"pouos_edition": e["nome"], "pouos_appid": "org.pou.Directeur",
                        "pouos_suggests": " ".join(n for n in SUGERIDOS if n not in faltam)},
        "scripts": {"post-install": SCRIPT_POS % v,
                    "pre-deinstall": SCRIPT_DEL % v, "post-deinstall": SCRIPT_POSDEL % v},
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--pkg", default=os.environ.get("PKG", shutil.which("pkg") or "/usr/local/sbin/pkg"))
    ap.add_argument("--saida", default=os.path.join(RAIZ, "pacotes"))
    ap.add_argument("--edicoes", default="amd64,i386")
    ap.add_argument("--data", default=datetime.date.today().strftime("%d%m"),
                    help="dia e mês da entrega, para o nome do manifesto (ddmm)")
    a = ap.parse_args()
    if not (a.pkg and os.path.exists(a.pkg)):
        sys.exit("pkg do FreeBSD não encontrado (use --pkg ou a variável PKG)")
    ver = versao()
    epoch = int(os.environ.get("SOURCE_DATE_EPOCH", subprocess.run(
        ["git", "log", "-1", "--format=%ct"], cwd=RAIZ, capture_output=True, text=True).stdout.strip() or "0"))
    entregues = []
    for ed in a.edicoes.split(","):
        e = EDICOES[ed]
        destino = os.path.join(a.saida, e["pasta"])
        todos = os.path.join(destino, "All")
        os.makedirs(todos, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=f"directeur-pkg-{ed}-") as tmp:
            stage = os.path.join(tmp, "raiz")
            montar_arvore(ed, stage)
            linhas, flat = plist(stage)
            with open(os.path.join(tmp, "plist"), "w") as f:
                f.write("\n".join(linhas) + "\n")
            with open(os.path.join(tmp, "+MANIFEST"), "w") as f:
                json.dump(manifesto(ed, ver, flat), f, ensure_ascii=False, indent=1)
            cmd = [a.pkg, "-o", f"ABI={e['abi']}", "-o", f"OSVERSION={e['osversion']}", "create", "-M", os.path.join(tmp, "+MANIFEST"),
                   "-r", stage, "-p", os.path.join(tmp, "plist"), "-o", todos]
            if epoch:
                cmd[6:6] = ["-t", str(epoch)]
            subprocess.run(cmd, check=True)
        arq = os.path.join(todos, f"directeur-{ver}.pkg")
        if not os.path.exists(arq):
            sys.exit(f"pkg create não gerou {arq}")
        # índice do repositório (pkg update / pkg upgrade da Boutique e da janela de atualizações)
        subprocess.run([a.pkg, "-o", f"ABI={e['abi']}", "-o", f"OSVERSION={e['osversion']}", "repo", "-q", destino],
                       check=True)
        entregues.append(arq)
        print(f"{ed}: {os.path.relpath(arq, RAIZ)}  {os.path.getsize(arq)} bytes  ({e['nome']})")
    man = os.path.join(RAIZ, "entrega", f"manifeste-{a.data}.txt")
    os.makedirs(os.path.dirname(man), exist_ok=True)
    with open(man, "w") as f:
        for n, arq in enumerate(entregues):
            f.write(f"{n:02d}|{os.path.relpath(arq, RAIZ)}|{os.path.getsize(arq)}|{sha256(arq)}\n")
    print("manifesto:", os.path.relpath(man, RAIZ))


if __name__ == "__main__":
    main()
