#!/bin/bash
# Installe ou désinstalle smartview-helper et son action polkit.
#
#   sudo ./polkit/smartview-polkit.sh install
#   sudo ./polkit/smartview-polkit.sh uninstall
#   sudo ./polkit/smartview-polkit.sh status

set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HELPER_DIR=/usr/libexec/smartview
HELPER="$HELPER_DIR/smartview-helper"
POLICY=/usr/share/polkit-1/actions/org.smartview.read-smart.policy

die() { echo "smartview-polkit: $*" >&2; exit 1; }

status() {
    for f in "$HELPER" "$POLICY"; do
        if [[ -e $f ]]; then ls -l "$f"; else echo "absent : $f"; fi
    done
}

[[ ${1:-} == status ]] && { status; exit 0; }
[[ $EUID -eq 0 ]] || die "à lancer avec sudo (droits root nécessaires)"

case "${1:-}" in
    install)
        [[ -x /usr/bin/python3 ]] || die "/usr/bin/python3 est requis par le helper"
        [[ -x /usr/sbin/smartctl || -x /usr/bin/smartctl ]] \
            || die "smartctl introuvable : sudo apt install smartmontools"
        install -d -o root -g root -m 0755 "$HELPER_DIR"
        install -o root -g root -m 0755 "$HERE/smartview-helper" "$HELPER"
        install -o root -g root -m 0644 "$HERE/org.smartview.read-smart.policy" "$POLICY"
        echo "Installé :"
        status
        ;;
    uninstall)
        rm -f -- "$HELPER" "$POLICY"
        rmdir --ignore-fail-on-non-empty -- "$HELPER_DIR" 2>/dev/null || true
        echo "Désinstallé."
        ;;
    *)
        die "usage : $0 install | uninstall | status"
        ;;
esac
