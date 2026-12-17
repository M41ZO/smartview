#!/bin/bash
# Construit le paquet natif « smartview » (Debian 13 et dérivées, PySide6 de la
# distribution) avec debhelper, puis range le résultat dans dist/.
# dpkg-buildpackage écrit dans le dossier PARENT du dépôt : on y reprend
# uniquement les fichiers de cette version, puis on nettoie.
#
#   ./packaging/native/build.sh
#
# Prérequis : sudo apt install debhelper dh-python pybuild-plugin-pyproject \
#   python3-all python3-setuptools python3-pytest
# Le paquet autonome (Ubuntu, Mint, Debian 12) : packaging/autonome/build.sh

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PARENT="$(dirname "$ROOT")"
cd "$ROOT"

VERSION="$(dpkg-parsechangelog -S Version)"
dpkg-buildpackage -us -uc -b

mkdir -p dist
for file in "$PARENT"/smartview_"$VERSION"_*.deb "$PARENT"/smartview_"$VERSION"_*.buildinfo \
            "$PARENT"/smartview_"$VERSION"_*.changes; do
    [[ -e $file ]] && mv -f -- "$file" dist/
done
fakeroot debian/rules clean > /dev/null
rm -rf build smartview.egg-info .pybuild
echo "Paquet : $ROOT/dist/smartview_${VERSION}_all.deb"
