"""Point d'entrée : options et refus de démarrer en root."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from smartview.app import ROOT_REFUSED, main, parse_args, running_as_root


def test_parse_args() -> None:
    assert parse_args(["--demo"]).demo is True
    assert parse_args([]).demo is False
    # Les options propres à Qt ne font pas échouer l'analyse.
    assert parse_args(["-platform", "offscreen", "--demo"]).demo is True


def test_running_as_root() -> None:
    assert running_as_root(lambda: 0) is True
    assert running_as_root(lambda: 1000) is False


def test_main_refuses_root(monkeypatch: pytest.MonkeyPatch,
                           capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    assert main(["smartview", "--demo"]) == 1
    assert ROOT_REFUSED in capsys.readouterr().err


def test_root_refused_before_any_qt_import() -> None:
    """Dans un processus neuf : en root, Qt n'est même pas chargé."""
    code = ("import os, sys; os.geteuid = lambda: 0;"
            "from smartview.app import main; rc = main(['smartview', '--demo']);"
            "print('qt-loaded' if 'PySide6' in sys.modules else 'qt-not-loaded'); sys.exit(rc)")
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                            timeout=60, env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})
    assert result.returncode == 1
    assert result.stdout.strip() == "qt-not-loaded"
    assert "ne doit pas être lancé en root" in result.stderr


ENTRY_POINT_PROBE = r"""
import sys
from PySide6.QtWidgets import QApplication
import smartview.app as entry

def probe(*_args):
    from smartview.ui import theme
    app = QApplication.instance()
    window = next(w for w in app.topLevelWidgets()
                  if w.isVisible() and w.windowTitle().startswith("SmartView"))
    print(theme.current().name, theme.current().background,
          window.palette().window().color().name(),
          theme.current().accent in app.styleSheet(), window.title.font().family())
    return 0

QApplication.exec = probe  # pas de boucle d'événements : on inspecte puis on sort
sys.exit(entry.main(["smartview", "--demo"]))
"""


def run_probe(code: str, config_home: Path) -> subprocess.CompletedProcess[str]:
    """Lance une sonde avec une configuration isolée (jamais celle de l'utilisateur)."""
    return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          timeout=60, env={**os.environ, "QT_QPA_PLATFORM": "offscreen",
                                           "XDG_CONFIG_HOME": str(config_home)})


def test_real_entry_point_applies_a_consistent_theme(tmp_path: Path) -> None:
    # Régression : main() n'appliquait pas le thème ; les surfaces étaient
    # peintes en clair sur une palette système sombre (texte illisible).
    result = run_probe(ENTRY_POINT_PROBE, tmp_path)
    assert result.returncode == 0, result.stderr
    name, surfaces, window_bg, stylesheet_applied, title_font = result.stdout.split()
    assert name in ("light", "dark")
    assert window_bg == surfaces  # palette de la fenêtre = couleur des surfaces peintes
    assert stylesheet_applied == "True"  # feuille de style du thème (listes, tableau…)
    assert title_font == "UnifrakturMaguntia"  # police livrée, chargée au démarrage


DARK_SYSTEM_PROBE = r"""
import sys
import PySide6.QtWidgets as widgets
from PySide6.QtGui import QColor, QPalette

class DarkSystemApplication(widgets.QApplication):
    # Simule KDE en thème sombre : la palette du système est sombre au démarrage.
    def __init__(self, argv):
        super().__init__(argv)
        palette = QPalette()
        palette.setColor(QPalette.ColorRole.Window, QColor("#202326"))
        palette.setColor(QPalette.ColorRole.WindowText, QColor("#fcfcfc"))
        self.setPalette(palette)

widgets.QApplication = DarkSystemApplication
""" + ENTRY_POINT_PROBE


def test_dark_system_gives_dark_theme_everywhere(tmp_path: Path) -> None:
    # Cas réel du 15/12 : KDE en sombre. Détection AVANT le passage à Fusion.
    result = run_probe(DARK_SYSTEM_PROBE, tmp_path)
    assert result.returncode == 0, result.stderr
    name, surfaces, window_bg, stylesheet_applied, _title_font = result.stdout.split()
    assert name == "dark"
    assert window_bg == surfaces
    assert stylesheet_applied == "True"



@pytest.mark.parametrize("saved, expected", [("dark", "dark"), ("light", "light"),
                                             ("n'importe quoi", "light")])
def test_saved_theme_mode_is_restored_at_startup(tmp_path: Path, saved: str,
                                                 expected: str) -> None:
    # Préférence mémorisée par QSettings (~/.config/smartview/SmartView.conf).
    config = tmp_path / "smartview"
    config.mkdir()
    (config / "SmartView.conf").write_text(f"[General]\ntheme={saved}\n")
    result = run_probe(ENTRY_POINT_PROBE, tmp_path)
    assert result.returncode == 0, result.stderr
    name, surfaces, window_bg, _sheet, _font = result.stdout.split()
    assert name == expected and window_bg == surfaces
