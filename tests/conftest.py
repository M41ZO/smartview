from __future__ import annotations

import gc
import os
import sys
from collections.abc import Iterator
from importlib.resources import files
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from PySide6.QtWidgets import QApplication


@pytest.fixture(scope="session")
def qapp(tmp_path_factory: pytest.TempPathFactory) -> Iterator[QApplication]:
    """Un seul QApplication pour toute la session, sans affichage.

    Qt est importé ici, à la demande : les tests du core n'en dépendent pas.
    QSettings écrit dans un dossier temporaire, jamais dans la vraie
    configuration de l'utilisateur.
    """
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication

    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope,
                      str(tmp_path_factory.mktemp("settings")))
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    app.setOrganizationName("smartview-tests")
    app.setApplicationName("SmartView-tests")
    from smartview.ui import theme

    app.setStyle("Fusion")
    theme.load_bundled_fonts()
    theme.apply(app, theme.LIGHT)  # comme l'application, de façon déterministe
    yield app


@pytest.fixture(autouse=True)
def _qt_cleanup() -> Iterator[None]:
    """Après chaque test Qt : détruire les objets à un moment sûr.

    Sans cela, les objets Qt des tests précédents sont détruits au hasard du
    ramasse-miettes, parfois au milieu d'une boucle d'événements.
    """
    yield
    if "PySide6.QtWidgets" not in sys.modules:
        return  # test du core : Qt jamais chargé
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        return
    from smartview.ui import theme

    if theme.mode() != "system" or theme.current() is not theme.LIGHT:
        theme._mode = "system"  # un test a changé de thème : état initial
        theme.apply(app, theme.LIGHT)
    for widget in QApplication.topLevelWidgets():
        widget.close()
        widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    gc.collect()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def fixture_text(name: str) -> str:
    """Contenu d'un fichier de smartview/demo_data ; skip si absent."""
    resource = files("smartview.demo_data") / name
    if not resource.is_file():
        pytest.skip(f"fixture {name} absente de smartview/demo_data/")
    return resource.read_text(encoding="utf-8")
