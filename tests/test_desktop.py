"""Fichier .desktop et cohérence de la documentation avec le code."""

from __future__ import annotations

import configparser
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from smartview.core.health import CAUTION_RAW_ATTRIBUTES

# tomllib : Python 3.11+ ; ces tests d'empaquetage sont ignorés sous 3.10.
tomllib = pytest.importorskip("tomllib")

ROOT = Path(__file__).resolve().parent.parent
DESKTOP = ROOT / "data" / "smartview.desktop"
README = (ROOT / "README.md").read_text()


def desktop_entry() -> configparser.SectionProxy:
    parser = configparser.ConfigParser(interpolation=None)
    parser.optionxform = str  # type: ignore[assignment,method-assign]  # clés sensibles à la casse
    parser.read(DESKTOP, encoding="utf-8")
    return parser["Desktop Entry"]


@pytest.mark.skipif(shutil.which("desktop-file-validate") is None,
                    reason="desktop-file-validate absent")
def test_desktop_file_is_valid() -> None:
    result = subprocess.run(["desktop-file-validate", str(DESKTOP)], capture_output=True,
                            text=True, timeout=30)
    assert result.returncode == 0 and result.stdout == "", result.stdout


def test_desktop_exec_matches_entry_point() -> None:
    scripts = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["gui-scripts"]
    entry = desktop_entry()
    assert entry["Exec"] == entry["TryExec"] == "smartview"
    assert "smartview" in scripts
    assert entry["Terminal"] == "false"
    assert "System" in entry["Categories"].split(";")


def test_desktop_file_name_matches_qt_desktop_file_name() -> None:
    # Wayland associe la fenêtre au fichier .desktop via setDesktopFileName.
    app_source = (ROOT / "smartview" / "app.py").read_text()
    assert f'setDesktopFileName("{DESKTOP.stem}")' in app_source


def test_readme_venv_desktop_command_rewrites_only_exec_lines(tmp_path: Path) -> None:
    # Commande du README (variante venv), exécutée telle quelle.
    command = re.search(r'sed -E "(s#.*?#)" \\', README)
    assert command is not None
    venv = "/opt/x/.venv/bin/smartview"
    sed = command.group(1).replace("$PWD/.venv/bin/smartview", venv).replace("\\$", "$")
    out = subprocess.run(["sed", "-E", sed, str(DESKTOP)], capture_output=True, text=True,
                         check=True).stdout
    lines = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
    assert lines["Exec"] == lines["TryExec"] == venv
    assert out.count(venv) == 2


def test_readme_lists_caution_attributes_from_code() -> None:
    table = re.findall(r"^\| (\d+) \| ", README, flags=re.MULTILINE)
    assert sorted(int(i) for i in table) == sorted(CAUTION_RAW_ATTRIBUTES)
    assert "188" in README  # exclusion documentée


def test_readme_documents_group_rule_requirements() -> None:
    text = " ".join(README.split())  # indépendant des retours à la ligne
    assert "lisent l'état SMART des disques sans mot de passe" in text
    assert "déconnectez-vous puis reconnectez-vous" in text
    assert "install --group" in text
    assert "apt install smartmontools" in text


def test_readme_temperature_ranges_match_core() -> None:
    from smartview.core.models import TemperatureLevel
    from smartview.core.temperature import HDD_THRESHOLDS, SSD_THRESHOLDS, temperature_ranges

    labels = {TemperatureLevel.NORMAL: "Normale", TemperatureLevel.WARM: "Chaude",
              TemperatureLevel.HOT: "Trop chaude"}
    for thresholds in (HDD_THRESHOLDS, SSD_THRESHOLDS):
        for level, text in temperature_ranges(thresholds).items():
            assert f"- {labels[level]} : {text}" in README


def test_title_images_are_transparent_and_used_in_readme(qapp, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtGui import QImage

    names = ("smartview-title-on-light.png", "smartview-title-on-dark.png")
    for name in names:
        image = QImage(str(ROOT / "data" / name))
        assert not image.isNull() and image.hasAlphaChannel()
        assert image.pixelColor(0, 0).alpha() == 0  # fond transparent
        assert f"data/{name}" in README
    # Le script versionné les régénère (outil de développement : il lui faut un
    # PySide6 importable par « python -I », ce qui n'est pas le cas d'un PySide6
    # embarqué comme celui de smartview-autonome).
    isolated = subprocess.run([sys.executable, "-I", "-c", "import PySide6"], capture_output=True)
    if isolated.returncode != 0:
        pytest.skip("PySide6 non importable en mode isolé (python -I)")
    result = subprocess.run([sys.executable, "-I", str(ROOT / "tools" / "render_title.py"),
                             str(tmp_path)], capture_output=True, text=True, timeout=120,
                            env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})
    assert result.returncode == 0, result.stderr
    for name in names:
        regenerated = QImage(str(tmp_path / name))
        original = QImage(str(ROOT / "data" / name))
        assert regenerated.size() == original.size()


def test_readme_credits_the_title_font() -> None:
    assert "UnifrakturMaguntia" in README
    assert "SIL Open Font License" in README
    assert "smartview/fonts/OFL.txt" in README
