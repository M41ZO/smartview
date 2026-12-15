"""Les fixtures livrées (dépôt et paquet) ne contiennent aucun identifiant réel.

Après l'ajout d'une nouvelle sortie réelle : python -I tools/anonymize_fixtures.py
"""

from __future__ import annotations

import json
import sys
from importlib.resources import files
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = sorted(p.name for p in files("smartview.demo_data").iterdir() if p.name.endswith(".json"))


def load_tool():  # type: ignore[no-untyped-def]
    """Importe tools/anonymize_fixtures.py sans laisser de cache dans tools/."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("anonymize_fixtures",
                                                  ROOT / "tools" / "anonymize_fixtures.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    previous, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


def load(name: str) -> dict:  # type: ignore[type-arg]
    return json.loads((files("smartview.demo_data") / name).read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", FIXTURES)
def test_identifiers_are_anonymized(name: str) -> None:
    data = load(name)
    if "serial_number" in data:
        assert data["serial_number"].startswith("ANON"), "numéro de série réel"
    if "wwn" in data:
        assert data["wwn"]["id"] == 1, "identifiant WWN réel"
    if "logical_unit_id" in data:
        assert int(data["logical_unit_id"], 16) & ((1 << 36) - 1) == 1, "identifiant d'unité réel"


def test_anonymizer_is_idempotent_and_finds_nothing_left(tmp_path: Path) -> None:
    anonymize_fixtures = load_tool()
    for name in FIXTURES:
        assert anonymize_fixtures.anonymize(load(name)) is False, name


def test_anonymizer_replaces_real_looking_identifiers() -> None:
    anonymize_fixtures = load_tool()
    data = {"device": {"protocol": "ATA"}, "serial_number": "1234REAL5678",
            "wwn": {"naa": 5, "oui": 6980, "id": 123456789},
            "logical_unit_id": "0x5001b440075bcd15"}
    assert anonymize_fixtures.anonymize(data) is True
    assert data["serial_number"] == "ANON00000001"
    assert data["wwn"] == {"naa": 5, "oui": 6980, "id": 1}  # fabricant conservé
    assert data["logical_unit_id"] == "0x5001b44000000001"  # NAA + OUI conservés
