"""Fabrique les fixtures de cas limites à partir des vraies sorties de smartctl.

Chaque cas part d'un fichier réel de smartview/demo_data/ et ne modifie que
les champs nécessaires. À relancer si les fichiers réels sont remplacés :

    python -I tools/derive_fixtures.py
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any, Callable

DATA = Path(__file__).resolve().parent.parent / "smartview" / "demo_data"


def load(name: str) -> dict[str, Any]:
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def save(name: str, data: dict[str, Any]) -> None:
    (DATA / name).write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n",
                             encoding="utf-8")
    print(f"écrit : {name}")


def attribute(data: dict[str, Any], attr_id: int) -> dict[str, Any]:
    for row in data["ata_smart_attributes"]["table"]:
        if row["id"] == attr_id:
            return row
    raise KeyError(attr_id)


def sata_failing(src: dict[str, Any]) -> dict[str, Any]:
    """Disque en échec : statut global FAILED, attribut 5 sous son seuil maintenant."""
    data = copy.deepcopy(src)
    data["smart_status"] = {"passed": False}
    row = attribute(data, 5)
    row.update(value=3, worst=3, when_failed="now")
    row["raw"] = {"value": 1872, "string": "1872"}
    # bit 3 (DISK FAILING) + bit 4 (pre-fail <= seuil)
    data["smartctl"]["exit_status"] = 0b0001_1000
    return data


def sata_reallocated(src: dict[str, Any]) -> dict[str, Any]:
    """Disque sain mais avec des secteurs réalloués (attribut 5 brut > 0)."""
    data = copy.deepcopy(src)
    attribute(data, 5)["raw"] = {"value": 8, "string": "8"}
    return data


def sata_no_smart(src: dict[str, Any]) -> dict[str, Any]:
    """Disque sans SMART : identité présente, aucune section SMART."""
    data = copy.deepcopy(src)
    data["smart_support"] = {"available": False}
    for key in ("smart_status", "ata_smart_data", "ata_sct_capabilities",
                "ata_smart_attributes", "power_on_time", "power_cycle_count",
                "temperature", "ata_smart_error_log", "ata_smart_self_test_log",
                "ata_smart_selective_self_test_log"):
        data.pop(key, None)
    data["smartctl"]["messages"] = [{
        "string": "A mandatory SMART command failed: exiting. "
                  "To continue, add one or more '-T permissive' options.",
        "severity": "error",
    }]
    data["smartctl"]["exit_status"] = 0b0000_0100  # bit 2
    return data


def sata_hot(src: dict[str, Any]) -> dict[str, Any]:
    """Disque sain mais trop chaud (72 °C) : température seule, état de santé inchangé."""
    data = copy.deepcopy(src)
    data["temperature"] = {"current": 72}
    row = attribute(data, 194)
    # Brut 194 sur ce SSD : octets 0, 1, 2 = actuel, min, max (27, 4, 69 dans la sortie réelle).
    row.update(value=72, worst=72)
    row["raw"] = {"value": 72 | (4 << 8) | (72 << 16), "string": "72 (Min/Max 4/72)"}
    return data


def nvme_failing(src: dict[str, Any]) -> dict[str, Any]:
    """NVMe en échec : avertissement critique « fiabilité dégradée » (bit 2, 0x04)."""
    data = copy.deepcopy(src)
    data["nvme_smart_health_information_log"]["critical_warning"] = 0x04
    data["smart_status"] = {"passed": False, "nvme": {"value": 0x04}}
    data["smartctl"]["exit_status"] = 0b0000_1000  # bit 3 : disque en échec
    return data


def nvme_worn(src: dict[str, Any]) -> dict[str, Any]:
    """NVMe usé : 95 % de la durée de vie nominale, erreurs média enregistrées."""
    data = copy.deepcopy(src)
    log = data["nvme_smart_health_information_log"]
    log.update(percentage_used=95, media_errors=2, num_err_log_entries=2)
    data["smartctl"]["exit_status"] = 0b0100_0000  # bit 6 : journal d'erreurs non vide
    return data


CASES: dict[str, tuple[str, Callable[[dict[str, Any]], dict[str, Any]]]] = {
    "sata_failing.json": ("sata.json", sata_failing),
    "sata_reallocated.json": ("sata.json", sata_reallocated),
    "sata_no_smart.json": ("sata.json", sata_no_smart),
    "sata_hot.json": ("sata.json", sata_hot),
    "nvme_failing.json": ("nvme.json", nvme_failing),
    "nvme_worn.json": ("nvme.json", nvme_worn),
}


def main() -> None:
    for target, (source, derive) in CASES.items():
        save(target, derive(load(source)))


if __name__ == "__main__":
    main()
