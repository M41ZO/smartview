from __future__ import annotations

import os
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
    yield app


def fixture_text(name: str) -> str:
    """Contenu d'un fichier de smartview/demo_data ; skip si absent."""
    resource = files("smartview.demo_data") / name
    if not resource.is_file():
        pytest.skip(f"fixture {name} absente de smartview/demo_data/")
    return resource.read_text(encoding="utf-8")
