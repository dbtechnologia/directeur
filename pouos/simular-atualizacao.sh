#!/bin/sh
# Simula a atualização do Directeur num pouOS 1.0 (64 bits), como o pou-maj-aide faz:
# uma raiz com as dependências e uma versão anterior instalada, depois
# pkg update, pkg upgrade -n (lido com o mesmo awk do pou-maj-aide), pkg upgrade -y e pkg delete.
#
# Uso:
#   PKG=/opt/pkg292/sbin/pkg POUOS=../PouOS sh pouos/simular-atualizacao.sh          # de 0.6.0 (ISO 16/12)
#   PKG=/opt/pkg292/sbin/pkg sh pouos/simular-atualizacao.sh historico/0.6.1/freebsd15-amd64/directeur-0.6.1.pkg
#   MANTER=1 ...   deixa a raiz em $W para rodar o programa instalado
#
# POUOS é um clone do repositório dbtechnologia/PouOS: dele sai o Directeur 0.6.0 como está na ISO
# (sistema/amd64), com os .pyc em hash sem verificação. As dependências são pacotes falsos com as versões
# de pouos/pacotes-pouos/amd64.txt.
set -e
ANTERIOR="$1"
[ -n "$ANTERIOR" ] && ANTERIOR=$(cd "$(dirname "$ANTERIOR")" && pwd)/$(basename "$ANTERIOR")
REPO=$(cd "$(dirname "$0")/.." && pwd)
PKG=${PKG:-pkg}
W=${W:-/tmp/simula-directeur}
P="$PKG -o ABI=FreeBSD:15:amd64 -o OSVERSION=1501000 -o IGNORE_OSVERSION=yes"
LST=$REPO/pouos/pacotes-pouos/amd64.txt
rm -rf $W; mkdir -p $W/dep $W/raiz $W/repos $W/old/raiz

for n in python312 py312-qt6-pyqt qt6-multimedia qt6-svg py312-numpy ffmpeg; do
  v=$(awk -v n=$n '$1 == n {print $2}' $LST); o=$(awk -v n=$n '$1 == n {print $3}' $LST)
  mkdir -p $W/dep/$n/usr/local/share/doc/falso-$n; echo $n > $W/dep/$n/usr/local/share/doc/falso-$n/README
  printf 'name: %s\nversion: "%s"\norigin: %s\ncomment: falso\ndesc: falso\nmaintainer: x@y\nwww: x\nprefix: /usr/local\nabi: FreeBSD:15:amd64\n' \
    $n "$v" $o > $W/dep/$n.ucl
  echo /usr/local/share/doc/falso-$n/README > $W/dep/$n.plist
  $P create -M $W/dep/$n.ucl -r $W/dep/$n -p $W/dep/$n.plist -o $W/dep >/dev/null
done
for f in $W/dep/*.pkg; do $P -r $W/raiz add -q $f; done

if [ -n "$ANTERIOR" ]; then
  $P -r $W/raiz add -q "$ANTERIOR"
else
  S=${POUOS:?defina POUOS com o clone do repositório pouOS}/sistema/amd64/usr/local
  mkdir -p $W/old/raiz/usr/local/share $W/old/raiz/usr/local/bin
  cp -r $S/share/directeur $W/old/raiz/usr/local/share/; cp $S/bin/directeur $W/old/raiz/usr/local/bin/
  (cd $W/old/raiz && find usr -type f | sed 's|^|/|') > $W/old/plist
  printf 'name: directeur\nversion: "0.6.0"\norigin: multimedia/directeur\ncomment: "ISO 16/12"\ndesc: "ISO 16/12"\nmaintainer: x@y\nwww: x\nprefix: /usr/local\nabi: "FreeBSD:15:amd64"\n' > $W/old/m.ucl
  $P create -M $W/old/m.ucl -r $W/old/raiz -p $W/old/plist -o $W/old >/dev/null
  $P -r $W/raiz add -q $W/old/directeur-0.6.0.pkg
  # um .pyc que não pertence a pacote nenhum, como os gravados direto na ISO
  cp $S/share/directeur/directeur/__pycache__/media.cpython-312.pyc \
     $W/raiz/usr/local/share/directeur/directeur/__pycache__/extra-iso.cpython-312.pyc
fi
echo "instalado: $($P -r $W/raiz query '%n %v' | sort | tr '\n' ' ')"
echo "pyc antes: $(find $W/raiz/usr/local/share/directeur -name '*.pyc' | wc -l)"

printf 'Directeur: { url: "file://%s/pacotes/freebsd15-amd64", signature_type: "none", enabled: yes }\n' "$REPO" \
  > $W/repos/directeur.conf
$P -r $W/raiz -R $W/repos update -q
echo "--- pkg upgrade -n, lido como o pou-maj-aide lê:"
$P -r $W/raiz -R $W/repos upgrade -n 2>/dev/null | awk '/^\t[^ ]+: [^ ]+ -> [^ ]+/ {sub(/^\t/,""); sub(/:/,""); print}'
echo "--- pkg upgrade -y"
$P -r $W/raiz -R $W/repos upgrade -y 2>&1 | grep -v '^$' | tail -3
D=$W/raiz/usr/local/share/directeur
echo "depois: $($P -r $W/raiz query '%n %v' directeur)"
echo "pyc depois: $(find $D -name '*.pyc' | wc -l)"
echo "dependências: $($P -r $W/raiz query '%dn' directeur | sort | tr '\n' ' ')"
echo "lançador: $(grep '^exec' $W/raiz/usr/local/bin/directeur)"
echo "caches: $(ls $D/cache-sistema | tr '\n' ' ')($(ls $D/cache-sistema/fx-thumbs | wc -l) miniaturas)"
[ -n "$MANTER" ] && { echo "raiz mantida em $W/raiz"; exit 0; }
echo "--- pkg delete"
$P -r $W/raiz delete -y directeur 2>&1 | tail -1
echo "sobrou em share/directeur: $(find $D 2>/dev/null | wc -l)"
