"""Rafraîchissement automatique et mémorisation du choix (QSettings)."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings

from smartview.ui.main_window import SETTINGS_AUTO_REFRESH, MainWindow
from smartview.ui.smart_service import CommandRunner, SmartService

from .conftest import fixture_text
from .qt_helpers import ScriptedRunner, wait_until

pytestmark = pytest.mark.usefixtures("qapp")

SCAN = (0, '{"smartctl": {"exit_status": 0}, "devices": [{"name": "/dev/sda", "type": "sat"}]}', "")
CANCELLED = (126, "", "Error executing command as another user: Request dismissed")


def ok() -> tuple[int, str, str]:
    return 0, fixture_text("sata.json"), ""


@pytest.fixture
def settings(tmp_path: Path) -> QSettings:
    return QSettings(str(tmp_path / "smartview.ini"), QSettings.Format.IniFormat)


WindowFactory = Callable[..., MainWindow]


@pytest.fixture
def make_window(settings: QSettings) -> Iterator[WindowFactory]:
    windows: list[MainWindow] = []

    def factory(runner: CommandRunner, minutes: int | None = None) -> MainWindow:
        if minutes is not None:
            settings.setValue(SETTINGS_AUTO_REFRESH, minutes)
        window = MainWindow(SmartService(runner, None, "/usr/sbin/smartctl"), settings=settings)
        window.show()
        windows.append(window)
        return window

    yield factory
    for window in windows:
        window.close()


def read(window: MainWindow, manual: bool = True) -> None:
    window.refresh(manual=manual)
    wait_until(lambda: not window.service.busy)


def fire_timer(window: MainWindow) -> None:
    """Simule l'échéance de la minuterie, puis attend la fin de la lecture."""
    window.auto_timer.timeout.emit()
    wait_until(lambda: not window.service.busy)


# --- Réglage et mémorisation ---------------------------------------------------------

def test_disabled_by_default(make_window: WindowFactory) -> None:
    window = make_window(ScriptedRunner([SCAN, ok()]))
    assert window.auto_combo.currentText() == "Désactivé"
    read(window)
    assert not window.auto_timer.isActive()
    assert "prochaine" not in window.status_label.text()


def test_choice_is_saved_and_scheduled_after_read(make_window: WindowFactory,
                                                 settings: QSettings) -> None:
    window = make_window(ScriptedRunner([SCAN, ok()]))
    window.auto_combo.setCurrentIndex(window.auto_combo.findData(5))
    assert int(settings.value(SETTINGS_AUTO_REFRESH)) == 5  # type: ignore[arg-type]
    read(window)
    assert window.auto_timer.isActive() and window.auto_timer.isSingleShot()
    assert window.auto_timer.interval() == 5 * 60_000
    assert "prochaine vers" in window.status_label.text()


def test_choice_restored_from_settings(make_window: WindowFactory) -> None:
    window = make_window(ScriptedRunner([]), minutes=15)
    assert window.auto_minutes == 15
    assert window.auto_combo.currentText() == "Toutes les 15 min"


@pytest.mark.parametrize("stored", ["abc", "7", "-1", ""])
def test_invalid_setting_falls_back_to_disabled(make_window: WindowFactory,
                                                settings: QSettings, stored: str) -> None:
    settings.setValue(SETTINGS_AUTO_REFRESH, stored)
    window = make_window(ScriptedRunner([]))
    assert window.auto_minutes == 0


# --- Déclenchement ------------------------------------------------------------------------

def test_timer_triggers_a_new_read(make_window: WindowFactory) -> None:
    runner = ScriptedRunner([SCAN, ok(), SCAN, ok()])
    window = make_window(runner, minutes=1)
    read(window)
    assert len(runner.commands) == 2
    fire_timer(window)
    assert len(runner.commands) == 4
    assert window.auto_timer.isActive()  # reprogrammé après la lecture


def test_timer_stopped_while_reading(make_window: WindowFactory) -> None:
    from .qt_helpers import PendingRunner

    window = make_window(PendingRunner(), minutes=1)
    window.refresh()
    assert window.service.busy and not window.auto_timer.isActive()


def test_disabling_stops_the_timer(make_window: WindowFactory) -> None:
    window = make_window(ScriptedRunner([SCAN, ok()]), minutes=5)
    read(window)
    assert window.auto_timer.isActive()
    window.auto_combo.setCurrentIndex(window.auto_combo.findData(0))
    assert not window.auto_timer.isActive()


# --- Suspension après un refus d'authentification ------------------------------------------------

def test_cancelled_auth_pauses_auto_refresh(make_window: WindowFactory) -> None:
    runner = ScriptedRunner([SCAN, ok(), CANCELLED, SCAN, ok()])
    window = make_window(runner, minutes=5)
    read(window)
    fire_timer(window)  # la fenêtre pkexec est fermée par l'utilisateur
    assert window.auto_paused
    assert not window.auto_timer.isActive()
    assert "suspendu" in window.global_message.label.text()
    assert "suspendu" in window.status_label.text()
    assert window.states["/dev/sda"].assessment is not None  # données conservées

    window.refresh_action.trigger()  # rafraîchissement manuel : reprise
    wait_until(lambda: not window.service.busy)
    assert not window.auto_paused
    assert window.auto_timer.isActive()
    assert window.global_message.isHidden()


def test_paused_timer_does_not_read(make_window: WindowFactory) -> None:
    runner = ScriptedRunner([SCAN, ok(), CANCELLED])
    window = make_window(runner, minutes=1)
    read(window)
    fire_timer(window)
    assert window.auto_paused
    window.auto_timer.timeout.emit()  # échéance tardive : ignorée
    assert len(runner.commands) == 3 and not window.service.busy


def test_changing_interval_resumes(make_window: WindowFactory) -> None:
    runner = ScriptedRunner([SCAN, ok(), CANCELLED])
    window = make_window(runner, minutes=5)
    read(window)
    fire_timer(window)
    window.auto_combo.setCurrentIndex(window.auto_combo.findData(15))
    assert not window.auto_paused and window.auto_timer.isActive()


def test_cancelled_auth_without_auto_refresh_has_no_pause_message(
        make_window: WindowFactory) -> None:
    window = make_window(ScriptedRunner([CANCELLED]))
    read(window)
    assert "suspendu" not in window.global_message.label.text()


def test_close_stops_timer(make_window: WindowFactory) -> None:
    window = make_window(ScriptedRunner([SCAN, ok()]), minutes=1)
    read(window)
    window.close()
    assert not window.auto_timer.isActive()
