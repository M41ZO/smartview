"""Réduit une installation de PySide6-Essentials au strict nécessaire pour SmartView.

On garde les modules utilisés (QtCore, QtGui, QtWidgets), les greffons
d'affichage, et toutes les bibliothèques Qt dont ces fichiers dépendent
réellement : la fermeture est calculée à partir des en-têtes ELF (readelf),
pas d'une liste écrite à la main. Le reste (outils de développement, QML,
Designer, SQL, TLS, traductions…) est supprimé.

    python3 -I prune_pyside.py DOSSIER_VENDOR

DOSSIER_VENDOR contient PySide6/ et shiboken6/ (roues décompressées).
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

# Modules Python de PySide6 réellement importés par SmartView.
KEPT_MODULES = ("QtCore", "QtGui", "QtWidgets")

# Catégories de greffons Qt nécessaires à l'affichage (X11, Wayland, thèmes,
# saisie, images, icônes). Les autres (designer, sqldrivers, tls, qmltooling,
# printsupport, networkinformation, côté serveur Wayland) sont retirées.
KEPT_PLUGIN_DIRS = (
    "platforms", "platformthemes", "platforminputcontexts", "xcbglintegrations",
    "egldeviceintegrations", "generic", "iconengines", "imageformats",
    "wayland-decoration-client", "wayland-graphics-integration-client",
    "wayland-shell-integration",
)

# Fichiers retirés explicitement, car ils tireraient des bibliothèques lourdes
# inutiles : liaison Python de QML (QML, réseau), clavier virtuel (Qt Quick),
# affichage VNC et écrans tactiles TUIO (réseau).
REMOVED_FILES = (
    "libpyside6qml.abi3.so*",
    "Qt/plugins/platforminputcontexts/libqtvirtualkeyboardplugin.so",
    "Qt/plugins/platforms/libqvnc.so",
    "Qt/plugins/generic/libqtuiotouchplugin.so",
    # Thème GTK3 : imposerait toute la pile GTK (gtk3, atk, cairo, pango) ;
    # SmartView a son propre thème, et la détection clair / sombre passe par
    # le greffon xdgdesktopportal, conservé.
    "Qt/plugins/platformthemes/libqgtk3.so",
)

# Dossiers de Qt/ sans utilité à l'exécution pour SmartView.
REMOVED_QT_DIRS = ("qml", "translations", "metatypes", "libexec")

# Contenus de PySide6/ propres au développement.
REMOVED_PYSIDE_DIRS = ("typesystems", "glue", "include", "scripts", "doc")


def needed_libraries(path: Path) -> list[str]:
    """Noms des bibliothèques liées (DT_NEEDED) d'un fichier ELF."""
    # LC_ALL=C : sortie de readelf indépendante de la langue du système ; on ne
    # s'appuie de toute façon que sur la balise (NEEDED) et les crochets.
    output = subprocess.run(["readelf", "-d", str(path)], capture_output=True, text=True,
                            check=True, env={"LC_ALL": "C", "PATH": "/usr/bin:/bin"}).stdout
    return re.findall(r"\(NEEDED\)[^\[\n]*\[([^\]]+)\]", output)


def is_elf(path: Path) -> bool:
    with path.open("rb") as handle:
        return handle.read(4) == b"\x7fELF"


def size_of(root: Path) -> int:
    return sum(p.stat().st_size for p in root.rglob("*") if p.is_file() and not p.is_symlink())


def prune(vendor: Path) -> None:
    pyside = vendor / "PySide6"
    qt = pyside / "Qt"
    lib_dir = qt / "lib"
    before = size_of(vendor)

    # 1. Modules Python : seuls les modules utilisés restent.
    for path in pyside.glob("Qt*.abi3.so"):
        if path.name.split(".")[0] not in KEPT_MODULES:
            path.unlink()
    for path in pyside.glob("*.pyi"):
        path.unlink()  # annotations de type : inutiles à l'exécution

    # 2. Exécutables de développement à la racine de PySide6 (lupdate, qmlls…).
    for path in pyside.iterdir():
        if path.is_file() and is_elf(path) and ".so" not in path.name:
            path.unlink()
    for name in REMOVED_PYSIDE_DIRS:
        shutil.rmtree(pyside / name, ignore_errors=True)
    for name in REMOVED_QT_DIRS:
        shutil.rmtree(qt / name, ignore_errors=True)

    for pattern in REMOVED_FILES:
        for path in pyside.glob(pattern):
            path.unlink()

    # 3. Greffons : catégories d'affichage uniquement.
    plugins = qt / "plugins"
    for path in plugins.iterdir():
        if path.name not in KEPT_PLUGIN_DIRS:
            shutil.rmtree(path)

    # Greffons liés à une bibliothèque Qt absente de la roue (ex. libQt6Pdf) :
    # ils ne pourraient jamais se charger.
    available = {p.name for p in lib_dir.iterdir()}
    for plugin in list(plugins.rglob("*.so")):
        missing = [n for n in needed_libraries(plugin)
                   if n.startswith("libQt6") and n not in available]
        if missing:
            print(f"greffon inutilisable retiré : {plugin.relative_to(qt)} (manque {missing[0]})")
            plugin.unlink()

    # 4. Bibliothèques Qt : fermeture des dépendances réelles.
    roots = [p for p in pyside.glob("*.so*") if p.is_file()]
    roots += [p for p in plugins.rglob("*.so") if p.is_file()]
    roots += [p for p in (vendor / "shiboken6").glob("*.so*") if p.is_file()]
    available = {p.name: p for p in lib_dir.iterdir()}
    kept: set[str] = set()
    pending = list(roots)
    while pending:
        current = pending.pop()
        for name in needed_libraries(current):
            if name in available and name not in kept:
                kept.add(name)
                pending.append(available[name].resolve())
    essential = {"libQt6Core.so.6", "libQt6Gui.so.6", "libQt6Widgets.so.6"}
    if not essential <= kept:
        raise SystemExit(f"fermeture incomplète, abandon : manque {sorted(essential - kept)}")
    removed_libs = []
    for name, path in available.items():
        if name not in kept and not any(k.startswith(name.split(".so")[0] + ".so") for k in kept):
            removed_libs.append(name)
            path.unlink()

    after = size_of(vendor)
    print(f"bibliothèques Qt gardées : {len(kept)}, retirées : {len(removed_libs)}")
    print(f"taille : {before / 1e6:.0f} Mo -> {after / 1e6:.0f} Mo")


if __name__ == "__main__":
    prune(Path(sys.argv[1]))
