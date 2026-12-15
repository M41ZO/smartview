"""Point d'entrée : options et refus de démarrer en root."""

from __future__ import annotations

import os
import subprocess
import sys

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
