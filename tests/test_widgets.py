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
from smartview.ui.theme import LIGHT
from smartview.ui.widgets import (
    TEMPERATURE_DOTS,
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
    assert widget.dot.isHidden() and widget.value_color() is None  # couleur secondaire


def test_health_indicator_good() -> None:
    widget = HealthIndicator()
    widget.set_assessment(HealthAssessment(HealthStatus.GOOD))
    assert widget.value_label.text() == "Bon"
    # Carte neutre : pastille de la couleur d'état, texte coloré lisible.
    assert widget.styleSheet() == ""
    assert widget.dot.color == STATUS_STYLES[HealthStatus.GOOD].background
    assert widget.value_color() == LIGHT.status_text[HealthStatus.GOOD]
    assert widget.detail_label.isHidden()
    assert widget.toolTip() == ""


def test_health_indicator_shows_reasons() -> None:
    widget = HealthIndicator()
    widget.set_assessment(HealthAssessment(HealthStatus.CAUTION, ("secteurs réalloués : 8",)))
    assert widget.value_label.text() == "Attention"
    assert widget.detail_label.text() == "Secteurs réalloués : 8"
    assert not widget.detail_label.isHidden()
    assert widget.dot.color == STATUS_STYLES[HealthStatus.CAUTION].background
    assert widget.value_color() == LIGHT.status_text[HealthStatus.CAUTION]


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
    assert widget.value_color() == LIGHT.status_text[HealthStatus.GOOD]


# --- Température et pastille ------------------------------------------------------

def temp(kind: DriveKind, celsius: int | None) -> TemperatureAssessment:
    report = SmartReport(disk=Disk("/dev/sda", "sat"), kind=kind, temperature_c=celsius)
    return assess_temperature(report)


def test_temperature_display_without_data() -> None:
    widget = TemperatureDisplay()
    assert widget.value_label.text() == NO_VALUE
    assert widget.level is TemperatureLevel.UNKNOWN
    assert widget.toolTip() == "" and widget.value_color() is None
    assert widget.dot.isHidden() and widget.detail_label.isHidden()


def test_temperature_normal_is_green() -> None:
    widget = TemperatureDisplay()
    widget.set_assessment(temp(DriveKind.SSD, 27))
    assert widget.value_label.text() == format_temperature(27)
    assert widget.level is TemperatureLevel.NORMAL
    assert widget.value_color() == LIGHT.temperature_text[TemperatureLevel.NORMAL]
    assert widget.detail_label.text() == "Normale" and not widget.detail_label.isHidden()
    assert widget.dot.color == TEMPERATURE_DOTS[TemperatureLevel.NORMAL]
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
    assert widget.dot.color == STATUS_STYLES[status].background
    assert widget.value_color() == LIGHT.temperature_text[level]
    assert widget.accessibleName().endswith(label.lower())


def test_temperature_back_to_normal_turns_green() -> None:
    widget = TemperatureDisplay()
    widget.set_assessment(temp(DriveKind.SSD, 72))
    widget.set_assessment(temp(DriveKind.SSD, 40))
    assert widget.value_color() == LIGHT.temperature_text[TemperatureLevel.NORMAL]
    assert widget.detail_label.text() == "Normale"


def test_colors_follow_theme_change(qapp) -> None:  # type: ignore[no-untyped-def]
    from smartview.ui import theme

    health, temperature = HealthIndicator(), TemperatureDisplay()
    health.set_assessment(HealthAssessment(HealthStatus.BAD, ("x",)))
    temperature.set_assessment(temp(DriveKind.SSD, 65))
    try:
        theme.apply(qapp, theme.DARK)
        assert health.value_color() == theme.DARK.status_text[HealthStatus.BAD]
        assert temperature.value_color() == theme.DARK.temperature_text[TemperatureLevel.WARM]
    finally:
        theme.apply(qapp, theme.LIGHT)
    assert health.value_color() == LIGHT.status_text[HealthStatus.BAD]


def test_message_bar_uses_status_dot() -> None:
    from smartview.core.models import SmartError, SmartErrorKind
    from smartview.ui.widgets import MessageBar

    bar = MessageBar()
    assert bar.isHidden()
    bar.show_error(SmartError(SmartErrorKind.TIMEOUT, "détail"))
    assert not bar.isHidden() and bar.inset
    assert bar.dot.color == STATUS_STYLES[HealthStatus.BAD].background
    assert bar.toolTip() == "détail"
    bar.clear()
    assert bar.isHidden()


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


def _closest_distance(image, target: str) -> float:  # type: ignore[no-untyped-def]
    from PySide6.QtGui import QColor

    t = QColor(target)
    best = 1e9
    for x in range(image.width()):
        for y in range(image.height()):
            c = image.pixelColor(x, y)
            best = min(best, ((c.red() - t.red()) ** 2 + (c.green() - t.green()) ** 2
                              + (c.blue() - t.blue()) ** 2) ** 0.5)
    return best


def test_colored_value_is_drawn_in_full_color_not_faded() -> None:
    # Régression : le texte coloré était dessiné à 50 % (rôle PlaceholderText).
    widget = HealthIndicator()
    widget.set_assessment(None)  # passe d'abord par la couleur secondaire
    widget.set_assessment(HealthAssessment(HealthStatus.GOOD))
    widget.resize(260, 160)
    widget.show()
    image = widget.value_label.grab().toImage()
    assert _closest_distance(image, LIGHT.status_text[HealthStatus.GOOD]) < 25


# --- Titre de l'application ------------------------------------------------------

def test_title_uses_preferred_family_when_available(monkeypatch: pytest.MonkeyPatch) -> None:
    from PySide6.QtGui import QFont

    from smartview.ui import widgets

    monkeypatch.setattr(widgets, "TITLE_FONT_FAMILIES", ("Police Titre", "Autre"))
    monkeypatch.setattr(widgets.QFontDatabase, "families",
                        staticmethod(lambda *a: ["DejaVu Sans", "Autre", "Police Titre"]))
    font = widgets.title_font(QFont())
    assert font.family() == "Police Titre"  # ordre de préférence respecté


def test_title_falls_back_to_bold_default_font(monkeypatch: pytest.MonkeyPatch) -> None:
    from PySide6.QtGui import QFont

    from smartview.ui import widgets

    monkeypatch.setattr(widgets.QFontDatabase, "families", staticmethod(lambda *a: ["DejaVu Sans"]))
    base = QFont("DejaVu Sans")
    font = widgets.title_font(base)
    assert font.family() == base.family() and font.bold()


def test_title_sits_at_the_right_of_the_top_bar() -> None:
    from smartview.ui.main_window import MainWindow
    from smartview.ui.smart_service import SmartService

    from .qt_helpers import PendingRunner

    window = MainWindow(SmartService(PendingRunner(), None, "/usr/sbin/smartctl"))
    window.resize(1000, 700)
    window.show()
    title = window.title
    assert title.text() == "SmartView"
    right_edge = title.mapTo(window, title.rect().topRight()).x()
    assert right_edge > window.width() - 40
    assert title.mapTo(window, title.rect().topLeft()).x() > window.auto_box.geometry().right()
    window.close()


def test_font_files_only_in_package_and_with_ofl_license() -> None:
    # Toute police du dépôt (suivie ou non) doit être dans smartview/fonts/,
    # accompagnée de sa licence SIL OFL.
    from pathlib import Path

    import subprocess

    root = Path(__file__).resolve().parent.parent
    # Fichiers du projet selon git (suivis, ou nouveaux et non ignorés) : les
    # artefacts de construction (build/, debian/smartview/…) ne comptent pas.
    result = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard"],
                            cwd=root, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        pytest.skip("pas un dépôt git (copie des fichiers sans .git)")
    listed = result.stdout.split()
    fonts = [root / f for f in listed if f.lower().endswith((".ttf", ".otf", ".woff", ".woff2"))]
    assert fonts, "la police du titre devrait être livrée"
    for font in fonts:
        assert font.parent == root / "smartview" / "fonts", font
        assert "SIL Open Font License" in (font.parent / "OFL.txt").read_text()


def test_bundled_title_font_is_loaded() -> None:
    from smartview.ui import theme
    from smartview.ui.widgets import AppTitle

    assert theme.load_bundled_fonts() == ["UnifrakturMaguntia"]
    assert theme.load_bundled_fonts() == ["UnifrakturMaguntia"]  # pas de double chargement
    title = AppTitle()
    assert title.font().family() == "UnifrakturMaguntia" and not title.font().bold()
    assert title.text() == "SmartView"  # V majuscule