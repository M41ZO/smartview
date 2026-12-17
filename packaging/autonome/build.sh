#!/bin/bash
# Construit dist/smartview-autonome_<version>_amd64.deb : SmartView avec PySide6
# embarqué, pour les systèmes qui ne fournissent pas PySide6 (Ubuntu 22.04 et
# 24.04, Linux Mint 21 et 22, Debian 12).
#
#   ./packaging/autonome/build.sh
#   SMARTVIEW_OFFLINE=1 ./packaging/autonome/build.sh   # sans réseau (roues en cache)
#
# Ni root ni debhelper : dpkg-deb --root-owner-group. Seul téléchargement : les
# roues PySide6 de requirements.txt, refusées si leur empreinte SHA-256 diffère.
# Le paquet natif « smartview » (Debian 13+) se construit séparément (debian/).

set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
CACHE="$HERE/.cache"
DIST="$ROOT/dist"

die() { echo "build.sh: $*" >&2; exit 1; }
for tool in dpkg-deb gzip readelf strip python3; do
    command -v "$tool" > /dev/null || die "outil manquant : $tool"
done

# Sources uniques : version (pyproject.toml), mainteneur (debian/control).
VERSION="$(sed -n 's/^version = "\(.*\)"$/\1/p' "$ROOT/pyproject.toml")"
MAINTAINER="$(sed -n 's/^Maintainer: //p' "$ROOT/debian/control")"
[[ -n $VERSION && -n $MAINTAINER ]] || die "version ou mainteneur introuvable"

if [[ -x $ROOT/.venv/bin/pip ]]; then PIP=("$ROOT/.venv/bin/pip"); else PIP=(python3 -m pip); fi

STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
PKG="$STAGE/pkg"
LIB="$PKG/usr/lib/smartview"
DOC="$PKG/usr/share/doc/smartview-autonome"

echo "== 1. Roues PySide6 (empreintes vérifiées)"
mkdir -p "$CACHE"
if [[ ${SMARTVIEW_OFFLINE:-0} == 1 ]]; then
    echo "   hors ligne : roues du cache uniquement"   # vérifiées ci-dessous
else
    "${PIP[@]}" download --quiet --require-hashes --no-deps --only-binary=:all: \
        --platform manylinux_2_28_x86_64 --python-version 3.10 --implementation cp \
        -r "$HERE/requirements.txt" -d "$CACHE"
fi
mapfile -t WHEELS < <(sed -n 's/^\([A-Za-z0-9_-]*\)==\([^ ]*\).*/\1 \2/p' "$HERE/requirements.txt")
mapfile -t HASHES < <(sed -n 's/.*--hash=sha256:\([0-9a-f]*\).*/\1/p' "$HERE/requirements.txt")
[[ ${#WHEELS[@]} -eq ${#HASHES[@]} ]] || die "requirements.txt : une empreinte par roue attendue"
mkdir -p "$LIB/vendor"
for i in "${!WHEELS[@]}"; do
    read -r name version <<< "${WHEELS[$i]}"
    wheel="$(ls "$CACHE"/"${name//-/_}"-"$version"-*.whl)"
    # Contrôle explicite, y compris pour une roue déjà présente dans le cache.
    actual="$(sha256sum "$wheel" | cut -d' ' -f1)"
    [[ $actual == "${HASHES[$i]}" ]] || die "empreinte invalide pour $(basename "$wheel")"
    python3 -I -m zipfile -e "$wheel" "$LIB/vendor"
done

echo "== 2. Réduction de PySide6 aux modules utilisés"
python3 -I "$HERE/prune_pyside.py" "$LIB/vendor"
# Caches Python éventuels (le postinst les régénère) et symboles de débogage.
find "$LIB/vendor" -type d -name __pycache__ -prune -exec rm -rf {} +
find "$LIB/vendor" -type f -name "*.so*" -exec strip --strip-unneeded {} +
echo "   après suppression des symboles : $(du -sm "$LIB/vendor" | cut -f1) Mo"

echo "== 3. Arborescence du paquet"
if git -C "$ROOT" rev-parse --git-dir > /dev/null 2>&1; then
    mapfile -t APP < <(git -C "$ROOT" ls-files smartview)   # fichiers suivis seulement
else
    mapfile -t APP < <(cd "$ROOT" && find smartview -type f ! -path '*/__pycache__/*')
fi
for file in "${APP[@]}"; do
    install -D -m 0644 "$ROOT/$file" "$LIB/$file"
done
install -D -m 0755 "$HERE/smartview.launcher" "$PKG/usr/bin/smartview"
install -D -m 0755 "$ROOT/polkit/smartview-helper" "$PKG/usr/libexec/smartview/smartview-helper"
install -D -m 0644 "$ROOT/polkit/org.smartview.read-smart.policy" \
    "$PKG/usr/share/polkit-1/actions/org.smartview.read-smart.policy"
install -D -m 0644 "$ROOT/data/smartview.desktop" "$PKG/usr/share/applications/smartview.desktop"
install -d "$PKG/usr/share/man/man1" "$PKG/usr/share/man/fr/man1"
gzip -9n < "$ROOT/data/smartview.1" > "$PKG/usr/share/man/man1/smartview.1.gz"
gzip -9n < "$ROOT/data/smartview.fr.1" > "$PKG/usr/share/man/fr/man1/smartview.1.gz"
install -d "$DOC/examples"
cat "$ROOT/debian/copyright" "$HERE/copyright.extra" > "$DOC/copyright"
gzip -9n < "$ROOT/README.md" > "$DOC/README.md.gz"
gzip -9n < "$ROOT/debian/changelog" > "$DOC/changelog.gz"
install -m 0644 "$ROOT/polkit/50-smartview.rules" "$DOC/examples/"
install -D -m 0644 "$HERE/lintian-overrides" "$PKG/usr/share/lintian/overrides/smartview-autonome"

# Droits : dossiers 0755, fichiers 0644, sauf les exécutables explicites.
find "$PKG" -type d -exec chmod 0755 {} +
find "$PKG" -type f -exec chmod 0644 {} +
chmod 0755 "$PKG/usr/bin/smartview" "$PKG/usr/libexec/smartview/smartview-helper"

echo "== 4. Métadonnées"
install -d "$PKG/DEBIAN"
install -m 0755 "$HERE/postinst" "$HERE/prerm" "$PKG/DEBIAN/"
INSTALLED_SIZE="$(du -sk --apparent-size --exclude=DEBIAN "$PKG" | cut -f1)"
sed -e "s|@VERSION@|$VERSION|" -e "s|@MAINTAINER@|$MAINTAINER|" \
    -e "s|@INSTALLED_SIZE@|$INSTALLED_SIZE|" "$HERE/control.in" > "$PKG/DEBIAN/control.multiline"
# Dans un paquet binaire, Depends/Conflicts/Replaces tiennent sur une seule ligne
# (control.in les répartit sur plusieurs pour rester lisible).
python3 -I - "$PKG/DEBIAN/control.multiline" > "$PKG/DEBIAN/control" <<'PY'
import sys
out = []
for line in open(sys.argv[1], encoding="utf-8").read().splitlines():
    if line.startswith(" ") and out and out[-1].split(":", 1)[0] in ("Depends", "Conflicts", "Replaces"):
        out[-1] += " " + line.strip()
    else:
        out.append(line)
print("\n".join(out))
PY
rm "$PKG/DEBIAN/control.multiline"
(cd "$PKG" && find usr -type f -print0 | sort -z | xargs -0 md5sum > DEBIAN/md5sums)

echo "== 5. Construction"
mkdir -p "$DIST"
OUTPUT="$DIST/smartview-autonome_${VERSION}_amd64.deb"
dpkg-deb --root-owner-group -Zxz --build "$PKG" "$OUTPUT" > /dev/null
echo "Paquet : $OUTPUT ($(du -h "$OUTPUT" | cut -f1), installé : $((INSTALLED_SIZE / 1024)) Mo)"
