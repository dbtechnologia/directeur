#!/bin/sh
# Gera directeur_<versão>_all.deb (Python puro: serve para i386 e amd64).
set -e
cd "$(dirname "$0")/../.."
VERSION=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' directeur/__init__.py)
STAGE=$(mktemp -d)
make install DESTDIR="$STAGE" PREFIX=/usr >/dev/null
mkdir -p "$STAGE/DEBIAN"
SIZE=$(du -sk "$STAGE/usr" | cut -f1)
sed -e "s/@VERSION@/$VERSION/" -e "s/@SIZE@/$SIZE/" packaging/debian/control.in > "$STAGE/DEBIAN/control"
cp packaging/debian/postinst packaging/debian/postrm "$STAGE/DEBIAN/"
chmod 755 "$STAGE/DEBIAN/postinst" "$STAGE/DEBIAN/postrm"
mkdir -p dist
dpkg-deb --root-owner-group --build "$STAGE" "dist/directeur_${VERSION}_all.deb" >/dev/null
rm -rf "$STAGE"
echo "Pacote: dist/directeur_${VERSION}_all.deb"
