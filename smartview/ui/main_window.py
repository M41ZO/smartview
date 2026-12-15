"""Fenêtre principale : assemble le service, la rangée de disques et les pages.

Toute la lecture passe par SmartService (asynchrone) : la fenêtre ne fait
que réagir à ses signaux et n'attend jamais un processus, sauf à la
fermeture (attente bornée, fenêtre déjà masquée).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from PySide6.QtCore import QTimer
from PySide6.QtGui import QAction, QCloseEvent, QIcon, QKeySequence
from PySide6.QtWidgets import QLabel, QMainWindow, QStackedWidget, QToolBar, QVBoxLayout, QWidget

from smartview.core.health import assess
from smartview.core.models import (
    Disk,
    HealthAssessment,
    HealthStatus,
    SmartError,
    SmartErrorKind,
    SmartReport,
)

from .disk_tab import DiskPage, DiskSelector
from .smart_service import GLOBAL_ERRORS, SmartService
from .widgets import MessageBar, describe_error

# Erreurs qui signifient « ce disque n'est plus là » : bouton grisé.
ABSENT_ERRORS = frozenset({SmartErrorKind.DEVICE_NOT_FOUND})

SHUTDOWN_WAIT_MS = 5000


@dataclass
class DiskState:
    disk: Disk
    report: SmartReport | None = None
    assessment: HealthAssessment | None = None
    error: SmartError | None = None
    present: bool = True


class MainWindow(QMainWindow):
    def __init__(self, service: SmartService, demo: bool = False,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.service = service
        self.service.setParent(self)
        self.demo = demo
        self.states: dict[str, DiskState] = {}
        self.pages: dict[str, DiskPage] = {}

        self.setWindowTitle("SmartView — démo" if demo else "SmartView")
        self.resize(900, 680)

        # Barre d'outils
        self.refresh_action = QAction(QIcon.fromTheme("view-refresh"), "Rafraîchir", self)
        self.refresh_action.setShortcut(QKeySequence.StandardKey.Refresh)
        self.refresh_action.setToolTip("Relire l'état SMART de tous les disques (F5)")
        self.refresh_action.triggered.connect(self.refresh)
        toolbar = QToolBar("Actions", self)
        toolbar.setObjectName("mainToolBar")
        toolbar.setMovable(False)
        toolbar.addAction(self.refresh_action)
        self.addToolBar(toolbar)

        # Contenu
        self.global_message = MessageBar()
        self.demo_message = MessageBar()
        if demo:
            self.demo_message.show_message(
                "Mode démo : données lues depuis des fichiers d'exemple, "
                "aucun disque réel n'est interrogé.", HealthStatus.GOOD)
        self.selector = DiskSelector()
        self.selector.currentChanged.connect(self._show_disk)
        self.stack = QStackedWidget()
        self.placeholder = QLabel("Aucun disque lu pour l'instant.")
        self.placeholder.setEnabled(False)
        self.stack.addWidget(self.placeholder)

        central = QWidget()
        layout = QVBoxLayout(central)
        layout.addWidget(self.demo_message)
        layout.addWidget(self.global_message)
        layout.addWidget(self.selector)
        layout.addWidget(self.stack, 1)
        self.setCentralWidget(central)

        self.status_label = QLabel()
        self.statusBar().addWidget(self.status_label, 1)

        service.scanFinished.connect(self._on_scan)
        service.reportReady.connect(self._on_report)
        service.failed.connect(self._on_failed)
        service.busyChanged.connect(self._on_busy)

    # --- Actions ------------------------------------------------------------------

    def start(self) -> None:
        """Première lecture, lancée une fois la fenêtre affichée."""
        QTimer.singleShot(0, self.refresh)

    def refresh(self) -> None:
        if self.service.busy:
            return
        self.global_message.clear()
        self.service.refresh()

    # --- Réactions au service --------------------------------------------------------

    def _on_busy(self, busy: bool) -> None:
        self.refresh_action.setEnabled(not busy)
        if busy:
            self.status_label.setText("Lecture des disques…")
        else:
            self.status_label.setText(f"Dernière lecture : {datetime.now():%H:%M:%S}")

    def _on_scan(self, disks: list[Disk]) -> None:
        seen = {disk.path for disk in disks}
        for disk in disks:
            state = self.states.get(disk.path)
            if state is None:
                self.states[disk.path] = DiskState(disk)
                page = DiskPage(disk.path)
                self.pages[disk.path] = page
                self.stack.addWidget(page)
            else:
                state.disk = disk
                state.present = True
                if state.error is not None and state.error.kind in ABSENT_ERRORS:
                    state.error = None  # le disque est revenu
            self._update_disk(disk.path)
        # Disques connus absents de ce scan : grisés, avec un message.
        for path, state in self.states.items():
            if path not in seen and state.present:
                state.present = False
                state.error = SmartError(SmartErrorKind.DEVICE_NOT_FOUND,
                                         "absent du dernier scan")
                self._update_disk(path)
        if self.selector.current() is None:
            first = next((d.path for d in disks), None)
            if first is not None:
                self.selector.select(first)

    def _on_report(self, disk: Disk, report: SmartReport) -> None:
        state = self.states.get(disk.path)
        if state is None:  # rapport tardif d'un disque inconnu : ignoré
            return
        state.report = report
        state.assessment = assess(report)
        state.error = None
        state.present = True
        self._update_disk(disk.path)

    def _on_failed(self, disk: Disk | None, error: SmartError) -> None:
        if disk is None or error.kind in GLOBAL_ERRORS:
            self.global_message.show_error(error)
            self.status_label.setText(describe_error(error))
            return
        state = self.states.get(disk.path)
        if state is None:
            return
        state.error = error
        if error.kind in ABSENT_ERRORS:
            state.present = False
        self._update_disk(disk.path)

    # --- Affichage ---------------------------------------------------------------------

    def _update_disk(self, path: str) -> None:
        state = self.states[path]
        page = self.pages[path]
        if state.report is not None and state.assessment is not None:
            page.set_report(state.report, state.assessment)
        page.set_error(state.error, stale=state.report is not None)

        status = state.assessment.status if state.assessment else None
        if state.error is not None and state.report is None:
            status = HealthStatus.UNKNOWN
        button = self.selector.ensure(path)
        button.update_state(status,
                            state.report.temperature_c if state.report else None,
                            present=state.present,
                            model=state.report.model if state.report else "")

    def _show_disk(self, path: str) -> None:
        page = self.pages.get(path)
        if page is not None:
            self.stack.setCurrentWidget(page)

    # --- Fermeture -----------------------------------------------------------------------

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802 (API Qt)
        # On masque d'abord : l'attente éventuelle de smartctl (root) est invisible.
        self.hide()
        self.service.shutdown(SHUTDOWN_WAIT_MS)
        event.accept()
