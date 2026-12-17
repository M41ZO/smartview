"""Cohérence de l'empaquetage Debian avec le code (sans outils Debian)."""

from __future__ import annotations

import ast
import email.parser
import os
import re
from pathlib import Path

import pytest

# tomllib : Python 3.11+ ; ces tests d'empaquetage sont ignorés sous 3.10.
tomllib = pytest.importorskip("tomllib")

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


def test_man_pages_document_the_real_command_line() -> None:
    from smartview.app import parse_args

    parser_options = {"--demo", "--help"}
    assert parse_args(["--demo"]).demo is True
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    from smartview.core.smartctl import HELPER_PATH

    listed = (DEBIAN / "smartview.manpages").read_text().split()
    assert listed == ["data/smartview.1", "data/smartview.fr.1"]
    for name in listed:
        page = (ROOT / name).read_text()
        flat = page.replace("\\-", "-")
        assert f"smartview {project['version']}" in flat.splitlines()[0]  # version à jour
        for option in parser_options:
            assert option in flat, (name, option)
        assert HELPER_PATH in flat


def test_lintian_overrides_target_installed_font_files() -> None:
    overrides = (DEBIAN / "smartview.lintian-overrides").read_text()
    for relative in ("smartview/fonts/UnifrakturMaguntia-Book.ttf", "smartview/fonts/OFL.txt"):
        assert (ROOT / relative).is_file()
        assert f"usr/lib/python3/dist-packages/{relative}" in overrides


def test_readme_install_commands_use_the_current_version() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    readme = (ROOT / "README.md").read_text()
    mentioned = set(re.findall(r"smartview_([0-9.]+)_all\.deb", readme))
    assert mentioned == {project["version"]}
    autonome = set(re.findall(r"smartview-autonome_([0-9.]+)_amd64\.deb", readme))
    assert autonome == {project["version"]}
    assert "dpkg -i" in readme  # mise en garde : dpkg ne télécharge pas les dépendances



def test_native_build_script_collects_results_in_dist() -> None:
    script = ROOT / "packaging" / "native" / "build.sh"
    assert os.access(script, os.X_OK)
    import subprocess

    assert subprocess.run(["bash", "-n", str(script)], timeout=30).returncode == 0
    text = script.read_text()
    assert "dpkg-buildpackage -us -uc -b" in text and "mkdir -p dist" in text
    assert 'smartview_"$VERSION"_' in text  # ne déplace que les fichiers de cette version
