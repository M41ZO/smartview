"""Tests de la fenêtre principale, hors écran, sans root ni disque."""

from __future__ import annotations

import sys
import time
from collections.abc import Iterator

import pytest
from PySide6.QtCore import QProcess, QTimer

from smartview.core.models import HealthStatus, SmartErrorKind
from smartview.ui.main_window import SHUTDOWN_WAIT_MS, MainWindow
from smartview.ui.smart_service import DemoRunner, ProcessRunner, SmartService
from smartview.ui.widgets import ERROR_MESSAGES, format_capacity

from .conftest import fixture_text
from .qt_helpers import PendingRunner, ScriptedRunner, process_events, wait_until

pytestmark = pytest.mark.usefixtures("qapp")

SMARTCTL = "/usr/sbin/smartctl"


def scan(*paths: str) -> tuple[int, str, str]:
    devices = ", ".join(f'{{"name": "{p}", "type": "sat", "protocol": "ATA"}}' for p in paths)
    return 0, f'{{"smartctl": {{"exit_status": 0}}, "devices": [{devices}]}}', ""


def report(name: str, code: int = 0) -> tuple[int, str, str]:
    return code, fixture_text(name), ""


@pytest.fixture
def make_window() -> Iterator:  # type: ignore[type-arg]
    windows: list[MainWindow] = []

    def factory(runner, helper=None, smartctl=SMARTCTL, demo=False) -> MainWindow:  # type: ignore[no-untyped-def]
        window = MainWindow(SmartService(runner, helper, smartctl), demo=demo)
        window.show()
        windows.append(window)
        return window

    yield factory
    for window in windows:
        window.close()


def refresh_and_wait(window: MainWindow) -> None:
    window.refresh()
    wait_until(lambda: not window.service.busy)


# --- Déroulement nominal (mode démo) ----------------------------------------------

def test_demo_window_shows_every_state(make_window) -> None:  # type: ignore[no-untyped-def]
    window = make_window(DemoRunner(delay_ms=1), smartctl="smartctl", demo=True)
    assert window.windowTitle() == "SmartView — démo"
    assert not window.demo_message.isHidden()
    refresh_and_wait(window)

    expected = {"/dev/sda": HealthStatus.GOOD, "/dev/sdb": HealthStatus.CAUTION,
                "/dev/sdc": HealthStatus.BAD, "/dev/sdd": HealthStatus.UNKNOWN}
    for path, status in expected.items():
        assessment = window.states[path].assessment
        assert assessment is not None and assessment.status is status
        assert window.pages[path].health.status is status

    sdf = window.states["/dev/sdf"]
    assert sdf.error is not None and sdf.error.kind is SmartErrorKind.PERMISSION_DENIED
    assert not window.pages["/dev/sdf"].message.isHidden()
    assert window.selector.button("/dev/sdf").text().startswith("Inconnu")

    assert window.selector.current() == "/dev/sda"
    assert window.stack.currentWidget() is window.pages["/dev/sda"]
    page = window.pages["/dev/sda"]
    assert page.values["model"].text() == "SanDisk SD8SN8U-256G-1006"
    assert page.values["capacity"].text() == format_capacity(256_060_514_304)
    assert page.table.model().rowCount() == 24
    assert window.status_label.text().startswith("Dernière lecture")


def test_clicking_a_disk_shows_its_page(make_window) -> None:  # type: ignore[no-untyped-def]
    window = make_window(DemoRunner(delay_ms=1), smartctl="smartctl", demo=True)
    refresh_and_wait(window)
    window.selector.button("/dev/sdc").click()
    assert window.stack.currentWidget() is window.pages["/dev/sdc"]


# --- UI jamais bloquée -------------------------------------------------------------

def test_refresh_returns_immediately_and_ui_keeps_running(make_window) -> None:  # type: ignore[no-untyped-def]
    window = make_window(PendingRunner())
    ticks: list[int] = []
    timer = QTimer()
    timer.timeout.connect(lambda: ticks.append(1))
    timer.start(5)

    started = time.monotonic()
    window.refresh()
    assert time.monotonic() - started < 0.1
    assert window.service.busy and not window.refresh_action.isEnabled()
    process_events(100)
    assert len(ticks) > 5  # la boucle d'événements tourne pendant la lecture
    timer.stop()


def test_refresh_action_reenabled_after_read(make_window) -> None:  # type: ignore[no-untyped-def]
    window = make_window(ScriptedRunner([scan("/dev/sda"), report("sata.json")]))
    refresh_and_wait(window)
    assert window.refresh_action.isEnabled()


# --- Disque qui disparaît ------------------------------------------------------------

def test_disk_disappears_between_refreshes(make_window) -> None:  # type: ignore[no-untyped-def]
    # Demande utilisateur : un disque disparu est retiré, pas grisé.
    runner = ScriptedRunner([
        scan("/dev/sda", "/dev/sdb"), report("sata.json"), report("sata_reallocated.json"),
        scan("/dev/sda"), report("sata.json"),
        scan("/dev/sda", "/dev/sdb"), report("sata.json"), report("sata_reallocated.json"),
    ])
    window = make_window(runner)
    refresh_and_wait(window)
    window.selector.select("/dev/sdb")
    stack_size = window.stack.count()

    refresh_and_wait(window)  # /dev/sdb débranché
    assert window.selector.paths() == ["/dev/sda"]
    assert window.selector.button("/dev/sdb") is None
    assert "/dev/sdb" not in window.pages and "/dev/sdb" not in window.states
    assert window.stack.count() == stack_size - 1
    # Il était sélectionné : on passe au premier disque restant.
    assert window.selector.current() == "/dev/sda"
    assert window.stack.currentWidget() is window.pages["/dev/sda"]

    refresh_and_wait(window)  # rebranché : il réapparaît
    assert window.selector.paths() == ["/dev/sda", "/dev/sdb"]
    assert window.states["/dev/sdb"].assessment is not None
    assert window.selector.button("/dev/sdb").isEnabled()


def test_disk_disappears_between_scan_and_read(make_window) -> None:  # type: ignore[no-untyped-def]
    # Vraie sortie de smartctl pour un disque absent (code 2, « No such device »).
    runner = ScriptedRunner([scan("/dev/sda", "/dev/sdz"), report("sata.json"),
                             report("error_device_not_found.json", 2)])
    window = make_window(runner)
    refresh_and_wait(window)
    assert window.selector.paths() == ["/dev/sda"]
    assert "/dev/sdz" not in window.pages
    assert window.global_message.isHidden()  # pas d'erreur affichée pour un disque parti
    assert window.states["/dev/sda"].assessment is not None


def test_last_disk_disappearing_shows_placeholder(make_window) -> None:  # type: ignore[no-untyped-def]
    runner = ScriptedRunner([scan("/dev/sda"), report("sata.json"), scan()])
    window = make_window(runner)
    refresh_and_wait(window)
    refresh_and_wait(window)
    assert window.selector.paths() == []
    assert window.stack.currentWidget() is window.placeholder


# --- Erreurs globales --------------------------------------------------------------------

def test_auth_cancelled_keeps_previous_data(make_window) -> None:  # type: ignore[no-untyped-def]
    runner = ScriptedRunner([scan("/dev/sda"), report("sata.json"),
                             (126, "", "Error executing command as another user: Request dismissed")])
    window = make_window(runner)
    refresh_and_wait(window)
    refresh_and_wait(window)
    assert not window.global_message.isHidden()
    assert window.global_message.label.text() == ERROR_MESSAGES[SmartErrorKind.AUTH_CANCELLED]
    assert window.states["/dev/sda"].assessment is not None
    assert window.selector.button("/dev/sda").isEnabled()


def test_global_message_cleared_on_next_refresh(make_window) -> None:  # type: ignore[no-untyped-def]
    runner = ScriptedRunner([(126, "", "dismissed"), scan("/dev/sda"), report("sata.json")])
    window = make_window(runner)
    refresh_and_wait(window)
    assert not window.global_message.isHidden()
    refresh_and_wait(window)
    assert window.global_message.isHidden()


def test_smartctl_missing_message(make_window) -> None:  # type: ignore[no-untyped-def]
    window = make_window(ScriptedRunner([]), smartctl=None)
    refresh_and_wait(window)
    assert "apt install smartmontools" in window.global_message.label.text()


# --- Fermeture ------------------------------------------------------------------------------

def test_close_shuts_down_running_command(make_window) -> None:  # type: ignore[no-untyped-def]
    runner = PendingRunner()
    window = make_window(runner)
    window.refresh()
    assert window.service.busy
    window.close()
    assert runner.shutdowns == [SHUTDOWN_WAIT_MS]
    assert not window.service.busy
    assert window.isHidden()


def run_and_shutdown(argv: list[str], wait_ms: int,
                     wait_ready: bool = False) -> tuple[ProcessRunner, float]:
    runner = ProcessRunner()
    signals: list[object] = []
    runner.finished.connect(lambda *a: signals.append(a))
    runner.failed.connect(signals.append)
    runner.start(argv)
    wait_until(lambda: runner._process is not None
               and runner._process.state() == QProcess.ProcessState.Running)
    proc = runner._process
    if wait_ready:  # le processus a fini de s'initialiser (gestionnaire de signal posé)
        wait_until(lambda: proc.bytesAvailable() > 0)
    started = time.monotonic()
    runner.shutdown(wait_ms)
    elapsed = time.monotonic() - started
    assert proc.state() == QProcess.ProcessState.NotRunning
    process_events(50)
    assert signals == []  # aucun signal tardif vers une fenêtre fermée
    return runner, elapsed


def test_process_shutdown_terminates_politely() -> None:
    _, elapsed = run_and_shutdown(["sleep", "30"], wait_ms=3000)
    assert elapsed < 1.0  # SIGTERM suffit


def test_process_shutdown_kills_after_timeout() -> None:
    ignore_term = ("import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN);"
                   " print('ready', flush=True); time.sleep(30)")
    _, elapsed = run_and_shutdown([sys.executable, "-c", ignore_term], wait_ms=300,
                                   wait_ready=True)
    assert 0.25 < elapsed < 2.0  # attente bornée, puis SIGKILL


def test_unreadable_disk_page_is_unknown_like_its_button(make_window) -> None:  # type: ignore[no-untyped-def]
    window = make_window(ScriptedRunner([scan("/dev/sda"),
                                         report("error_permission_denied.json", 2)]))
    refresh_and_wait(window)
    page = window.pages["/dev/sda"]
    assert page.health.status is HealthStatus.UNKNOWN
    assert page.health.value_label.text() == "Inconnu"
    assert "lecture précédente" not in page.message.label.text()


def test_health_tile_width_does_not_depend_on_reasons(make_window) -> None:  # type: ignore[no-untyped-def]
    window = make_window(DemoRunner(delay_ms=1), smartctl="smartctl", demo=True)
    refresh_and_wait(window)
    widths = {window.pages[p].health.width() for p in ("/dev/sda", "/dev/sdc")}
    assert len(widths) == 1


def test_hot_demo_disk_colors_temperature_not_health(make_window) -> None:  # type: ignore[no-untyped-def]
    from smartview.core.models import TemperatureLevel

    window = make_window(DemoRunner(delay_ms=1), smartctl="smartctl", demo=True)
    refresh_and_wait(window)
    hot, normal = window.pages["/dev/sdg"], window.pages["/dev/sda"]
    assert hot.temperature.level is TemperatureLevel.HOT
    assert hot.health.status is HealthStatus.GOOD  # aucun effet sur l'état
    assert normal.temperature.level is TemperatureLevel.NORMAL
    # Boutons de disques inchangés : la pastille reste celle de la santé.
    assert window.selector.button("/dev/sdg").text().startswith("Bon")


def test_selected_disk_is_scrolled_into_view(make_window) -> None:  # type: ignore[no-untyped-def]
    window = make_window(DemoRunner(delay_ms=1), smartctl="smartctl", demo=True)
    window.resize(500, 600)
    refresh_and_wait(window)
    process_events(50)
    bar = window.selector.horizontalScrollBar()
    assert bar.maximum() > 0 and bar.value() == 0  # rangée trop large, au début
    window.selector.select("/dev/sdg")
    process_events(50)
    button = window.selector.button("/dev/sdg")
    left = button.mapTo(window.selector.viewport(), button.rect().topLeft()).x()
    assert bar.value() > 0
    assert 0 <= left and left + button.width() <= window.selector.viewport().width()
