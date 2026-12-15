"""Boutons néomorphiques : disques et barre du haut (rendu vérifié au pixel)."""

from __future__ import annotations

import pytest
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QHBoxLayout, QWidget

from smartview.core.models import HealthStatus
from smartview.ui.disk_tab import DiskButton
from smartview.ui.theme import LIGHT, SHADOW_MARGIN
from smartview.ui.widgets import NeuButton

pytestmark = pytest.mark.usefixtures("qapp")


_containers: list[QWidget] = []  # gardés en vie (détruits par le nettoyage de conftest)


def render(button: QWidget) -> QImage:
    """Rendu sur le fond du thème, comme dans la fenêtre."""
    container = QWidget()
    _containers.append(container)
    container.setAutoFillBackground(True)
    layout = QHBoxLayout(container)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(button)
    container.show()
    return container.grab().toImage()


def shadow_pixels(image: QImage) -> tuple[int, int]:
    """Luminosité près du coin haut-gauche et bas-droit, hors de la face."""
    offset = SHADOW_MARGIN // 2
    top_left = image.pixelColor(offset + 8, offset + 2).lightness()
    bottom_right = image.pixelColor(image.width() - offset - 8, image.height() - offset - 2)
    return top_left, bottom_right.lightness()


def test_disk_button_text_and_size() -> None:
    button = DiskButton("/dev/sda")
    button.update_state(HealthStatus.GOOD, 27, present=True, model="SanDisk")
    assert button.text().splitlines()[0].startswith("Bon")
    assert button.text().splitlines()[1] == "/dev/sda"
    hint = button.sizeHint()
    metrics = button.fontMetrics()
    assert hint.height() >= 2 * metrics.height() + 2 * SHADOW_MARGIN
    assert hint.width() > metrics.horizontalAdvance("/dev/sda") + 2 * SHADOW_MARGIN
    assert button.toolTip() == "SanDisk\n/dev/sda"


def test_disk_button_raised_then_inset_when_selected() -> None:
    button = DiskButton("/dev/sda")
    button.update_state(HealthStatus.GOOD, 27, present=True)
    light, dark = shadow_pixels(render(button))
    background = QImage(1, 1, QImage.Format.Format_ARGB32)
    background.fill(LIGHT.background)
    bg = background.pixelColor(0, 0).lightness()
    assert light > bg > dark  # relief : ombre claire en haut à gauche, sombre en bas à droite

    button.setChecked(True)
    light_checked, dark_checked = shadow_pixels(render(button))
    assert (light_checked, dark_checked) == (bg, bg)  # en creux : rien hors de la face


def test_absent_disk_button_is_flat_and_disabled() -> None:
    button = DiskButton("/dev/sdb")
    button.update_state(None, None, present=False)
    assert not button.isEnabled()
    assert "Absent du dernier scan" in button.toolTip()
    image = render(button)
    light, dark = shadow_pixels(image)
    assert light == dark  # plat : aucune ombre


def test_refresh_button_follows_its_action() -> None:
    from smartview.ui.main_window import MainWindow
    from smartview.ui.smart_service import SmartService

    from .qt_helpers import PendingRunner

    window = MainWindow(SmartService(PendingRunner(), None, "/usr/sbin/smartctl"))
    window.show()
    assert window.refresh_button.defaultAction() is window.refresh_action
    assert window.refresh_action in window.actions()  # raccourci F5 dans toute la fenêtre
    assert window.refresh_button.text() == "Rafraîchir"
    window.refresh_button.click()
    assert window.service.busy
    assert not window.refresh_button.isEnabled()  # grisé pendant la lecture
    window.close()


def test_neu_button_focus_ring_uses_accent(monkeypatch: pytest.MonkeyPatch) -> None:
    from PySide6.QtGui import QColor

    button = NeuButton()
    button.setText("Rafraîchir")
    plain = render(button)
    monkeypatch.setattr(button, "hasFocus", lambda: True)  # focus clavier simulé
    focused = render(button)
    accent = QColor(LIGHT.accent)
    y = focused.height() // 2
    x = SHADOW_MARGIN + 1  # bord gauche de la face, là où passe l'anneau
    ring = [focused.pixelColor(x + dx, y) for dx in range(3)]
    assert any(abs(c.blue() - accent.blue()) < 40 and c.blue() > c.red() + 40 for c in ring)
    assert plain.pixelColor(x, y) != focused.pixelColor(x, y)
