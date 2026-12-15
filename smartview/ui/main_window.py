"""Fenêtre principale : assemble le service, la rangée de disques et les pages.

Toute la lecture passe par SmartService (asynchrone) : la fenêtre ne fait
que réagir à ses signaux et n'attend jamais un processus, sauf à la
fermeture (attente bornée, fenêtre déjà masquée).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from PySide6.QtCore import QSettings, QTimer
from PySide6.QtGui import QAction, QCloseEvent, QKeySequence
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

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
from .widgets import (
    AppTitle,
    MessageBar,
    NeuComboBox,
    RefreshButton,
    ThemeButton,
    describe_error,
    muted,
)

# Erreurs qui signifient « ce disque n'est plus là » : il est retiré.
ABSENT_ERRORS = frozenset({SmartErrorKind.DEVICE_NOT_FOUND})

SHUTDOWN_WAIT_MS = 5000

# Rafraîchissement automatique : (minutes, libellé) ; 0 = désactivé.
AUTO_REFRESH_CHOICES: tuple[tuple[int, str], ...] = (
    (0, "Désactivé"),
    (1, "Toutes les minutes"),
    (5, "Toutes les 5 min"),
    (15, "Toutes les 15 min"),
    (60, "Toutes les heures"),
)
SETTINGS_AUTO_REFRESH = "auto_refresh_minutes"
THEME_SETTING = "theme"  # « system », « light » ou « dark »

# Après ces erreurs, le rafraîchissement automatique est suspendu jusqu'au
# prochain rafraîchissement manuel : sinon la fenêtre pkexec que
# l'utilisateur vient de refuser reviendrait à chaque intervalle.
PAUSING_ERRORS = frozenset({SmartErrorKind.AUTH_CANCELLED, SmartErrorKind.AUTH_DENIED})


@dataclass
class DiskState:
    disk: Disk
    report: SmartReport | None = None
    assessment: HealthAssessment | None = None
    error: SmartError | None = None


class MainWindow(QMainWindow):
    def __init__(self, service: SmartService, demo: bool = False,
                 settings: QSettings | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.service = service
        self.service.setParent(self)
        self.demo = demo
        self.settings = settings if settings is not None else QSettings()
        self.states: dict[str, DiskState] = {}
        self.pages: dict[str, DiskPage] = {}
        self._last_read: datetime | None = None
        self._next_read: datetime | None = None
        self.auto_paused = False

        self.setWindowTitle("SmartView — démo" if demo else "SmartView")
        self.resize(900, 680)

        # Barre d'outils
        # Sans icône du thème système : RefreshButton peint sa propre flèche.
        self.refresh_action = QAction("Rafraîchir", self)
        self.refresh_action.setShortcut(QKeySequence.StandardKey.Refresh)
        self.refresh_action.setToolTip("Relire l'état SMART de tous les disques (F5)")
        # triggered transmet un booléen « checked » : on ne le branche pas sur refresh().
        self.refresh_action.triggered.connect(lambda: self.refresh())

        self.auto_combo = NeuComboBox()
        self.auto_combo.setToolTip("Relire les disques automatiquement")
        for minutes, label in AUTO_REFRESH_CHOICES:
            self.auto_combo.addItem(label, minutes)
        self.auto_combo.setCurrentIndex(self._saved_auto_index())
        self.auto_combo.currentIndexChanged.connect(self._on_auto_changed)
        self.auto_timer = QTimer(self)
        self.auto_timer.setSingleShot(True)  # reprogrammé après chaque lecture
        self.auto_timer.timeout.connect(self._on_auto_timer)

        # Barre du haut : bouton en relief lié à l'action (F5, grisé pendant une
        # lecture), choix de l'intervalle dans une pastille en creux.
        self.addAction(self.refresh_action)  # raccourci actif dans toute la fenêtre
        self.refresh_button = RefreshButton()
        self.refresh_button.setDefaultAction(self.refresh_action)
        self.auto_box = QWidget()  # libellé discret + liste néomorphique
        auto_layout = QHBoxLayout(self.auto_box)
        auto_layout.setContentsMargins(8, 0, 0, 0)
        auto_layout.setSpacing(2)
        auto_layout.addWidget(muted(QLabel("Rafraîchissement automatique")))
        auto_layout.addWidget(self.auto_combo)
        top_bar = QHBoxLayout()
        top_bar.setSpacing(6)
        top_bar.addWidget(self.refresh_button)
        top_bar.addWidget(self.auto_box)
        top_bar.addStretch(1)
        # Choix du thème, discret : petit bouton rond à gauche du titre.
        self.theme_button = ThemeButton()
        self.theme_button.modeChanged.connect(
            lambda mode: self.settings.setValue(THEME_SETTING, mode))
        top_bar.addWidget(self.theme_button)
        self.title = AppTitle("SmartView")  # espace libre en haut à droite
        top_bar.addWidget(self.title)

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
        layout.setContentsMargins(10, 6, 10, 0)
        layout.setSpacing(2)
        layout.addLayout(top_bar)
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

    def refresh(self, manual: bool = True) -> None:
        """Relit tous les disques. Un rafraîchissement manuel lève la suspension."""
        if self.service.busy:
            return
        if manual:
            self.auto_paused = False
        self.auto_timer.stop()
        self.global_message.clear()
        self.service.refresh()

    # --- Rafraîchissement automatique ---------------------------------------------------

    @property
    def auto_minutes(self) -> int:
        return int(self.auto_combo.currentData())

    def _saved_auto_index(self) -> int:
        try:
            minutes = int(self.settings.value(SETTINGS_AUTO_REFRESH, 0))  # type: ignore[arg-type]
        except (TypeError, ValueError):
            minutes = 0
        values = [m for m, _ in AUTO_REFRESH_CHOICES]
        return values.index(minutes) if minutes in values else 0

    def _on_auto_changed(self, _index: int) -> None:
        self.settings.setValue(SETTINGS_AUTO_REFRESH, self.auto_minutes)
        self.auto_paused = False  # choix explicite de l'utilisateur
        self._schedule_auto_refresh()

    def _schedule_auto_refresh(self) -> None:
        self.auto_timer.stop()
        self._next_read = None
        if self.auto_minutes and not self.auto_paused and not self.service.busy:
            self.auto_timer.start(self.auto_minutes * 60_000)
            self._next_read = datetime.now() + timedelta(minutes=self.auto_minutes)
        self._update_status()

    def _on_auto_timer(self) -> None:
        if not self.auto_paused:
            self.refresh(manual=False)

    # --- Réactions au service --------------------------------------------------------

    def _on_busy(self, busy: bool) -> None:
        self.refresh_action.setEnabled(not busy)
        if busy:
            self.auto_timer.stop()
            self.status_label.setText("Lecture des disques…")
        else:
            self._last_read = datetime.now()
            self._schedule_auto_refresh()

    def _update_status(self) -> None:
        if self.service.busy:
            return
        parts = [f"Dernière lecture : {self._last_read:%H:%M:%S}"] if self._last_read else []
        if self._next_read is not None:
            parts.append(f"prochaine vers {self._next_read:%H:%M}")
        elif self.auto_paused and self.auto_minutes:
            parts.append("rafraîchissement automatique suspendu")
        self.status_label.setText(" · ".join(parts))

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
            self._update_disk(disk.path)
        # Disques connus absents de ce scan : retirés.
        for path in [p for p in self.states if p not in seen]:
            self._remove_disk(path)
        self._ensure_selection()

    def _on_report(self, disk: Disk, report: SmartReport) -> None:
        state = self.states.get(disk.path)
        if state is None:  # rapport tardif d'un disque inconnu : ignoré
            return
        state.report = report
        state.assessment = assess(report)
        state.error = None
        self._update_disk(disk.path)

    def _on_failed(self, disk: Disk | None, error: SmartError) -> None:
        if disk is None or error.kind in GLOBAL_ERRORS:
            self.global_message.show_error(error)
            if error.kind in PAUSING_ERRORS and self.auto_minutes:
                self.auto_paused = True
                self.global_message.label.setText(
                    describe_error(error) + "\nRafraîchissement automatique suspendu : "
                    "cliquez sur Rafraîchir pour reprendre.")
            return
        state = self.states.get(disk.path)
        if state is None:
            return
        if error.kind in ABSENT_ERRORS:  # débranché entre le scan et la lecture
            self._remove_disk(disk.path)
            self._ensure_selection()
            return
        state.error = error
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
                            model=state.report.model if state.report else "")

    def _remove_disk(self, path: str) -> None:
        """Retire un disque disparu : bouton, page et état."""
        self.states.pop(path, None)
        page = self.pages.pop(path, None)
        if page is not None:
            self.stack.removeWidget(page)
            page.deleteLater()
        self.selector.remove(path)

    def _ensure_selection(self) -> None:
        """Un disque est toujours sélectionné s'il en reste ; sinon, message d'attente."""
        if self.selector.current() in self.pages:
            return
        first = next(iter(self.selector.paths()), None)
        if first is not None:
            self.selector.select(first)
        else:
            self.stack.setCurrentWidget(self.placeholder)

    def _show_disk(self, path: str) -> None:
        page = self.pages.get(path)
        if page is not None:
            self.stack.setCurrentWidget(page)

    # --- Fermeture -----------------------------------------------------------------------

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802 (API Qt)
        # On masque d'abord : l'attente éventuelle de smartctl (root) est invisible.
        self.auto_timer.stop()
        self.hide()
        self.service.shutdown(SHUTDOWN_WAIT_MS)
        event.accept()
