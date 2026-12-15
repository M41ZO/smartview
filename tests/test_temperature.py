"""Niveau de température (core) : seuils par type de disque, sans effet sur la santé."""

from __future__ import annotations

from dataclasses import replace

import pytest

from smartview.core.health import assess
from smartview.core.models import Disk, DriveKind, SmartReport, TemperatureLevel
from smartview.core.temperature import (
    HDD_THRESHOLDS,
    SSD_THRESHOLDS,
    TEMPERATURE_THRESHOLDS,
    assess_temperature,
    temperature_ranges,
)

N, W, H, U = (TemperatureLevel.NORMAL, TemperatureLevel.WARM, TemperatureLevel.HOT,
              TemperatureLevel.UNKNOWN)


def report(kind: DriveKind, celsius: int | None) -> SmartReport:
    return SmartReport(disk=Disk("/dev/sda", "sat"), kind=kind, temperature_c=celsius,
                       smart_available=True, smart_enabled=True, smart_passed=True)


def test_validated_thresholds() -> None:
    assert (HDD_THRESHOLDS.warm, HDD_THRESHOLDS.hot) == (45, 55)
    assert (SSD_THRESHOLDS.warm, SSD_THRESHOLDS.hot) == (60, 70)


def test_every_drive_kind_has_thresholds() -> None:
    assert set(TEMPERATURE_THRESHOLDS) == set(DriveKind)
    assert TEMPERATURE_THRESHOLDS[DriveKind.UNKNOWN][1] == HDD_THRESHOLDS  # le plus prudent


@pytest.mark.parametrize("kind, celsius, level", [
    (DriveKind.HDD, 44, N), (DriveKind.HDD, 45, W), (DriveKind.HDD, 54, W), (DriveKind.HDD, 55, H),
    (DriveKind.SSD, 59, N), (DriveKind.SSD, 60, W), (DriveKind.SSD, 69, W), (DriveKind.SSD, 70, H),
    (DriveKind.NVME, 59, N), (DriveKind.NVME, 60, W), (DriveKind.NVME, 70, H),
    (DriveKind.UNKNOWN, 44, N), (DriveKind.UNKNOWN, 45, W), (DriveKind.UNKNOWN, 55, H),
    (DriveKind.SSD, -5, N),
    (DriveKind.HDD, None, U), (DriveKind.SSD, None, U),
])
def test_levels_at_boundaries(kind: DriveKind, celsius: int | None,
                              level: TemperatureLevel) -> None:
    result = assess_temperature(report(kind, celsius))
    assert result.level is level
    assert result.celsius == celsius


def test_profile_names() -> None:
    assert assess_temperature(report(DriveKind.HDD, 30)).profile == "disque dur"
    assert assess_temperature(report(DriveKind.NVME, 30)).profile == "SSD"


def test_readable_ranges() -> None:
    assert temperature_ranges(HDD_THRESHOLDS) == {
        N: "moins de 45 °C", W: "de 45 à 54 °C", H: "55 °C et plus"}
    assert temperature_ranges(SSD_THRESHOLDS) == {
        N: "moins de 60 °C", W: "de 60 à 69 °C", H: "70 °C et plus"}


@pytest.mark.parametrize("celsius", [None, 20, 65, 90])
def test_temperature_never_changes_health(celsius: int | None) -> None:
    base = report(DriveKind.SSD, 27)
    assert assess(replace(base, temperature_c=celsius)) == assess(base)


# --- Cas dérivé sata_hot.json -------------------------------------------------------------

def test_hot_fixture_is_too_hot_but_healthy() -> None:
    import json

    from smartview.core.health import assess
    from smartview.core.models import HealthStatus
    from smartview.core.smartctl import parse_report

    from .conftest import fixture_text

    text = fixture_text("sata_hot.json")
    hot = parse_report(Disk("/dev/sdg", "sat"), text, json.loads(text)["smartctl"]["exit_status"])
    assert hot.kind is DriveKind.SSD and hot.temperature_c == 72
    assert assess_temperature(hot).level is TemperatureLevel.HOT
    assert assess(hot).status is HealthStatus.GOOD
    t194 = next(a for a in hot.attributes if a.id == 194)
    assert t194.raw_value & 0xFF == 72 and t194.raw_string == "72 (Min/Max 4/72)"


def test_real_nvme_temperature_uses_ssd_thresholds() -> None:
    import json

    from smartview.core.smartctl import parse_report

    from .conftest import fixture_text

    text = fixture_text("nvme.json")
    report = parse_report(Disk("/dev/sdc", "scsi"), text, json.loads(text)["smartctl"]["exit_status"])
    result = assess_temperature(report)
    assert (result.celsius, result.profile) == (55, "SSD")
    assert result.level is TemperatureLevel.NORMAL  # moins de 60 °C
