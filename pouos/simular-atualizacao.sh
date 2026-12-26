#!/bin/sh
# Simula a atualização do Directeur num pouOS 1.0 (64 bits), como o pou-maj-aide faz:
# uma raiz com as dependências e uma versão anterior instalada, depois
# pkg update, pkg upgrade -n (lido com o mesmo awk do pou-maj-aide), pkg upgrade -y e pkg delete.
#
# Uso:
#   PKG=/opt/pkg292/sbin/pkg sh pouos/simular-atualizacao.sh          # de 0.6.0, como está na ISO de 16/12
#   PKG=/opt/pkg292/sbin/pkg sh pouos/simular-atualizacao.sh historico/0.6.1/freebsd15-amd64/directeur-0.6.1.pkg
#   MANTER=1 ...   deixa a raiz em $W para rodar o programa instalado
#
# Sem argumento, parte de tests/pouos-iso/directeur-0.6.0-iso1612.pkg: os arquivos do Directeur como a ISO de
# 16/12 os instala, com os 33 .pyc em hash sem verificação. Tudo o que a simulação usa está neste repositório.
# As dependências são pacotes falsos com as versões de pouos/pacotes-pouos/amd64.txt.
set -e
ANTERIOR="$1"
[ -n "$ANTERIOR" ] && ANTERIOR=$(cd "$(dirname "$ANTERIOR")" && pwd)/$(basename "$ANTERIOR")
REPO=$(cd "$(dirname "$0")/.." && pwd)
PKG=${PKG:-pkg}
W=${W:-/tmp/simula-directeur}
P="$PKG -o ABI=FreeBSD:15:amd64 -o OSVERSION=1501000 -o IGNORE_OSVERSION=yes"
LST=$REPO/pouos/pacotes-pouos/amd64.txt
rm -rf $W; mkdir -p $W/dep $W/raiz $W/repos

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
  $P -r $W/raiz add -q $REPO/tests/pouos-iso/directeur-0.6.0-iso1612.pkg
  # um .pyc que não pertence a pacote nenhum, como os gravados direto na ISO
  C=$W/raiz/usr/local/share/directeur/directeur/__pycache__
  cp $C/media.cpython-312.pyc $C/extra-iso.cpython-312.pyc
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
