"""Noms français des attributs (core)."""

from __future__ import annotations

import pytest

from smartview.core.attributes import ATA_LABELS, NVME_LABELS, attribute_label
from smartview.core.health import assess
from smartview.core.models import NVME_FIELDS, Disk, SmartAttribute
from smartview.core.smartctl import parse_report

from .conftest import fixture_text


def test_every_real_sandisk_attribute_is_translated() -> None:
    # Seul l'attribut que smartctl lui-même ne sait pas nommer reste tel quel.
    report = parse_report(Disk("/dev/sda", "sat"), fixture_text("sata.json"))
    untranslated = [a.name for a in report.attributes
                    if a.name not in ATA_LABELS]
    assert untranslated == ["Unknown_Marvell_Attr"]


@pytest.mark.parametrize("name, label", [
    ("Reallocated_Sector_Ct", "Secteurs réalloués"),
    ("Power_On_Hours", "Heures de fonctionnement"),
    ("SATA_CRC_Error", "Erreurs de transmission (CRC)"),
    ("UDMA_CRC_Error_Count", "Erreurs de transmission (CRC)"),
    ("Lifetime_Remaining%", "Durée de vie restante"),
    ("Command_Timeout", "Commandes expirées"),
])
def test_translation_is_by_smartctl_name(name: str, label: str) -> None:
    # Même nom, ID différent : même traduction (la signification suit le nom).
    for attr_id in (5, 199, 250):
        assert attribute_label(SmartAttribute(attr_id, name, 100, 100, 0, 0, "0")) == label


def test_unknown_name_is_made_readable() -> None:
    attr = SmartAttribute(243, "Unknown_Marvell_Attr", 100, 100, None, 0, "0")
    assert attribute_label(attr) == "Unknown Marvell Attr"


def test_every_nvme_field_is_translated() -> None:
    assert {label for _, label in NVME_FIELDS} == set(NVME_LABELS)
    nvme = SmartAttribute(5, "Percentage Used", None, None, None, 3, "3")
    assert attribute_label(nvme) == "Usure (%)"


@pytest.mark.parametrize("label", [*ATA_LABELS.values(), *NVME_LABELS.values()])
def test_labels_are_capitalised(label: str) -> None:
    assert label and label[0].isupper()


def test_health_reasons_use_french_names() -> None:
    report = parse_report(Disk("/dev/sda", "sat"), fixture_text("sata_failing.json"), 24)
    assert any("attribut pre-fail 5 (Secteurs réalloués) au seuil" in r
               for r in assess(report).reasons)
