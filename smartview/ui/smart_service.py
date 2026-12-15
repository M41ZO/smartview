"""Exécution asynchrone de smartctl pour l'UI.

Découpage :
- CommandRunner : lance UNE commande et renvoie (code, stdout, stderr).
  ProcessRunner le fait avec QProcess (asynchrone, jamais bloquant) ;
  DemoRunner renvoie le contenu des fixtures de smartview/demo_data.
- SmartService : la file d'attente (scan puis un rapport par disque, l'un
  après l'autre pour ne pas empiler les fenêtres pkexec), le parsing via le
  core, la nouvelle tentative avec -d sat et l'arrêt sur les erreurs globales.

Le mode démo passe donc exactement par le même chemin que le mode réel ;
seule la source des octets change.
"""

from __future__ import annotations

import json
from collections import deque
from dataclasses import dataclass
from importlib.resources import files

from PySide6.QtCore import QObject, QProcess, QTimer, Signal

from smartview.core import smartctl
from smartview.core.models import Disk, SmartError, SmartErrorKind

# Le délai inclut le temps de saisie du mot de passe dans la fenêtre pkexec
# et le réveil éventuel d'un disque dur en veille.
DEFAULT_TIMEOUT_MS = 120_000

# Erreurs qui concernent tous les disques : inutile de continuer la file
# (et surtout de redemander un mot de passe que l'utilisateur vient de refuser).
GLOBAL_ERRORS = frozenset({
    SmartErrorKind.AUTH_CANCELLED,
    SmartErrorKind.AUTH_DENIED,
    SmartErrorKind.SMARTCTL_MISSING,
    SmartErrorKind.LAUNCH_FAILED,
})


# --------------------------------------------------------------------------
# Exécution d'une commande
# --------------------------------------------------------------------------

class CommandRunner(QObject):
    """Interface : start() puis exactement un signal finished ou failed."""

    finished = Signal(int, str, str)  # code de sortie, stdout, stderr
    failed = Signal(object)           # SmartError

    def start(self, argv: list[str]) -> None:
        raise NotImplementedError

    def cancel(self) -> None:
        """Abandonne la commande en cours : aucun signal ne sera émis pour elle."""
        raise NotImplementedError

    def shutdown(self, wait_ms: int) -> None:
        """Arrêt à la fermeture de l'application ; peut attendre au plus ~wait_ms."""
        self.cancel()


class ProcessRunner(CommandRunner):
    def __init__(self, timeout_ms: int = DEFAULT_TIMEOUT_MS, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._timeout_ms = timeout_ms
        self._process: QProcess | None = None
        self._timed_out = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._on_timeout)

    def start(self, argv: list[str]) -> None:
        proc = QProcess(self)
        proc.setProgram(argv[0])
        proc.setArguments(argv[1:])
        # Méthodes (et non lambdas) : pas de cycle de références Python, donc
        # pas de destruction d'objets Qt au hasard du ramasse-miettes.
        # sender() identifie le processus : un signal tardif d'un processus
        # annulé n'est pas confondu avec celui en cours.
        proc.finished.connect(self._on_finished)
        proc.errorOccurred.connect(self._on_error)
        self._process = proc
        self._timed_out = False
        proc.start()
        self._timer.start(self._timeout_ms)

    def cancel(self) -> None:
        proc, self._process = self._process, None
        self._timer.stop()
        if proc is not None and proc.state() != QProcess.ProcessState.NotRunning:
            proc.kill()

    def shutdown(self, wait_ms: int) -> None:
        """Termine proprement le processus en cours.

        Tant que pkexec attend le mot de passe, il garde l'UID réel de
        l'utilisateur : SIGTERM l'arrête et ferme la fenêtre polkit. Une fois
        autorisé, pkexec se remplace (execv) par smartctl/le helper, qui tourne
        alors en root et ne peut plus recevoir nos signaux : on attend qu'il
        se termine de lui-même (smartctl -a ne dure que quelques secondes).
        L'attente est bornée, et la fenêtre est déjà masquée à ce moment-là.
        """
        proc, self._process = self._process, None
        self._timer.stop()
        if proc is None or proc.state() == QProcess.ProcessState.NotRunning:
            return
        proc.terminate()
        if not proc.waitForFinished(wait_ms):
            proc.kill()
            proc.waitForFinished(1000)

    def _on_finished(self, code: int, status: QProcess.ExitStatus) -> None:
        proc = self.sender()
        if not isinstance(proc, QProcess):
            return
        proc.deleteLater()
        if proc is not self._process:
            return
        self._process = None
        self._timer.stop()
        if self._timed_out:
            self.failed.emit(SmartError(SmartErrorKind.TIMEOUT,
                                        f"pas de réponse après {self._timeout_ms // 1000} s"))
            return
        stdout = bytes(proc.readAllStandardOutput().data()).decode("utf-8", "replace")
        stderr = bytes(proc.readAllStandardError().data()).decode("utf-8", "replace")
        if status == QProcess.ExitStatus.CrashExit:
            self.failed.emit(SmartError(SmartErrorKind.INVALID_OUTPUT,
                                        f"{proc.program()} s'est arrêté anormalement"))
            return
        self.finished.emit(code, stdout, stderr)

    def _on_error(self, error: QProcess.ProcessError) -> None:
        proc = self.sender()
        # Les autres erreurs (Crashed, …) sont suivies du signal finished.
        if (not isinstance(proc, QProcess) or error != QProcess.ProcessError.FailedToStart
                or proc is not self._process):
            return
        self._process = None
        self._timer.stop()
        proc.deleteLater()
        self.failed.emit(SmartError(SmartErrorKind.LAUNCH_FAILED,
                                    f"impossible de lancer {proc.program()} : {proc.errorString()}"))

    def _on_timeout(self) -> None:
        if self._process is not None:
            self._timed_out = True
            self._process.kill()  # finished suivra, avec _timed_out à True


# Disques simulés : chemin -> (type renvoyé par le scan, fixture, fixtures des
# nouvelles tentatives par type -d).
DEMO_DISKS: dict[str, tuple[str, str, dict[str, str]]] = {
    "/dev/sda": ("sat", "sata.json", {}),
    "/dev/sdb": ("sat", "sata_reallocated.json", {}),
    "/dev/sdc": ("sat", "sata_failing.json", {}),
    "/dev/sdd": ("sat", "sata_no_smart.json", {}),
    # Boîtier USB non reconnu (scan : « scsi », donc lecture sans -d) : échoue,
    # puis réussit à la nouvelle tentative avec -d sat.
    "/dev/sde": ("scsi", "usb_key.json", {"sat": "sata.json"}),
    "/dev/sdf": ("sat", "error_permission_denied.json", {}),
    "/dev/sdg": ("sat", "sata_hot.json", {}),  # sain mais trop chaud (72 °C)
    # Clé USB sans SMART (vraies sorties) : échoue avec -d sat, identité en -d scsi.
    "/dev/sdh": ("scsi", "usb_key.json", {"sat": "usb_key_sat.json",
                                          "scsi": "usb_key_scsi.json"}),
    # NVMe derrière un adaptateur USB Realtek (vraie sortie) : vu « scsi » au
    # scan, lu sans -d (smartctl détecte seul -d sntrealtek).
    "/dev/sdi": ("scsi", "nvme.json", {}),
}


class DemoRunner(CommandRunner):
    """Simule smartctl à partir des fixtures, avec un léger délai."""

    def __init__(self, delay_ms: int = 150, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._data = files("smartview.demo_data")
        self._disks = {path: entry for path, entry in DEMO_DISKS.items()
                       if (self._data / entry[1]).is_file()}
        self._pending: tuple[int, str, str] | None = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(delay_ms)
        self._timer.timeout.connect(self._deliver)

    def start(self, argv: list[str]) -> None:
        self._pending = self._respond(argv)
        self._timer.start()

    def cancel(self) -> None:
        self._timer.stop()
        self._pending = None

    def _deliver(self) -> None:
        if self._pending is not None:
            pending, self._pending = self._pending, None
            self.finished.emit(*pending)

    def _respond(self, argv: list[str]) -> tuple[int, str, str]:
        if "--scan-open" in argv or "scan" in argv:
            devices = [{"name": path, "info_name": path, "type": dtype, "protocol": ""}
                       for path, (dtype, _, _) in self._disks.items()]
            stdout = json.dumps({"smartctl": {"exit_status": 0}, "devices": devices})
            return 0, stdout, ""
        path = next(a for a in argv if a.startswith("/dev/"))
        dtype = argv[argv.index("-d") + 1] if "-d" in argv else ""
        _, name, retries = self._disks[path]
        name = retries.get(dtype, name)
        stdout = (self._data / name).read_text(encoding="utf-8")
        return int(json.loads(stdout)["smartctl"]["exit_status"]), stdout, ""


# --------------------------------------------------------------------------
# File d'attente et interprétation
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class _Job:
    disk: Disk | None              # None : scan
    device_type: str | None = None  # -d forcé (nouvelle tentative)
    first_error: SmartError | None = None  # erreur qui a motivé la nouvelle tentative


class SmartService(QObject):
    """Rafraîchit la liste des disques et leurs rapports SMART, sans bloquer l'UI."""

    scanFinished = Signal(list)          # list[Disk]
    reportReady = Signal(object, object)  # Disk, SmartReport
    failed = Signal(object, object)       # Disk | None (None : scan), SmartError
    busyChanged = Signal(bool)

    def __init__(self, runner: CommandRunner, helper: str | None, smartctl_path: str | None,
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._runner = runner
        self._runner.setParent(self)
        self._runner.finished.connect(self._on_finished)
        self._runner.failed.connect(self._on_failed)
        self._helper = helper
        self._smartctl = smartctl_path
        self._queue: deque[_Job] = deque()
        self._current: _Job | None = None
        self._busy = False

    @classmethod
    def create(cls, parent: QObject | None = None) -> SmartService:
        """Service réel : helper polkit s'il est installé, sinon pkexec smartctl."""
        helper = smartctl.HELPER_PATH if smartctl.helper_installed() else None
        return cls(ProcessRunner(), helper, smartctl.find_smartctl(), parent)

    @classmethod
    def create_demo(cls, parent: QObject | None = None) -> SmartService:
        return cls(DemoRunner(), None, "smartctl", parent)

    @property
    def busy(self) -> bool:
        return self._busy

    @property
    def uses_helper(self) -> bool:
        return self._helper is not None

    def refresh(self) -> bool:
        """Lance un scan puis la lecture de chaque disque. False si déjà en cours."""
        if self._busy:
            return False
        self._queue.clear()
        self._queue.append(_Job(None))
        self._set_busy(True)
        self._next()
        return True

    def cancel(self) -> None:
        self._runner.cancel()
        self._queue.clear()
        self._current = None
        self._set_busy(False)

    def shutdown(self, wait_ms: int = 5000) -> None:
        """À la fermeture : vide la file et termine le processus en cours."""
        self._queue.clear()
        self._current = None
        self._runner.shutdown(wait_ms)
        self._set_busy(False)

    # --- déroulement ---------------------------------------------------------

    def _set_busy(self, busy: bool) -> None:
        if busy != self._busy:
            self._busy = busy
            self.busyChanged.emit(busy)

    def _next(self) -> None:
        while self._queue:
            job = self._queue.popleft()
            self._current = job
            try:
                if job.disk is None:
                    argv = smartctl.build_scan_command(self._helper, self._smartctl)
                else:
                    argv = smartctl.build_report_command(job.disk, self._helper, self._smartctl,
                                                         job.device_type)
            except SmartError as error:
                self._report_error(job, error)
                continue
            self._runner.start(argv)
            return
        self._current = None
        self._set_busy(False)

    def _on_finished(self, code: int, stdout: str, stderr: str) -> None:
        job = self._current
        if job is None:
            return
        try:
            if job.disk is None:
                disks = smartctl.parse_scan(stdout, code, stderr)
                self.scanFinished.emit(disks)
                self._queue.extend(_Job(disk) for disk in disks)
            else:
                report = smartctl.parse_report(job.disk, stdout, code, stderr)
                self.reportReady.emit(job.disk, report)
        except SmartError as error:
            self._handle_error(job, error)
        self._next()

    def _on_failed(self, error: SmartError) -> None:
        job = self._current
        if job is None:
            return
        self._handle_error(job, error)
        self._next()

    def _handle_error(self, job: _Job, error: SmartError) -> None:
        if job.disk is not None:
            attempted = smartctl.effective_device_type(job.disk, job.device_type)
            retry = smartctl.next_device_type(job.first_error, error, attempted)
            if retry is not None:
                first = job.first_error if job.first_error is not None else error
                self._queue.appendleft(_Job(job.disk, retry, first_error=first))
                return
            if job.first_error is not None:
                error = smartctl.error_after_retry(job.first_error, error)
        self._report_error(job, error)

    def _report_error(self, job: _Job, error: SmartError) -> None:
        self.failed.emit(job.disk, error)
        if job.disk is None or error.kind in GLOBAL_ERRORS:
            self._queue.clear()
