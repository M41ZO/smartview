"""Thème néomorphique : contrastes, palette, surfaces."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QSize
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

from smartview.core.models import HealthStatus, TemperatureLevel
from smartview.ui import theme
from smartview.ui.theme import DARK, LIGHT, NeuSurface, Theme, contrast_ratio, surface_image

pytestmark = pytest.mark.usefixtures("qapp")


def test_contrast_ratio_reference_values() -> None:
    assert contrast_ratio("#000000", "#ffffff") == pytest.approx(21.0)
    assert contrast_ratio("#777777", "#777777") == pytest.approx(1.0)


@pytest.mark.parametrize("t", [LIGHT, DARK], ids=["clair", "sombre"])
def test_text_colors_are_readable(t: Theme) -> None:
    # WCAG AA pour du texte normal : 4.5:1 minimum sur le fond.
    colors = {"texte": t.text, "secondaire": t.muted,
              **{f"état {s.value}": c for s, c in t.status_text.items()},
              **{f"température {lv.value}": c for lv, c in t.temperature_text.items()}}
    for name, color in colors.items():
        assert contrast_ratio(color, t.background) >= 4.5, name


@pytest.mark.parametrize("t", [LIGHT, DARK], ids=["clair", "sombre"])
def test_every_status_and_level_has_a_color(t: Theme) -> None:
    assert set(t.status_text) == set(HealthStatus)
    assert set(t.temperature_text) == set(TemperatureLevel)


def test_temperature_normal_is_green_and_distinct_from_good() -> None:
    for t in (LIGHT, DARK):
        normal = QColor(t.temperature_text[TemperatureLevel.NORMAL])
        assert normal.greenF() > normal.redF() and normal.greenF() > normal.blueF()
        assert t.temperature_text[TemperatureLevel.NORMAL] != t.status_text[HealthStatus.GOOD]


def test_apply_sets_palette_and_notifies(qapp: QApplication) -> None:
    calls: list[int] = []
    theme.notifier().changed.connect(lambda: calls.append(1))
    try:
        theme.apply(qapp, DARK)
        assert theme.current() is DARK
        assert qapp.palette().color(QPalette.ColorRole.Window).name() == DARK.background
        assert DARK.accent in qapp.styleSheet()
        assert calls == [1]
    finally:
        theme.apply(qapp, LIGHT)


def test_surface_is_cached_and_has_soft_shadows() -> None:
    image = surface_image(QSize(200, 120), 16, False, LIGHT, 1.0)
    assert surface_image(QSize(200, 120), 16, False, LIGHT, 1.0) is image  # cache
    face = image.pixelColor(100, 60)
    assert face.name() == LIGHT.background and face.alpha() == 255
    # Relief : ombre claire en haut à gauche, sombre en bas à droite, hors de la face.
    top_left, bottom_right = image.pixelColor(6, 6), image.pixelColor(193, 113)
    assert top_left.alpha() > 0 and bottom_right.alpha() > 0
    assert top_left.lightness() > bottom_right.lightness()


def test_inset_surface_is_darker_near_top_left_inner_edge() -> None:
    image = surface_image(QSize(200, 120), 16, True, LIGHT, 1.0)
    inner_top_left = image.pixelColor(14, 40)
    center = image.pixelColor(100, 60)
    assert inner_top_left.lightness() < center.lightness()
    assert image.pixelColor(2, 2).alpha() == 0  # rien hors de la face


def test_neu_surface_widget_paints_and_toggles() -> None:
    surface = NeuSurface()
    surface.resize(200, 100)
    surface.show()
    raised = surface.grab().toImage()
    surface.set_inset(True)
    inset = surface.grab().toImage()
    assert surface.inset
    assert raised != inset
