from __future__ import annotations

from importlib.resources import files

import pytest


def fixture_text(name: str) -> str:
    """Contenu d'un fichier de smartview/demo_data ; skip si absent."""
    resource = files("smartview.demo_data") / name
    if not resource.is_file():
        pytest.skip(f"fixture {name} absente de smartview/demo_data/")
    return resource.read_text(encoding="utf-8")
