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


def test_light_theme_has_reinforced_contrast() -> None:
    # Demande utilisateur : plus de contraste en mode clair.
    bg = LIGHT.background
    assert contrast_ratio(LIGHT.text, bg) >= 13
    assert contrast_ratio(LIGHT.muted, bg) >= 7
    for color in [*LIGHT.status_text.values(), *LIGHT.temperature_text.values()]:
        assert contrast_ratio(color, bg) >= 6, color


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


# --- Modes : automatique / clair / sombre ------------------------------------------------

def test_forced_modes(qapp: QApplication) -> None:
    theme.set_mode(qapp, "dark")
    assert theme.mode() == "dark" and theme.current() is DARK
    theme.set_mode(qapp, "light")
    assert theme.current() is LIGHT
    with pytest.raises(ValueError):
        theme.set_mode(qapp, "violet")


def test_forced_mode_ignores_system_changes(qapp: QApplication, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(theme, "_system_palette_is_dark", False)  # système en clair
    theme.set_mode(qapp, "dark")
    theme._on_system_scheme_changed(qapp)  # le système notifie un changement
    assert theme.current() is DARK  # le choix forcé est conservé


def test_back_to_automatic_uses_the_system_palette_not_ours(
        qapp: QApplication, monkeypatch: pytest.MonkeyPatch) -> None:
    # Système sombre mémorisé au démarrage ; la palette courante (la nôtre) est claire.
    monkeypatch.setattr(theme, "_system_palette_is_dark", True)
    monkeypatch.setattr(theme.QGuiApplication.styleHints(), "colorScheme",
                        lambda: theme.Qt.ColorScheme.Unknown, raising=False)
    theme.set_mode(qapp, "light")
    theme.set_mode(qapp, "system")
    assert theme.current() is DARK


def test_automatic_mode_follows_system_changes(qapp: QApplication,
                                               monkeypatch: pytest.MonkeyPatch) -> None:
    theme.set_mode(qapp, "system")
    monkeypatch.setattr(theme, "system_theme", lambda _app: DARK)
    theme._on_system_scheme_changed(qapp)
    assert theme.current() is DARK



def test_relief_and_hollow_edges_are_visible_enough() -> None:
    # Demande utilisateur : délimitations « creusé » / « montant » un peu plus contrastées.
    assert contrast_ratio(LIGHT.dark_shadow, LIGHT.background) >= 2.0
    assert contrast_ratio(DARK.light_shadow, DARK.background) >= 1.35
    assert contrast_ratio(DARK.dark_shadow, DARK.background) >= 1.3
    assert theme.SHADOW_OFFSET == 6


# --- Relief du thème sombre (faces bombées) -------------------------------------------------

def test_dark_faces_are_convex_and_light_faces_flat() -> None:
    assert DARK.face_gradient > 0 and LIGHT.face_gradient == 0
    raised = surface_image(QSize(240, 140), 16, False, DARK, 1.0)
    top_left, bottom_right = raised.pixelColor(24, 24), raised.pixelColor(215, 115)
    assert top_left.lightness() > bottom_right.lightness()  # bombé
    hollow = surface_image(QSize(240, 140), 16, True, DARK, 1.0)
    # En creux : sombre en haut à gauche, clair en bas à droite (au centre des bords).
    assert hollow.pixelColor(60, 40).lightness() < hollow.pixelColor(180, 100).lightness()
    flat = surface_image(QSize(240, 140), 16, False, LIGHT, 1.0)
    assert flat.pixelColor(40, 40).name() == flat.pixelColor(200, 100).name() == LIGHT.background


def test_text_stays_readable_on_the_lightest_part_of_dark_faces() -> None:
    lightest = QColor(DARK.background).lighter(100 + DARK.face_gradient).name()
    for color in [DARK.text, DARK.muted, *DARK.status_text.values(),
                  *DARK.temperature_text.values()]:
        assert contrast_ratio(color, lightest) >= 4.5, color


def test_dark_shadows_give_visible_relief() -> None:
    assert contrast_ratio(DARK.light_shadow, DARK.background) >= 1.6
    assert contrast_ratio(DARK.dark_shadow, DARK.background) >= 1.4
