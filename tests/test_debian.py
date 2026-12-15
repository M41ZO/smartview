"""Cohérence de l'empaquetage Debian avec le code (sans outils Debian)."""

from __future__ import annotations

import ast
import email.parser
import os
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEBIAN = ROOT / "debian"


def control_paragraphs() -> list[dict[str, str]]:
    text = (DEBIAN / "control").read_text()
    parser = email.parser.HeaderParser()
    return [dict(parser.parsestr(block)) for block in text.strip().split("\n\n")]


def binary_depends() -> set[str]:
    package = control_paragraphs()[1]
    return {re.split(r"[\s(]", d.strip())[0] for d in package["Depends"].split(",") if d.strip()}


def test_qt_modules_used_by_the_app_are_package_dependencies() -> None:
    # Sinon le paquet s'installe mais l'application ne démarre pas.
    used = set()
    for path in (ROOT / "smartview").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("PySide6."):
                used.add(node.module.split(".")[1].lower())
    assert used == {"qtcore", "qtgui", "qtwidgets"}
    depends = binary_depends()
    for module in used:
        assert f"python3-pyside6.{module}" in depends


def test_runtime_tools_are_dependencies() -> None:
    assert {"smartmontools", "pkexec", "polkitd"} <= binary_depends()


def test_versions_match() -> None:
    changelog = (DEBIAN / "changelog").read_text().splitlines()[0]
    version = re.match(r"smartview \(([^)]+)\)", changelog).group(1)  # type: ignore[union-attr]
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    assert version == project["version"]  # paquet natif : même version
    assert (DEBIAN / "source" / "format").read_text().strip() == "3.0 (native)"


def test_installed_files_exist_and_helper_path_matches_core() -> None:
    from smartview.core.smartctl import HELPER_PATH

    for line in (DEBIAN / "smartview.install").read_text().splitlines():
        source, target = line.split()
        assert (ROOT / source).is_file(), source
        if source.endswith("smartview-helper"):
            assert "/" + target + "smartview-helper" == HELPER_PATH
    assert os.access(DEBIAN / "rules", os.X_OK)
    for line in (DEBIAN / "smartview.examples").read_text().split():
        assert (ROOT / line).is_file()


def test_licenses_are_declared() -> None:
    copyright_text = (DEBIAN / "copyright").read_text()
    assert "License: GPL-3+" in copyright_text and "License: OFL-1.1" in copyright_text
    assert "Files: smartview/fonts/*" in copyright_text
    assert (ROOT / "LICENSE").read_text().lstrip().startswith("GNU GENERAL PUBLIC LICENSE")
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    assert project["license"] == "GPL-3.0-or-later"
    assert set(project["license-files"]) == {"LICENSE", "smartview/fonts/OFL.txt"}


def test_group_rule_is_only_an_example_not_installed() -> None:
    # Choix utilisateur : la règle « sans mot de passe » reste hors installation.
    install = (DEBIAN / "smartview.install").read_text()
    assert "50-smartview.rules" not in install
    assert "rules.d" not in install
