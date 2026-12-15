"""Boutons néomorphiques : disques et barre du haut (rendu vérifié au pixel)."""

from __future__ import annotations

import pytest
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication, QHBoxLayout, QWidget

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
    button.update_state(HealthStatus.GOOD, 27, model="SanDisk")
    assert button.text().splitlines()[0].startswith("Bon")
    assert button.text().splitlines()[1] == "/dev/sda"
    hint = button.sizeHint()
    metrics = button.fontMetrics()
    assert hint.height() >= 2 * metrics.height() + 2 * SHADOW_MARGIN
    assert hint.width() > metrics.horizontalAdvance("/dev/sda") + 2 * SHADOW_MARGIN
    assert button.toolTip() == "SanDisk\n/dev/sda"


def test_disk_button_raised_then_inset_when_selected() -> None:
    button = DiskButton("/dev/sda")
    button.update_state(HealthStatus.GOOD, 27)
    light, dark = shadow_pixels(render(button))
    background = QImage(1, 1, QImage.Format.Format_ARGB32)
    background.fill(LIGHT.background)
    bg = background.pixelColor(0, 0).lightness()
    assert light > bg > dark  # relief : ombre claire en haut à gauche, sombre en bas à droite

    button.setChecked(True)
    light_checked, dark_checked = shadow_pixels(render(button))
    assert (light_checked, dark_checked) == (bg, bg)  # en creux : rien hors de la face


def test_disabled_button_is_flat() -> None:
    button = DiskButton("/dev/sdb")
    button.update_state(None, None)
    button.setEnabled(False)
    light, dark = shadow_pixels(render(button))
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
    monkeypatch.setattr(button, "shows_focus_ring", lambda: True)  # focus clavier simulé
    focused = render(button)
    accent = QColor(LIGHT.accent)
    y = focused.height() // 2
    x = SHADOW_MARGIN + 1  # bord gauche de la face, là où passe l'anneau
    ring = [focused.pixelColor(x + dx, y) for dx in range(3)]
    assert any(abs(c.blue() - accent.blue()) < 40 and c.blue() > c.red() + 40 for c in ring)
    assert plain.pixelColor(x, y) != focused.pixelColor(x, y)


# --- Bouton de thème ---------------------------------------------------------------------

@pytest.mark.parametrize("system_dark", [False, True], ids=["système clair", "système sombre"])
def test_every_click_switches_appearance(qapp, monkeypatch: pytest.MonkeyPatch,  # type: ignore[no-untyped-def]
                                         system_dark: bool) -> None:
    # Régression : système sombre, cycle automatique -> clair -> sombre -> automatique :
    # depuis « sombre », il fallait deux clics pour revenir au clair.
    from smartview.ui import theme
    from smartview.ui.widgets import ThemeButton

    monkeypatch.setattr(theme, "system_theme", lambda _app: theme.DARK if system_dark else theme.LIGHT)
    theme.set_mode(qapp, "system")
    button = ThemeButton()
    seen: list[str] = []
    button.modeChanged.connect(seen.append)
    for _ in range(4):
        before = theme.current()
        button.click()
        assert theme.current() is not before  # un clic = une apparence différente
    first = "light" if system_dark else "dark"
    second = "dark" if first == "light" else "light"
    assert seen == [first, second, first, second]


def test_right_click_menu_offers_the_three_modes(qapp) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtCore import Qt

    from smartview.ui import theme
    from smartview.ui.widgets import ThemeButton

    button = ThemeButton()
    seen: list[str] = []
    button.modeChanged.connect(seen.append)
    button.click()  # mode forcé
    menu = button.mode_menu()
    actions = menu.actions()
    assert [a.data() for a in actions] == ["system", "light", "dark"]
    assert [a.text() for a in actions] == ["Automatique (suit le système)", "Clair", "Sombre"]
    assert [a.isChecked() for a in actions] == [False, False, True]  # « sombre » forcé
    assert menu.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)  # coins arrondis
    actions[0].trigger()
    assert theme.mode() == "system" and seen[-1] == "system"
    assert "Clic droit" in button.toolTip()


def test_theme_button_is_small_and_next_to_title() -> None:
    from smartview.ui.main_window import MainWindow
    from smartview.ui.smart_service import SmartService

    from .qt_helpers import PendingRunner

    window = MainWindow(SmartService(PendingRunner(), None, "/usr/sbin/smartctl"))
    window.resize(1000, 700)
    window.show()
    button, title = window.theme_button, window.title
    assert button.sizeHint().width() <= 2 * SHADOW_MARGIN + 34  # discret
    assert button.geometry().right() <= title.geometry().left()
    window.close()


def test_theme_choice_is_saved(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtCore import QSettings

    from smartview.ui.main_window import THEME_SETTING, MainWindow
    from smartview.ui.smart_service import SmartService

    from .qt_helpers import PendingRunner

    settings = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    window = MainWindow(SmartService(PendingRunner(), None, "/usr/sbin/smartctl"),
                        settings=settings)
    window.theme_button.click()  # automatique (clair hors écran) -> sombre
    assert settings.value(THEME_SETTING) == "dark"
    window.theme_button.click()
    assert settings.value(THEME_SETTING) == "light"
    window.theme_button.mode_menu().actions()[0].trigger()
    assert settings.value(THEME_SETTING) == "system"
    window.close()


def test_buttons_take_focus_from_keyboard_only() -> None:
    from PySide6.QtCore import Qt

    from smartview.ui.widgets import ThemeButton

    for button in (NeuButton(), DiskButton("/dev/sda"), ThemeButton()):
        assert button.focusPolicy() == Qt.FocusPolicy.TabFocus  # pas d'anneau après un clic


def _icon_pixels_near(image: QImage, color: str, box_width: int = 22) -> int:
    """Nombre de pixels proches de `color` dans la zone de l'icône (à gauche du texte)."""
    from PySide6.QtGui import QColor

    target = QColor(color)
    count = 0
    left = SHADOW_MARGIN + 6
    for x in range(left, left + box_width):
        for y in range(SHADOW_MARGIN, image.height() - SHADOW_MARGIN):
            c = image.pixelColor(x, y)
            if abs(c.red() - target.red()) + abs(c.green() - target.green()) \
                    + abs(c.blue() - target.blue()) < 60:
                count += 1
    return count


@pytest.mark.parametrize("dark", [False, True], ids=["clair", "sombre"])
def test_refresh_arrow_is_painted_in_text_color(qapp, dark: bool) -> None:  # type: ignore[no-untyped-def]
    # Régression : l'icône du thème système était indiscernable sur le fond.
    from smartview.ui import theme
    from smartview.ui.widgets import RefreshButton

    if dark:
        theme.apply(qapp, theme.DARK)
    button = RefreshButton()
    button.setText("Rafraîchir")
    assert button.icon().isNull()  # aucune icône du système
    image = render(button)
    assert _icon_pixels_near(image, theme.current().text) >= 12  # flèche bien visible
    button.setEnabled(False)
    disabled = render(button)
    assert _icon_pixels_near(disabled, theme.current().text) < 3  # grisée…
    assert _icon_pixels_near(disabled, theme.current().muted) >= 12  # …mais présente


# --- Survol -------------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def _cursor_away() -> None:
    """Curseur virtuel loin des fenêtres de test : sinon, hors écran, il reste en
    (0, 0) sur leur coin, et Qt renvoie de vrais événements d'entrée au bouton
    situé dessous dès qu'une fenêtre s'affiche, ce qui fausse les tests de survol."""
    from PySide6.QtGui import QCursor

    QCursor.setPos(5000, 5000)


def _send_enter(widget: QWidget) -> None:
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QEnterEvent

    QApplication.sendEvent(widget, QEnterEvent(QPointF(5, 5), QPointF(5, 5), QPointF(5, 5)))


def _send_leave(widget: QWidget) -> None:
    from PySide6.QtCore import QEvent

    QApplication.sendEvent(widget, QEvent(QEvent.Type.Leave))


def _face_center_lightness(image: QImage) -> int:
    return image.pixelColor(image.width() // 2, SHADOW_MARGIN + 3).lightness()


@pytest.mark.parametrize("dark", [False, True], ids=["clair", "sombre"])
def test_hover_subtly_lightens_the_face(qapp, dark: bool) -> None:  # type: ignore[no-untyped-def]
    from smartview.ui import theme

    from .qt_helpers import process_events

    if dark:
        theme.apply(qapp, theme.DARK)
    button = DiskButton("/dev/sda")
    button.update_state(HealthStatus.GOOD, 27)
    resting = _face_center_lightness(render(button))
    _send_enter(button)
    process_events(theme.HOVER_DURATION_MS + 150)
    assert button.hover.progress == pytest.approx(1.0)
    hovered = _face_center_lightness(render(button))
    assert 0 < hovered - resting <= 25  # visible mais subtil
    _send_leave(button)
    process_events(theme.HOVER_DURATION_MS + 150)
    assert button.hover.progress == pytest.approx(0.0)


def test_disabled_button_has_no_hover_effect() -> None:
    from smartview.ui import theme

    from .qt_helpers import process_events

    button = DiskButton("/dev/sdb")
    button.update_state(None, None)
    button.setEnabled(False)
    resting = render(button)
    _send_enter(button)
    process_events(theme.HOVER_DURATION_MS + 150)
    assert render(button) == resting


# --- Rotation de la flèche de Rafraîchir -----------------------------------------------------

def _refresh_button():  # type: ignore[no-untyped-def]
    from smartview.ui.widgets import RefreshButton

    button = RefreshButton()
    button.setText("Rafraîchir")
    return button


def test_refresh_arrow_spins_once_on_hover() -> None:
    from .qt_helpers import process_events

    button = _refresh_button()
    resting = render(button)
    assert button.arrow_angle == 0.0
    _send_enter(button)
    process_events(button.SPIN_DURATION_MS // 3)
    mid_angle = button.arrow_angle
    assert 0 < mid_angle < 360  # en cours de rotation
    assert render(button) != resting  # la flèche n'est plus au même endroit
    process_events(button.SPIN_DURATION_MS)
    assert button.arrow_angle == 0.0  # un seul tour, puis repos
    assert render(button) == render(button)  # image stable au repos


def test_refresh_arrow_does_not_spin_when_disabled() -> None:
    from .qt_helpers import process_events

    button = _refresh_button()
    button.setEnabled(False)
    _send_enter(button)
    process_events(button.SPIN_DURATION_MS // 3)
    assert button.arrow_angle == 0.0



@pytest.mark.parametrize("reason, ring", [
    ("TabFocusReason", True), ("BacktabFocusReason", True), ("ShortcutFocusReason", True),
    ("ActiveWindowFocusReason", False), ("MouseFocusReason", False), ("OtherFocusReason", False),
])
def test_focus_ring_only_for_keyboard_focus(reason: str, ring: bool) -> None:
    # Régression : à l'ouverture de la fenêtre, le premier bouton recevait le
    # focus (ActiveWindowFocusReason) et affichait un anneau en permanence.
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QFocusEvent
    from PySide6.QtCore import QEvent

    button = NeuButton()
    button.setText("Rafraîchir")
    render(button)
    focus_reason = getattr(Qt.FocusReason, reason)
    QApplication.sendEvent(button, QFocusEvent(QEvent.Type.FocusIn, focus_reason))
    assert button._keyboard_focus is ring
    QApplication.sendEvent(button, QFocusEvent(QEvent.Type.FocusOut, focus_reason))
    assert button._keyboard_focus is False


# --- Liste néomorphique (rafraîchissement automatique) ----------------------------------------

def _combo():  # type: ignore[no-untyped-def]
    from smartview.ui.widgets import NeuComboBox

    combo = NeuComboBox()
    for minutes, label in ((0, "Désactivé"), (5, "Toutes les 5 min"), (60, "Toutes les heures")):
        combo.addItem(label, minutes)
    return combo


def test_combo_keeps_qcombobox_behaviour() -> None:
    from PySide6.QtWidgets import QComboBox

    combo = _combo()
    assert isinstance(combo, QComboBox)  # clavier, accessibilité, API Qt
    combo.setCurrentIndex(combo.findData(60))
    assert combo.currentText() == "Toutes les heures" and combo.currentData() == 60
    hint = combo.sizeHint()
    assert hint.width() >= combo.fontMetrics().horizontalAdvance("Toutes les heures")


def test_combo_pill_shows_clock_value_and_chevron() -> None:
    from PySide6.QtGui import QColor

    from smartview.ui.theme import LIGHT

    combo = _combo()
    image = render(combo)
    assert _icon_pixels_near(image, LIGHT.text) >= 10  # horloge à gauche
    # Chevron : entre la marge droite et la largeur du chevron.
    right = image.width() - SHADOW_MARGIN - combo.PADDING[0]
    text = QColor(LIGHT.text)
    dark = sum(1 for x in range(right - combo.CHEVRON - 2, right + 2)
               for y in range(SHADOW_MARGIN, image.height() - SHADOW_MARGIN)
               if abs(image.pixelColor(x, y).lightness() - text.lightness()) < 40)
    assert dark >= 4


def test_combo_is_inset_while_open() -> None:
    combo = _combo()
    render(combo)  # une seule mise en place : déplacer le widget fermerait la liste
    container = combo.parentWidget()
    closed = container.grab().toImage()
    combo.showPopup()
    assert combo.is_popup_open()
    opened = container.grab().toImage()
    combo.hidePopup()
    assert not combo.is_popup_open()
    assert opened != closed  # en creux, chevron retourné


def test_combo_hover_like_buttons() -> None:
    from smartview.ui import theme

    from .qt_helpers import process_events

    combo = _combo()
    render(combo)
    _send_enter(combo)
    process_events(theme.HOVER_DURATION_MS + 150)
    assert combo.hover.progress == pytest.approx(1.0)


def test_combo_rows_are_taller_and_mark_the_current_value() -> None:
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QColor, QPainter
    from PySide6.QtWidgets import QStyleOptionViewItem

    from smartview.ui.theme import LIGHT

    combo = _combo()
    combo.setCurrentIndex(1)
    delegate = combo.itemDelegate()
    option = QStyleOptionViewItem()
    option.font = combo.font()
    index = combo.model().index(1, 0)
    assert delegate.sizeHint(option, index).height() >= 30

    def draw(row: int) -> QImage:
        image = QImage(240, 30, QImage.Format.Format_ARGB32)
        image.fill(QColor(LIGHT.background))
        option.rect = QRect(0, 0, 240, 30)
        painter = QPainter(image)
        delegate.paint(painter, option, combo.model().index(row, 0))
        painter.end()
        return image

    def accent_pixels(image: QImage) -> int:
        accent = QColor(LIGHT.accent)
        return sum(1 for x in range(6, 28) for y in range(4, 26)
                   if abs(image.pixelColor(x, y).blue() - accent.blue()) < 40
                   and image.pixelColor(x, y).blue() > image.pixelColor(x, y).red() + 60)

    assert accent_pixels(draw(1)) >= 8   # coche sur la valeur courante
    assert accent_pixels(draw(0)) == 0   # pas de coche ailleurs


def test_combo_popup_has_truly_rounded_corners() -> None:
    # Régression : un fond carré restait visible derrière les coins arrondis.
    combo = _combo()
    render(combo)
    combo.showPopup()
    popup = combo.view().window()
    image = popup.grab().toImage()
    combo.hidePopup()
    w, h = image.width(), image.height()
    for x, y in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)):
        assert image.pixelColor(x, y).alpha() == 0, (x, y)  # coins transparents
    assert image.pixelColor(w // 2, h // 2).alpha() == 255  # fond plein au centre
