"""Anonymise les identifiants uniques des sorties réelles de smartctl.

Remplacés : numéro de série, identifiant WWN (partie « id » ; le code
fabricant « oui » est public et conservé) et identifiant d'unité logique
SCSI (recalculé à partir du WWN fictif). Les données SMART ne changent pas.

Idempotent : à relancer après l'ajout d'une nouvelle sortie réelle, puis
relancer tools/derive_fixtures.py.

    python -I tools/anonymize_fixtures.py
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

DATA = Path(__file__).resolve().parent.parent / "smartview" / "demo_data"

SERIAL_PREFIX = "ANON"
FAKE_WWN_ID = 1


def fake_serial(data: dict[str, Any]) -> str:
    """Numéro fictif stable par type de disque (même valeur pour un même modèle)."""
    protocol = data.get("device", {}).get("protocol", "")
    number = {"ATA": 1, "SCSI": 1, "NVMe": 2}.get(protocol, 9)
    return f"{SERIAL_PREFIX}{number:08d}"


def anonymize(data: dict[str, Any]) -> bool:
    """Anonymise en place ; renvoie True si quelque chose a changé."""
    before = json.dumps(data, sort_keys=True)
    if "serial_number" in data:
        data["serial_number"] = fake_serial(data)
    if isinstance(data.get("wwn"), dict):
        data["wwn"]["id"] = FAKE_WWN_ID
    if "logical_unit_id" in data:
        # Forme NAA 5 : naa (4 bits) + oui (24 bits) + id (36 bits), en hexadécimal.
        lun = int(data["logical_unit_id"], 16)
        naa_oui = lun >> 36
        data["logical_unit_id"] = f"0x{(naa_oui << 36) | FAKE_WWN_ID:016x}"
    return json.dumps(data, sort_keys=True) != before


def main() -> None:
    for path in sorted(DATA.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        if anonymize(data):
            path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            print(f"anonymisé : {path.name}")


if __name__ == "__main__":
    main()
