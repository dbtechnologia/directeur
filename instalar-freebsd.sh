#!/bin/sh
# Instala o Directeur 0.5.0 no FreeBSD 13, 14 ou 15 (i386 ou amd64).
# Uso: sudo sh instalar-freebsd.sh   (na pasta onde estão os .pkg)
set -e
cd "$(dirname "$0")"
[ "$(id -u)" -eq 0 ] || { echo "Execute como root: sudo sh instalar-freebsd.sh"; exit 1; }
MAJ=$(freebsd-version -u | cut -d. -f1)
PKG="directeur-0.5.0-freebsd${MAJ}.pkg"
[ -f "$PKG" ] || { echo "Não há pacote para o FreeBSD $MAJ (há 13, 14 e 15)."; exit 1; }
env ASSUME_ALWAYS_YES=yes pkg bootstrap -f >/dev/null 2>&1 || true
pkg install -y python3
PY=$(python3 -c 'import sys; print("py%d%d" % sys.version_info[:2])')
pkg install -y "${PY}-qt5-pyqt" "${PY}-numpy" qt5-multimedia ffmpeg \
    gstreamer1-plugins-good gstreamer1-plugins-bad gstreamer1-libav \
    shared-mime-info desktop-file-utils
pkg add "$PKG"
echo "Directeur instalado. Abra pelo menu de aplicativos ou rode: directeur"
