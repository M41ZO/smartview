"""Tests de la couche asynchrone (QProcess / file d'attente), sans root ni disque."""

from __future__ import annotations

import sys
from collections.abc import Iterator

import pytest
from PySide6.QtCore import QCoreApplication, QEventLoop, QTimer

from smartview.core.models import Disk, HealthStatus, SmartError, SmartErrorKind, SmartReport
from smartview.core.health import assess
from smartview.ui.smart_service import CommandRunner, DemoRunner, ProcessRunner, SmartService


@pytest.fixture(scope="module", autouse=True)
def qapp() -> Iterator[QCoreApplication]:
    app = QCoreApplication.instance() or QCoreApplication([])
    yield app  # type: ignore[misc]


def wait_until(predicate, timeout_ms: int = 5000) -> None:  # type: ignore[no-untyped-def]
    loop = QEventLoop()
    poll = QTimer()
    poll.timeout.connect(lambda: predicate() and loop.quit())
    poll.start(10)
    QTimer.singleShot(timeout_ms, loop.quit)
    loop.exec()
    poll.stop()
    assert predicate(), "délai dépassé"


class Recorder:
    def __init__(self, service: SmartService) -> None:
        self.disks: list[Disk] = []
        self.reports: dict[str, SmartReport] = {}
        self.errors: list[tuple[Disk | None, SmartError]] = []
        self.busy: list[bool] = []
        service.scanFinished.connect(self.disks.extend)
        service.reportReady.connect(lambda d, r: self.reports.__setitem__(d.path, r))
        service.failed.connect(lambda d, e: self.errors.append((d, e)))
        service.busyChanged.connect(self.busy.append)


class RecordingDemoRunner(DemoRunner):
    def __init__(self) -> None:
        super().__init__(delay_ms=1)
        self.commands: list[list[str]] = []
        self.overlaps = 0

    def start(self, argv: list[str]) -> None:
        self.commands.append(argv)
        self.overlaps += self._timer.isActive()  # une commande encore en cours ?
        super().start(argv)


class ScriptedRunner(CommandRunner):
    """Renvoie des réponses prédéfinies, dans l'ordre."""

    def __init__(self, responses: list[tuple[int, str, str] | SmartError]) -> None:
        super().__init__()
        self.responses = responses
        self.commands: list[list[str]] = []

    def start(self, argv: list[str]) -> None:
        self.commands.append(argv)
        response = self.responses.pop(0)
        if isinstance(response, SmartError):
            QTimer.singleShot(0, lambda: self.failed.emit(response))
        else:
            QTimer.singleShot(0, lambda: self.finished.emit(*response))

    def cancel(self) -> None:
        pass


SCAN_TWO = ('{"smartctl": {"exit_status": 0}, "devices": ['
            '{"name": "/dev/sda", "type": "sat"}, {"name": "/dev/sdb", "type": "sat"}]}', "")


# --- Déroulement complet en mode démo ---------------------------------------

def test_demo_refresh_full_flow() -> None:
    runner = RecordingDemoRunner()
    service = SmartService(runner, None, "smartctl")
    rec = Recorder(service)

    assert service.refresh()
    assert not service.refresh()  # déjà en cours
    wait_until(lambda: rec.busy == [True, False])

    paths = [d.path for d in rec.disks]
    assert paths[:6] == ["/dev/sda", "/dev/sdb", "/dev/sdc", "/dev/sdd", "/dev/sde", "/dev/sdf"]
    status = {p: assess(r).status for p, r in rec.reports.items()}
    assert status["/dev/sda"] is HealthStatus.GOOD
    assert status["/dev/sdb"] is HealthStatus.CAUTION
    assert status["/dev/sdc"] is HealthStatus.BAD
    assert status["/dev/sdd"] is HealthStatus.UNKNOWN
    assert status["/dev/sde"] is HealthStatus.GOOD  # lu après la nouvelle tentative
    assert [(d.path, e.kind) for d, e in rec.errors] == \
        [("/dev/sdf", SmartErrorKind.PERMISSION_DENIED)]

    sde = [c for c in runner.commands if "/dev/sde" in c]
    assert sde == [["pkexec", "smartctl", "-a", "--json", "-d", "scsi", "/dev/sde"],
                   ["pkexec", "smartctl", "-a", "--json", "-d", "sat", "/dev/sde"]]


def test_disks_are_read_one_at_a_time() -> None:
    runner = RecordingDemoRunner()
    service = SmartService(runner, None, "smartctl")
    rec = Recorder(service)
    service.refresh()
    wait_until(lambda: not service.busy)
    assert runner.overlaps == 0
    # Un appel par commande, dans l'ordre : scan, puis chaque disque.
    assert runner.commands[0][-1] == "--json" and "--scan" in runner.commands[0]
    assert len(runner.commands) == 1 + len(rec.disks) + 1  # +1 : nouvelle tentative USB


def test_refresh_uses_helper_when_installed() -> None:
    runner = ScriptedRunner([(0, *SCAN_TWO), SmartError(SmartErrorKind.AUTH_CANCELLED)])
    service = SmartService(runner, "/usr/libexec/smartview/smartview-helper", "/usr/sbin/smartctl")
    service.refresh()
    wait_until(lambda: not service.busy)
    assert runner.commands[0] == ["pkexec", "/usr/libexec/smartview/smartview-helper", "scan"]
    assert runner.commands[1][:4] == ["pkexec", "/usr/libexec/smartview/smartview-helper",
                                      "report", "/dev/sda"]


# --- Erreurs globales : on s'arrête ------------------------------------------

def test_cancelled_auth_on_scan_stops_everything() -> None:
    runner = ScriptedRunner([(126, "", "Request dismissed")])
    service = SmartService(runner, None, "/usr/sbin/smartctl")
    rec = Recorder(service)
    service.refresh()
    wait_until(lambda: not service.busy)
    assert rec.errors[0][0] is None and rec.errors[0][1].kind is SmartErrorKind.AUTH_CANCELLED
    assert len(runner.commands) == 1


def test_cancelled_auth_on_first_disk_does_not_ask_again() -> None:
    runner = ScriptedRunner([(0, *SCAN_TWO), (126, "", "Request dismissed")])
    service = SmartService(runner, None, "/usr/sbin/smartctl")
    rec = Recorder(service)
    service.refresh()
    wait_until(lambda: not service.busy)
    assert [e.kind for _, e in rec.errors] == [SmartErrorKind.AUTH_CANCELLED]
    assert len(runner.commands) == 2  # /dev/sdb n'est pas tenté


def test_smartctl_missing() -> None:
    service = SmartService(ScriptedRunner([]), None, None)
    rec = Recorder(service)
    service.refresh()
    wait_until(lambda: not service.busy)
    assert rec.errors[0][1].kind is SmartErrorKind.SMARTCTL_MISSING


def test_refused_device_does_not_stop_others() -> None:
    scan = ('{"smartctl": {"exit_status": 0}, "devices": [{"name": "/dev/bus/0", '
            '"type": "megaraid,0"}, {"name": "/dev/sda", "type": "sat"}]}')
    runner = ScriptedRunner([(0, scan, ""), SmartError(SmartErrorKind.TIMEOUT)])
    service = SmartService(runner, None, "/usr/sbin/smartctl")
    rec = Recorder(service)
    service.refresh()
    wait_until(lambda: not service.busy)
    assert [(d.path, e.kind) for d, e in rec.errors] == [
        ("/dev/bus/0", SmartErrorKind.HELPER_REFUSED), ("/dev/sda", SmartErrorKind.TIMEOUT)]


# --- Vrai QProcess -------------------------------------------------------------

def run_process(runner: ProcessRunner, argv: list[str]) -> tuple[str, object]:
    result: list[tuple[str, object]] = []
    runner.finished.connect(lambda c, o, e: result.append(("finished", (c, o, e))))
    runner.failed.connect(lambda err: result.append(("failed", err)))
    runner.start(argv)
    wait_until(lambda: bool(result))
    return result[0]


def test_process_runner_returns_output_and_exit_code() -> None:
    script = "import sys; print('{\"a\": 1}'); print('oops', file=sys.stderr); sys.exit(6)"
    kind, payload = run_process(ProcessRunner(), [sys.executable, "-c", script])
    assert kind == "finished"
    assert payload == (6, '{"a": 1}\n', "oops\n")


def test_process_runner_launch_failure() -> None:
    kind, payload = run_process(ProcessRunner(), ["/nonexistent/pkexec"])
    assert kind == "failed"
    assert isinstance(payload, SmartError) and payload.kind is SmartErrorKind.LAUNCH_FAILED


def test_process_runner_timeout_kills_process() -> None:
    kind, payload = run_process(ProcessRunner(timeout_ms=100), ["sleep", "10"])
    assert kind == "failed"
    assert isinstance(payload, SmartError) and payload.kind is SmartErrorKind.TIMEOUT


def test_process_runner_cancel_emits_nothing() -> None:
    runner = ProcessRunner()
    result: list[object] = []
    runner.finished.connect(lambda *a: result.append(a))
    runner.failed.connect(result.append)
    runner.start(["sleep", "10"])
    runner.cancel()
    loop = QEventLoop()
    QTimer.singleShot(300, loop.quit)
    loop.exec()
    assert result == []
