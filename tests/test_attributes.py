"""Noms français et explications des attributs (core)."""

from __future__ import annotations

import json

import pytest

from smartview.core.attributes import (
    ATA_ATTRIBUTES,
    NVME_ATTRIBUTES,
    VENDOR_DESCRIPTION,
    attribute_label,
    describe_attribute,
)
from smartview.core.health import assess
from smartview.core.models import NVME_FIELDS, Disk, SmartAttribute
from smartview.core.smartctl import parse_report

from .conftest import fixture_text


def real_attributes(name: str = "sata.json") -> tuple[SmartAttribute, ...]:
    text = fixture_text(name)
    report = parse_report(Disk("/dev/sda", "sat"), text, json.loads(text)["smartctl"]["exit_status"])
    return report.attributes


def test_every_real_sandisk_attribute_is_translated() -> None:
    # Seul l'attribut que smartctl lui-même ne sait pas nommer reste tel quel.
    untranslated = [a.name for a in real_attributes()
                    if describe_attribute(a).description == VENDOR_DESCRIPTION]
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
    info = describe_attribute(SmartAttribute(243, "Unknown_Marvell_Attr", 100, 100, None, 0, "0"))
    assert info.label == "Unknown Marvell Attr"
    assert info.description == VENDOR_DESCRIPTION


def test_every_nvme_field_is_translated() -> None:
    assert {label for _, label in NVME_FIELDS} == set(NVME_ATTRIBUTES)
    nvme = SmartAttribute(5, "Percentage Used", None, None, None, 3, "3")
    assert attribute_label(nvme) == "Usure (%)"


@pytest.mark.parametrize("info", [*ATA_ATTRIBUTES.values(), *NVME_ATTRIBUTES.values()])
def test_descriptions_are_complete_sentences(info) -> None:  # type: ignore[no-untyped-def]
    assert info.label and info.label[0].isupper()
    assert info.description.endswith(".") and len(info.description) > 20


def test_command_timeout_description_explains_exclusion() -> None:
    assert "ne l'utilise pas" in ATA_ATTRIBUTES["Command_Timeout"].description


def test_health_reasons_use_french_names() -> None:
    reasons = assess(parse_report(Disk("/dev/sda", "sat"), fixture_text("sata_failing.json"), 24)).reasons
    assert any("attribut pre-fail 5 (Secteurs réalloués) au seuil" in r for r in reasons)
