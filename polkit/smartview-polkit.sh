#!/bin/bash
# Installe ou désinstalle smartview-helper, son action polkit et, en option,
# la règle de groupe (lecture du SMART sans mot de passe).
#
#   sudo ./polkit/smartview-polkit.sh install            # helper + action (auth_admin_keep)
#   sudo ./polkit/smartview-polkit.sh install --group    # + groupe smartview et règle polkit
#   sudo ./polkit/smartview-polkit.sh uninstall          # retire tout, y compris règle et groupe
#   ./polkit/smartview-polkit.sh status
#
# Si SmartView est installé par son paquet Debian, le helper et l'action
# polkit appartiennent au paquet : le script n'y touche pas et ne gère que le
# groupe et la règle (install --group / uninstall).
#
# Toutes les commandes sont idempotentes. SMARTVIEW_DESTDIR (vide par défaut)
# installe dans une arborescence alternative : réservé aux tests et à
# l'empaquetage.

set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DESTDIR="${SMARTVIEW_DESTDIR:-}"
HELPER_DIR="$DESTDIR/usr/libexec/smartview"
HELPER="$HELPER_DIR/smartview-helper"
POLICY="$DESTDIR/usr/share/polkit-1/actions/org.smartview.read-smart.policy"
RULES="$DESTDIR/etc/polkit-1/rules.d/50-smartview.rules"
GROUP=smartview

die() { echo "smartview-polkit: $*" >&2; exit 1; }

# Options de groupadd/groupdel pour agir dans SMARTVIEW_DESTDIR.
group_opts=()
[[ -n $DESTDIR ]] && group_opts=(--prefix "$DESTDIR")

group_entry() {
    if [[ -n $DESTDIR ]]; then
        grep "^$GROUP:" "$DESTDIR/etc/group" || true
    else
        getent group "$GROUP" || true
    fi
}

group_exists() { [[ -n $(group_entry) ]]; }

# Vrai si le fichier (chemin réel, sans SMARTVIEW_DESTDIR) appartient à un paquet.
owned_by_package() {
    command -v dpkg-query > /dev/null && dpkg-query -S "${1#"$DESTDIR"}" > /dev/null 2>&1
}

status() {
    for f in "$HELPER" "$POLICY" "$RULES"; do
        if [[ -e $f ]]; then ls -l "$f"; else echo "absent : $f"; fi
    done
    if group_exists; then
        echo "groupe $GROUP : présent (membres : $(group_entry | cut -d: -f4))"
    else
        echo "groupe $GROUP : absent"
    fi
}

install_base() {
    if owned_by_package "$HELPER"; then
        echo "Helper et action polkit fournis par le paquet smartview : inchangés."
        return
    fi
    [[ -x /usr/bin/python3 ]] || die "/usr/bin/python3 est requis par le helper"
    [[ -x /usr/sbin/smartctl || -x /usr/bin/smartctl ]] \
        || die "smartctl introuvable : sudo apt install smartmontools"
    install -d -o root -g root -m 0755 "$HELPER_DIR" "$(dirname "$POLICY")"
    install -o root -g root -m 0755 "$HERE/smartview-helper" "$HELPER"
    install -o root -g root -m 0644 "$HERE/org.smartview.read-smart.policy" "$POLICY"
}

install_group() {
    group_exists || groupadd "${group_opts[@]}" --system "$GROUP"
    # rules.d appartient normalement à root:polkitd (0750) : on ne modifie
    # le dossier que s'il n'existe pas encore.
    [[ -d $(dirname "$RULES") ]] || install -d -o root -g root -m 0755 "$(dirname "$RULES")"
    install -o root -g root -m 0644 "$HERE/50-smartview.rules" "$RULES"
}

case "${1:-}" in
    status)
        status
        exit 0
        ;;
esac

[[ $EUID -eq 0 ]] || die "à lancer avec sudo (droits root nécessaires)"

case "${1:-} ${2:-}" in
    "install ")
        install_base
        echo "Installé (mot de passe administrateur, gardé ~5 min) :"
        status
        ;;
    "install --group")
        install_base
        install_group
        echo "Installé, avec la règle de groupe :"
        status
        user="${SUDO_USER:-<utilisateur>}"
        echo
        echo "Les membres du groupe $GROUP lisent le SMART SANS mot de passe."
        echo "Pour vous ajouter :  sudo usermod -aG $GROUP $user"
        echo "puis déconnectez-vous et reconnectez-vous (l'appartenance au groupe"
        echo "n'est prise en compte qu'à l'ouverture de session)."
        ;;
    "uninstall ")
        rm -f -- "$RULES"
        if group_exists; then groupdel "${group_opts[@]}" "$GROUP"; fi
        if owned_by_package "$HELPER"; then
            echo "Règle et groupe $GROUP retirés ; helper et action polkit laissés au paquet"
            echo "smartview (désinstallez-le avec : sudo apt remove smartview)."
        else
            rm -f -- "$HELPER" "$POLICY"
            rmdir --ignore-fail-on-non-empty -- "$HELPER_DIR" 2>/dev/null || true
            echo "Désinstallé (helper, action polkit, règle et groupe $GROUP)."
        fi
        ;;
    *)
        die "usage : $0 install [--group] | uninstall | status"
        ;;
esac
