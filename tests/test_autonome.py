"""Paquet smartview-autonome (packaging/autonome) : cohérence, sans le construire.

La construction et l'installation réelles sont vérifiées dans des conteneurs
vierges (Ubuntu 22.04 / 24.04, Debian 12) : voir README, « Paquet autonome ».
"""

from __future__ import annotations

import ast
import importlib.util
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
AUTONOME = ROOT / "packaging" / "autonome"


def load_prune():  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location("prune_pyside", AUTONOME / "prune_pyside.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    previous, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


def test_pyside_wheels_are_pinned_with_hashes() -> None:
    text = (AUTONOME / "requirements.txt").read_text()
    pins = dict(re.findall(r"^([A-Za-z0-9_-]+)==(\S+)", text, flags=re.M))
    assert set(pins) == {"PySide6-Essentials", "shiboken6"}
    assert len(set(pins.values())) == 1  # même version de PySide6 et de shiboken6
    hashes = re.findall(r"--hash=sha256:([0-9a-f]+)", text)
    assert len(hashes) == 2 and all(len(h) == 64 for h in hashes)


def test_pruning_keeps_exactly_the_qt_modules_the_app_imports() -> None:
    used = set()
    for path in (ROOT / "smartview").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("PySide6."):
                used.add(node.module.split(".")[1])
    assert set(load_prune().KEPT_MODULES) == used


@pytest.mark.skipif(shutil.which("readelf") is None,
                    reason="readelf (binutils) absent : outil de construction seulement")
def test_readelf_parsing_does_not_depend_on_the_system_language() -> None:
    # Régression : avec une sortie en français, aucune dépendance n'était trouvée.
    needed = load_prune().needed_libraries(Path("/bin/ls"))
    assert any(name.startswith("libc.so") for name in needed)


def test_launcher_is_isolated_and_prefers_bundled_pyside() -> None:
    launcher = (AUTONOME / "smartview.launcher").read_text()
    assert launcher.splitlines()[0] == "#!/usr/bin/python3 -I"
    paths = re.search(r"sys\.path\[:0\] = \[(.*)\]", launcher).group(1)  # type: ignore[union-attr]
    assert paths.split(",")[0].strip() == '"/usr/lib/smartview/vendor"'
    assert "from smartview.app import main" in launcher


def test_the_two_packages_exclude_each_other() -> None:
    autonome = (AUTONOME / "control.in").read_text()
    native = (ROOT / "debian" / "control").read_text()
    assert "Package: smartview-autonome" in autonome and "Architecture: amd64" in autonome
    assert "Conflicts: smartview\n" in autonome and "Replaces: smartview\n" in autonome
    assert "Conflicts: smartview-autonome" in native and "Replaces: smartview-autonome" in native


def test_autonome_dependencies_cover_python_310_and_qt_runtime() -> None:
    control = (AUTONOME / "control.in").read_text()
    assert "python3 (>= 3.10)" in control
    # Noms changés sur Ubuntu 24.04 (« t64 ») : alternative obligatoire.
    assert "libglib2.0-0t64 | libglib2.0-0" in control
    for library in ("libxcb-cursor0", "libxkbcommon-x11-0", "libegl1", "libfontconfig1"):
        assert library in control
    assert "libgtk-3" not in control  # thème GTK3 retiré pour éviter cette dépendance
    project = (ROOT / "pyproject.toml").read_text()
    assert 'requires-python = ">=3.10"' in project


def test_build_script_verifies_hashes_and_supports_offline_builds() -> None:
    script = AUTONOME / "build.sh"
    assert subprocess.run(["bash", "-n", str(script)], timeout=30).returncode == 0
    text = script.read_text()
    assert "--require-hashes" in text and "sha256sum" in text and "SMARTVIEW_OFFLINE" in text
    ignored = (ROOT / ".gitignore").read_text()
    assert "dist/" in ignored and "packaging/autonome/.cache/" in ignored


def test_packaging_directories_stay_separate() -> None:
    # debian/ (natif) ne dépend jamais de packaging/autonome/ ; l'inverse se
    # limite à réutiliser debian/control (mainteneur), debian/copyright et
    # debian/changelog.
    documentary = {"changelog", "copyright"}  # simples mentions, sans effet sur la construction
    for path in (ROOT / "debian").rglob("*"):
        if path.is_file() and path.name not in documentary:
            assert "packaging/autonome" not in path.read_text(errors="ignore"), path
    used = set(re.findall(r"\$ROOT/(debian/[a-z]+)", (AUTONOME / "build.sh").read_text()))
    assert used == {"debian/control", "debian/copyright", "debian/changelog"}
