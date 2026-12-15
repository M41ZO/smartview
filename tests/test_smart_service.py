"""Tests de la couche asynchrone (QProcess / file d'attente), sans root ni disque."""

from __future__ import annotations

import sys

import pytest
from PySide6.QtCore import QEventLoop, QTimer

from smartview.core.health import assess
from smartview.core.models import Disk, HealthStatus, SmartError, SmartErrorKind, SmartReport
from smartview.ui.smart_service import DemoRunner, ProcessRunner, SmartService

from .qt_helpers import ScriptedRunner, wait_until

pytestmark = pytest.mark.usefixtures("qapp")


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
    assert status["/dev/sdg"] is HealthStatus.GOOD  # trop chaud, mais sain
    assert rec.reports["/dev/sdg"].temperature_c == 72
    assert [(d.path, e.kind) for d, e in rec.errors] == \
        [("/dev/sdf", SmartErrorKind.PERMISSION_DENIED)]
    # Clé USB sans SMART : identité lue en -d scsi, état « Inconnu ».
    assert status["/dev/sdh"] is HealthStatus.UNKNOWN
    # NVMe derrière un adaptateur USB (vraie sortie) : lu sans -d.
    assert status["/dev/sdi"] is HealthStatus.GOOD
    assert rec.reports["/dev/sdi"].interface == "NVMe 1.3 (via sntrealtek)"
    assert rec.reports["/dev/sdh"].model == "VendorC ProductCode"

    sde = [c for c in runner.commands if "/dev/sde" in c]
    assert sde == [["pkexec", "smartctl", "-a", "--json", "/dev/sde"],  # scsi : pas de -d
                   ["pkexec", "smartctl", "-a", "--json", "-d", "sat", "/dev/sde"]]


def test_disks_are_read_one_at_a_time() -> None:
    runner = RecordingDemoRunner()
    service = SmartService(runner, None, "smartctl")
    rec = Recorder(service)
    service.refresh()
    wait_until(lambda: not service.busy)
    assert runner.overlaps == 0
    # Un appel par commande, dans l'ordre : scan, puis chaque disque.
    assert "--scan-open" in runner.commands[0] and "/dev/" not in " ".join(runner.commands[0])
    assert len(runner.commands) == 1 + len(rec.disks) + 3  # sde : sat ; sdh : sat puis scsi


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



def usb_scan() -> tuple[int, str, str]:
    return 0, ('{"smartctl": {"exit_status": 0}, "devices": '
               '[{"name": "/dev/sdb", "type": "scsi", "protocol": "SCSI"}]}'), ""


def test_usb_key_chain_ends_with_identity_in_scsi_mode() -> None:
    # Vraies sorties : sans -d -> bridge inconnu ; -d sat -> code 2 muet ;
    # -d scsi -> code 2 muet mais identité.
    from .conftest import fixture_text

    runner = ScriptedRunner([usb_scan(), (1, fixture_text("usb_key.json"), ""),
                             (2, fixture_text("usb_key_sat.json"), ""),
                             (2, fixture_text("usb_key_scsi.json"), "")])
    service = SmartService(runner, None, "/usr/sbin/smartctl")
    rec = Recorder(service)
    service.refresh()
    wait_until(lambda: not service.busy)
    assert [c[4:] for c in runner.commands[1:]] == [
        ["/dev/sdb"], ["-d", "sat", "/dev/sdb"], ["-d", "scsi", "/dev/sdb"]]
    assert rec.errors == []
    report = rec.reports["/dev/sdb"]
    assert report.model == "VendorC ProductCode" and report.smart_available is False
    assert assess(report).status is HealthStatus.UNKNOWN


def test_usb_chain_failing_everywhere_reports_unknown_bridge() -> None:
    from .conftest import fixture_text

    mute = (2, fixture_text("usb_key_sat.json"), "")  # échec sans message ni identité
    runner = ScriptedRunner([usb_scan(), (1, fixture_text("usb_key.json"), ""), mute, mute])
    service = SmartService(runner, None, "/usr/sbin/smartctl")
    rec = Recorder(service)
    service.refresh()
    wait_until(lambda: not service.busy)
    assert len(runner.commands) == 4  # pas de quatrième tentative
    assert [(d.path, e.kind) for d, e in rec.errors] == \
        [("/dev/sdb", SmartErrorKind.USB_BRIDGE_UNKNOWN)]
    assert "0x346d:0x5678" in rec.errors[0][1].detail
