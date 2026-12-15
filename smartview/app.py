"""Point d'entrée : `smartview` ou `python -m smartview [--demo]`."""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Callable, Sequence

ROOT_REFUSED = (
    "SmartView ne doit pas être lancé en root.\n"
    "Lancez-le avec votre compte habituel : les lectures SMART demandent\n"
    "elles-mêmes les droits nécessaires via polkit (pkexec)."
)


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="smartview", description="Affiche l'état SMART des disques (smartctl).")
    parser.add_argument("--demo", action="store_true",
                        help="charger des données d'exemple, sans root ni matériel")
    # parse_known_args : laisse passer les options Qt (-platform, -style…).
    args, _ = parser.parse_known_args(argv)
    return args


def running_as_root(geteuid: Callable[[], int] | None = None) -> bool:
    return (geteuid or os.geteuid)() == 0


def main(argv: Sequence[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    args = parse_args(argv[1:])

    # Vérifié avant toute création d'objet Qt : l'interface ne démarre jamais en root.
    if running_as_root():
        print(ROOT_REFUSED, file=sys.stderr)
        return 1

    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication

    from smartview.ui import theme
    from smartview.ui.main_window import THEME_SETTING, MainWindow
    from smartview.ui.smart_service import SmartService

    app = QApplication(argv)
    app.setApplicationName("SmartView")
    app.setOrganizationName("smartview")
    app.setDesktopFileName("smartview")
    # Avant toute fenêtre : palette et surfaces cohérentes ; mode mémorisé.
    saved_mode = str(QSettings().value(THEME_SETTING, "system"))
    theme.install(app, saved_mode)

    service = SmartService.create_demo() if args.demo else SmartService.create()
    window = MainWindow(service, demo=args.demo)
    window.show()
    window.start()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
