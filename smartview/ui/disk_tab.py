"""Rangée de boutons de disques (en haut) et page de détail d'un disque.

DiskSelector : un bouton par disque, avec pastille d'état, température et
chemin, pour voir l'état de tous les disques d'un coup d'œil. Un disque
absent du dernier scan reste affiché, grisé.

DiskPage : état, température, identité et tableau des attributs d'un disque.
Chaque disque a sa propre page (et donc son propre tableau), ce qui conserve
la sélection et le défilement de chacun.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter
from PySide6.QtWidgets import (
    QButtonGroup,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from smartview.core.models import HealthAssessment, HealthStatus, SmartError, SmartReport
from smartview.core.temperature import assess_temperature

from .attributes_table import AttributesTable
from .theme import NeuSurface, current
from .widgets import (
    NO_VALUE,
    STATUS_STYLES,
    HealthIndicator,
    MessageBar,
    NeuButton,
    TemperatureDisplay,
    format_capacity,
    format_count,
    format_temperature,
    muted,
)


TILE_WIDTH = 260  # face de 240 px + marges des ombres


class DiskButton(NeuButton):
    """Bouton d'un disque : pastille d'état, état + température, chemin.

    En relief au repos, en creux quand il est sélectionné. Un disque disparu
    n'a plus de bouton (voir MainWindow._remove_disk).
    """

    RADIUS = 14
    PADDING = (14, 8)
    DOT = 10

    def __init__(self, path: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.path = path
        self.setCheckable(True)
        self._status: HealthStatus | None = None
        self.update_state(None, None)

    @property
    def status(self) -> HealthStatus | None:
        return self._status

    def update_state(self, status: HealthStatus | None, temperature: int | None,
                     model: str = "") -> None:
        self._status = status
        label = STATUS_STYLES[status].label if status else NO_VALUE
        temp = format_temperature(temperature) if temperature is not None else ""
        self.setText(f"{label}  {temp}".rstrip() + f"\n{self.path}")
        self.setToolTip(f"{model}\n{self.path}" if model else self.path)
        self.updateGeometry()
        self.update()

    def _lines(self) -> tuple[str, str]:
        first, _, second = self.text().partition("\n")
        return first, second

    def _bold_font(self) -> QFont:
        font = QFont(self.font())
        font.setBold(True)
        return font

    def content_size(self) -> QSize:
        first, second = self._lines()
        bold, metrics = QFontMetrics(self._bold_font()), self.fontMetrics()
        width = max(bold.horizontalAdvance(first), metrics.horizontalAdvance(second))
        return QSize(self.DOT + 10 + width + 4, 2 * metrics.height() + 2)

    def paint_content(self, painter: QPainter, face: QRectF, color: QColor) -> None:
        theme = current()
        first, second = self._lines()
        horizontal, _ = self.PADDING
        x = face.left() + horizontal
        dot = QColor(STATUS_STYLES[self._status or HealthStatus.UNKNOWN].background)
        if not self.isEnabled():
            dot.setAlpha(110)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(dot)
        painter.drawEllipse(QRectF(x, face.center().y() - self.DOT / 2, self.DOT, self.DOT))

        text_x = x + self.DOT + 10
        line = self.fontMetrics().height()
        top = face.center().y() - line - 1
        painter.setFont(self._bold_font() if self.isChecked() else self.font())
        painter.setPen(color)
        painter.drawText(QRectF(text_x, top, face.right() - text_x, line),
                         int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), first)
        painter.setFont(self.font())
        painter.setPen(QColor(theme.muted))
        painter.drawText(QRectF(text_x, top + line + 2, face.right() - text_x, line),
                         int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), second)


class DiskSelector(QScrollArea):
    """Rangée horizontale de DiskButton, défilante s'il y a beaucoup de disques."""

    currentChanged = Signal(str)  # chemin du disque choisi

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        content = QWidget()
        self._layout = QHBoxLayout(content)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.addStretch(1)
        self.setWidget(content)

        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._group.buttonToggled.connect(self._on_toggled)
        self._buttons: dict[str, DiskButton] = {}

        # Hauteur fixe : une rangée de boutons + la barre de défilement éventuelle.
        row = DiskButton("/dev/sdX").sizeHint().height()
        self.setFixedHeight(row + self.horizontalScrollBar().sizeHint().height() + 4)

    def button(self, path: str) -> DiskButton | None:
        return self._buttons.get(path)

    def paths(self) -> list[str]:
        return list(self._buttons)

    def ensure(self, path: str) -> DiskButton:
        button = self._buttons.get(path)
        if button is None:
            button = DiskButton(path)
            self._buttons[path] = button
            self._group.addButton(button)
            self._layout.insertWidget(self._layout.count() - 1, button)  # avant le stretch
        return button

    def remove(self, path: str) -> None:
        """Retire le bouton d'un disque disparu."""
        button = self._buttons.pop(path, None)
        if button is None:
            return
        self._group.removeButton(button)
        self._layout.removeWidget(button)
        button.hide()
        button.deleteLater()

    def current(self) -> str | None:
        checked = self._group.checkedButton()
        return checked.path if isinstance(checked, DiskButton) else None

    def select(self, path: str) -> None:
        button = self._buttons.get(path)
        if button is not None:
            button.setChecked(True)

    def _on_toggled(self, button: DiskButton, checked: bool) -> None:
        if checked:
            self.ensureWidgetVisible(button)  # rangée trop large : défiler jusqu'au disque
            self.currentChanged.emit(button.path)


class DiskPage(QWidget):
    """Détail d'un disque : bandeau d'erreur, état, température, identité, attributs."""

    FIELDS = (
        ("model", "Modèle"),
        ("serial", "Numéro de série"),
        ("firmware", "Firmware"),
        ("capacity", "Capacité"),
        ("interface", "Interface"),
        ("kind", "Type"),
        ("hours", "Heures de fonctionnement"),
        ("cycles", "Nombre de démarrages"),
    )

    def __init__(self, path: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.path = path
        self.message = MessageBar()
        self.health = HealthIndicator()
        self.temperature = TemperatureDisplay()
        self.table = AttributesTable()

        # Carte « identité » en relief : libellés en couleur secondaire.
        self.values: dict[str, QLabel] = {}
        self.info_card = NeuSurface(padding=(20, 14))
        form = QFormLayout(self.info_card)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setHorizontalSpacing(18)
        form.setVerticalSpacing(7)
        for key, label in (("path", "Périphérique"), *self.FIELDS):
            value = QLabel(path if key == "path" else NO_VALUE)
            value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self.values[key] = value
            form.addRow(muted(QLabel(label)), value)

        # Tableau des attributs dans un panneau en creux.
        self.table_well = NeuSurface(inset=True, padding=(10, 8))
        QVBoxLayout(self.table_well).addWidget(self.table)

        # Largeur fixe : la colonne ne bouge pas selon la longueur des raisons.
        for tile in (self.health, self.temperature):
            tile.setFixedWidth(TILE_WIDTH)
        tiles = QVBoxLayout()
        tiles.addWidget(self.health)
        tiles.addWidget(self.temperature)
        tiles.addStretch(1)

        top = QHBoxLayout()
        top.setSpacing(4)
        top.addLayout(tiles)
        top.addWidget(self.info_card, 1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        layout.addWidget(self.message)
        layout.addLayout(top)
        layout.addWidget(self.table_well, 1)

    def set_report(self, report: SmartReport, assessment: HealthAssessment) -> None:
        self.health.set_assessment(assessment)
        self.temperature.set_assessment(assess_temperature(report))
        values = {
            "model": report.model, "serial": report.serial, "firmware": report.firmware,
            "capacity": format_capacity(report.capacity_bytes),
            "interface": report.interface,
            "kind": report.kind.value if report.kind.value != "?" else "",
            "hours": format_count(report.power_on_hours, "h"),
            "cycles": format_count(report.power_cycles),
        }
        for key, text in values.items():
            self.values[key].setText(text or NO_VALUE)
        self.table.set_attributes(report.attributes, assessment.attribute_issues)

    def set_error(self, error: SmartError | None, stale: bool = False) -> None:
        """Affiche (ou efface) l'erreur de la dernière lecture de ce disque.

        stale : des données d'une lecture précédente restent affichées.
        """
        if error is None:
            self.message.clear()
            return
        self.message.show_error(error)
        if not stale:  # rien n'a jamais été lu : état « Inconnu », comme le bouton
            self.health.set_assessment(HealthAssessment(HealthStatus.UNKNOWN))
        if stale:
            self.message.label.setText(self.message.label.text()
                                       + "\nLes données affichées datent de la lecture précédente.")
