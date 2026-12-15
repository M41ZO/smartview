from __future__ import annotations

import pytest

from smartview.core.models import (
    Disk,
    DriveKind,
    HealthAssessment,
    HealthStatus,
    SmartReport,
    TemperatureAssessment,
    TemperatureLevel,
)
from smartview.core.temperature import assess_temperature
from smartview.ui.widgets import (
    NO_VALUE,
    STATUS_STYLES,
    HealthIndicator,
    TemperatureDisplay,
    format_capacity,
    format_count,
    format_temperature,
    status_icon,
)

pytestmark = pytest.mark.usefixtures("qapp")


# --- Mise en forme ------------------------------------------------------------

@pytest.mark.parametrize("size, text", [
    (256_060_514_304, "256,1 Go"),
    (4_000_787_030_016, "4,0 To"),
    (500_000_000, "500,0 Mo"),
    (512, "512 o"),
    (None, NO_VALUE),
    (0, NO_VALUE),
])
def test_format_capacity(size: int | None, text: str) -> None:
    assert format_capacity(size) == text


def test_format_count_groups_thousands() -> None:
    assert format_count(7371, "h") == "7 371 h"
    assert format_count(9227) == "9 227"
    assert format_count(0) == "0"
    assert format_count(None) == NO_VALUE


def test_format_temperature() -> None:
    assert format_temperature(27) == "27 °C"
    assert format_temperature(None) == NO_VALUE


# --- Indicateur d'état ----------------------------------------------------------

def test_status_styles_cover_every_status() -> None:
    assert set(STATUS_STYLES) == set(HealthStatus)
    assert [STATUS_STYLES[s].label for s in HealthStatus] == \
        ["Bon", "Attention", "Mauvais", "Inconnu"]


def test_health_indicator_without_data() -> None:
    widget = HealthIndicator()
    assert widget.value_label.text() == NO_VALUE
    assert widget.detail_label.isHidden()
    assert widget.status is HealthStatus.UNKNOWN


def test_health_indicator_good() -> None:
    widget = HealthIndicator()
    widget.set_assessment(HealthAssessment(HealthStatus.GOOD))
    assert widget.value_label.text() == "Bon"
    assert STATUS_STYLES[HealthStatus.GOOD].background in widget.styleSheet()
    assert widget.detail_label.isHidden()
    assert widget.toolTip() == ""


def test_health_indicator_shows_reasons() -> None:
    widget = HealthIndicator()
    widget.set_assessment(HealthAssessment(HealthStatus.CAUTION, ("secteurs réalloués : 8",)))
    assert widget.value_label.text() == "Attention"
    assert widget.detail_label.text() == "Secteurs réalloués : 8"
    assert not widget.detail_label.isHidden()
    assert STATUS_STYLES[HealthStatus.CAUTION].background in widget.styleSheet()


def test_health_indicator_truncates_long_reason_lists() -> None:
    reasons = tuple(f"raison {i}" for i in range(5))
    widget = HealthIndicator()
    widget.set_assessment(HealthAssessment(HealthStatus.BAD, reasons))
    lines = widget.detail_label.text().splitlines()
    assert lines == ["Raison 0", "Raison 1", "Raison 2", "… et 2 autre(s)"]
    assert widget.toolTip().splitlines() == list(reasons)  # liste complète en infobulle


def test_health_indicator_can_go_back_to_good() -> None:
    widget = HealthIndicator()
    widget.set_assessment(HealthAssessment(HealthStatus.BAD, ("x",)))
    widget.set_assessment(HealthAssessment(HealthStatus.GOOD))
    assert widget.value_label.text() == "Bon"
    assert widget.detail_label.isHidden()
    assert STATUS_STYLES[HealthStatus.BAD].background not in widget.styleSheet()


# --- Température et pastille ------------------------------------------------------

def temp(kind: DriveKind, celsius: int | None) -> TemperatureAssessment:
    report = SmartReport(disk=Disk("/dev/sda", "sat"), kind=kind, temperature_c=celsius)
    return assess_temperature(report)


def test_temperature_display_without_data() -> None:
    widget = TemperatureDisplay()
    assert widget.value_label.text() == NO_VALUE
    assert widget.level is TemperatureLevel.UNKNOWN
    assert widget.styleSheet() == "" and widget.toolTip() == ""


def test_temperature_normal_keeps_theme_background() -> None:
    widget = TemperatureDisplay()
    widget.set_assessment(temp(DriveKind.SSD, 27))
    assert widget.value_label.text() == format_temperature(27)
    assert widget.level is TemperatureLevel.NORMAL
    assert widget.styleSheet() == ""
    assert widget.detail_label.isHidden()
    assert widget.accessibleName() == f"Température : {format_temperature(27)}, normale"


@pytest.mark.parametrize("kind, celsius, level, label, status", [
    (DriveKind.SSD, 65, TemperatureLevel.WARM, "Chaude", HealthStatus.CAUTION),
    (DriveKind.SSD, 72, TemperatureLevel.HOT, "Trop chaude", HealthStatus.BAD),
    (DriveKind.HDD, 50, TemperatureLevel.WARM, "Chaude", HealthStatus.CAUTION),
    (DriveKind.HDD, 55, TemperatureLevel.HOT, "Trop chaude", HealthStatus.BAD),
])
def test_temperature_alert_colors_and_label(kind: DriveKind, celsius: int,
                                            level: TemperatureLevel, label: str,
                                            status: HealthStatus) -> None:
    widget = TemperatureDisplay()
    widget.set_assessment(temp(kind, celsius))
    assert widget.level is level
    assert widget.detail_label.text() == label and not widget.detail_label.isHidden()
    assert STATUS_STYLES[status].background in widget.styleSheet()
    assert widget.accessibleName().endswith(label.lower())


def test_temperature_back_to_normal_clears_color() -> None:
    widget = TemperatureDisplay()
    widget.set_assessment(temp(DriveKind.SSD, 72))
    widget.set_assessment(temp(DriveKind.SSD, 40))
    assert widget.styleSheet() == "" and widget.detail_label.isHidden()


def test_temperature_tooltip_lists_readable_ranges() -> None:
    widget = TemperatureDisplay()
    widget.set_assessment(temp(DriveKind.HDD, 30))
    assert widget.toolTip().splitlines() == [
        "Seuils pour un disque dur :",
        "• Normale : moins de 45 °C",
        "• Chaude : de 45 à 54 °C",
        "• Trop chaude : 55 °C et plus",
        "Indication seulement : la température ne change pas l'état de santé.",
    ]


def test_status_icon_has_status_color() -> None:
    image = status_icon(HealthStatus.BAD, 14).pixmap(14, 14).toImage()
    assert image.pixelColor(7, 7).name() == STATUS_STYLES[HealthStatus.BAD].background
    assert image.pixelColor(0, 0).alpha() == 0  # coin transparent


def test_sentence_keeps_command_names_lowercase() -> None:
    from smartview.ui.widgets import sentence

    assert sentence("secteurs réalloués : 8") == "Secteurs réalloués : 8"
    assert sentence("smartctl signale un disque en échec") == "smartctl signale un disque en échec"
    assert sentence("") == ""
