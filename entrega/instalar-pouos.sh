#!/bin/sh
# Instala ou atualiza o Directeur no pouOS.
#   pouOS 1.0 (64 bits, FreeBSD 15)       -> pacotes/freebsd15-amd64/All/directeur-*.pkg
#   pouOS Légère (32 bits, FreeBSD 14)    -> pacotes/freebsd14-i386/All/directeur-*.pkg
# Uso: doas sh entrega/instalar-pouos.sh [arquivo.pkg]
# Substitui qualquer versão anterior (inclusive a 0.6.0 da ISO) e mantém a instalação
# no Live com armazenamento persistente, como faz a Boutique.
set -e
export ASSUME_ALWAYS_YES=yes PAGER=cat
[ "$(id -u)" -eq 0 ] || { echo "Execute como administrador: doas sh $0"; exit 1; }
AQUI=$(cd "$(dirname "$0")" && pwd)
RAIZ=$(dirname "$AQUI")
case "$(uname -p)" in
  amd64) ED=freebsd15-amd64; DEPS="python312 py312-qt6-pyqt qt6-multimedia qt6-svg py312-numpy ffmpeg" ;;
  i386)  ED=freebsd14-i386;  DEPS="python312 py312-qt5-pyqt qt5-multimedia qt5-svg py312-numpy ffmpeg" ;;
  *) echo "Arquitetura $(uname -p) não suportada (só amd64 e i386)."; exit 1 ;;
esac
PKGF="$1"
if [ -z "$PKGF" ]; then
  PKGF=$(ls -1 "$RAIZ/pacotes/$ED/All"/directeur-*.pkg "$AQUI"/directeur-*.pkg 2>/dev/null | tail -1)
fi
[ -f "$PKGF" ] || { echo "Pacote do Directeur para $ED não encontrado."; exit 1; }
FALTAM=""
for d in $DEPS; do pkg info -e "$d" || FALTAM="$FALTAM $d"; done
if [ -n "$FALTAM" ]; then
  echo "Instalando dependências:$FALTAM"
  pkg install -y $FALTAM
fi
echo "Instalando $(basename "$PKGF") ($ED)..."
pkg add "$PKGF"
[ -x /usr/local/sbin/pou-applications-maj ] && /bin/sh /usr/local/sbin/pou-applications-maj 2>/dev/null || true
[ -x /usr/local/libexec/pou-persistance ] && /usr/local/libexec/pou-persistance paquets >/dev/null 2>&1 || true
echo "Directeur $(pkg query %v directeur) instalado. Abra pelo Launchpad, pela pasta Aplicativos ou rode: directeur"
