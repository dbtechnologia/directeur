#!/bin/sh
# Instalador do Directeur para pouOS, FreeBSD, Debian e Ubuntu (i386 e x86_64).
# Uso: sudo sh install.sh [--sem-deps] [--minimo] [--prefix DIR]
#   --minimo   instala só o essencial (sem plugins frei0r/LADSPA/LV2 nem a fonte Inter)
set -e
cd "$(dirname "$0")"

DEPS=1; MIN=0; PREFIX=""
while [ $# -gt 0 ]; do
    case "$1" in
        --sem-deps|--no-deps) DEPS=0 ;;
        --minimo|--minimal) MIN=1 ;;
        --prefix) shift; PREFIX="$1" ;;
        -h|--help) echo "Uso: sudo sh install.sh [--sem-deps] [--minimo] [--prefix DIR]"; exit 0 ;;
        *) echo "Opção desconhecida: $1"; exit 1 ;;
    esac
    shift
done
[ "$(id -u)" -eq 0 ] || { echo "Execute como root (sudo sh install.sh)."; exit 1; }

OS=$(uname -s); ARCH=$(uname -m)
echo "Sistema: $OS ($ARCH)"

if [ "$OS" = "FreeBSD" ]; then
    [ -z "$PREFIX" ] && PREFIX=/usr/local
    if [ $DEPS -eq 1 ]; then
        PY=$(command -v python3 >/dev/null 2>&1 && python3 -c 'import sys; print("py%d%d" % sys.version_info[:2])' || echo py311)
        BASE="python3 ${PY}-qt6-pyqt qt6-multimedia ffmpeg shared-mime-info desktop-file-utils"
        EXTRA="frei0r swhplugins lilv swh-lv2 x42-plugins-lv2 inter"
        [ $MIN -eq 1 ] && EXTRA=""
        env ASSUME_ALWAYS_YES=yes pkg install -y $BASE
        for p in $EXTRA; do env ASSUME_ALWAYS_YES=yes pkg install -y "$p" || echo "Aviso: pacote opcional $p indisponível."; done
    fi
elif [ -f /etc/debian_version ]; then
    [ -z "$PREFIX" ] && PREFIX=/usr
    if [ $DEPS -eq 1 ]; then
        export DEBIAN_FRONTEND=noninteractive
        apt-get update
        apt-get install -y make python3 ffmpeg
        if apt-cache show python3-pyqt6.qtmultimedia >/dev/null 2>&1; then
            apt-get install -y python3-pyqt6 python3-pyqt6.qtmultimedia
        else
            echo "PyQt6 com multimídia indisponível neste sistema: usando PyQt5."
            apt-get install -y python3-pyqt5 python3-pyqt5.qtmultimedia libqt5multimedia5-plugins \
                gstreamer1.0-plugins-good gstreamer1.0-libav
        fi
        if [ $MIN -eq 0 ]; then
            for p in frei0r-plugins swh-plugins tap-plugins lilv-utils lsp-plugins-lv2 x42-plugins fonts-inter; do
                apt-get install -y "$p" || echo "Aviso: pacote opcional $p indisponível."
            done
        fi
    fi
else
    [ -z "$PREFIX" ] && PREFIX=/usr/local
    echo "Sistema não reconhecido: instale Python 3, PyQt6 (ou PyQt5) com QtMultimedia e FFmpeg."
fi

command -v make >/dev/null 2>&1 || { echo "Falta o 'make'."; exit 1; }
make install PREFIX="$PREFIX"
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database -q "$PREFIX/share/applications" || true
command -v update-mime-database >/dev/null 2>&1 && update-mime-database "$PREFIX/share/mime" || true
command -v gtk-update-icon-cache >/dev/null 2>&1 && gtk-update-icon-cache -q -f "$PREFIX/share/icons/hicolor" || true
command -v appstreamcli >/dev/null 2>&1 && appstreamcli refresh-cache --force >/dev/null 2>&1 || true
echo
echo "Directeur instalado em $PREFIX. Abra pelo menu de aplicativos ou rode: directeur"
