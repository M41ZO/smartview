"""Petits widgets réutilisables : indicateur d'état coloré et affichage de la température.

Les couleurs d'état sont fixes (elles portent un sens) et chaque fond est
associé à une couleur de texte assurant un contraste suffisant, en thème
clair comme en thème sombre. Le reste suit la palette du système (Breeze,
Adwaita…).
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QFrame, QLabel, QSizePolicy, QVBoxLayout, QWidget

from smartview.core.models import HealthAssessment, HealthStatus

NO_VALUE = "—"


@dataclass(frozen=True)
class StatusStyle:
    label: str
    background: str
    foreground: str


STATUS_STYLES: dict[HealthStatus, StatusStyle] = {
    HealthStatus.GOOD: StatusStyle("Bon", "#1f6fc5", "#ffffff"),
    HealthStatus.CAUTION: StatusStyle("Attention", "#f2c230", "#1a1a1a"),
    HealthStatus.BAD: StatusStyle("Mauvais", "#c62828", "#ffffff"),
    HealthStatus.UNKNOWN: StatusStyle("Inconnu", "#6b7280", "#ffffff"),
}


# --------------------------------------------------------------------------
# Mise en forme des valeurs (fonctions pures, testées)
# --------------------------------------------------------------------------

def _group_thousands(value: int) -> str:
    """7371 -> « 7 371 » (espace fine insécable, usage français)."""
    return f"{value:,}".replace(",", " ")


def format_capacity(size_bytes: int | None) -> str:
    """Capacité en unités décimales, comme sur l'étiquette du disque : 256,1 Go."""
    if not size_bytes:
        return NO_VALUE
    for unit, factor in (("To", 10**12), ("Go", 10**9), ("Mo", 10**6)):
        if size_bytes >= factor:
            return f"{size_bytes / factor:.1f}".replace(".", ",") + f" {unit}"
    return f"{_group_thousands(size_bytes)} o"


def format_count(value: int | None, unit: str = "") -> str:
    if value is None:
        return NO_VALUE
    text = _group_thousands(value)
    return f"{text} {unit}" if unit else text


def format_temperature(celsius: int | None) -> str:
    return NO_VALUE if celsius is None else f"{celsius} °C"


def status_icon(status: HealthStatus, size: int = 14) -> QIcon:
    """Pastille ronde de la couleur de l'état (boutons de disques, listes)."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(STATUS_STYLES[status].background))
    painter.drawEllipse(1, 1, size - 2, size - 2)
    painter.end()
    return QIcon(pixmap)


# --------------------------------------------------------------------------
# Widgets
# --------------------------------------------------------------------------

class _Tile(QFrame):
    """Bloc « titre / grande valeur / détail », base des deux indicateurs."""

    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setMinimumWidth(170)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)

        self.title_label = QLabel(title)
        self.value_label = QLabel(NO_VALUE)
        self.detail_label = QLabel()
        for label in (self.title_label, self.value_label, self.detail_label):
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.detail_label.setWordWrap(True)
        self.detail_label.hide()

        big = QFont(self.value_label.font())
        big.setPointSizeF(big.pointSizeF() * 2.2)
        big.setBold(True)
        self.value_label.setFont(big)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.addWidget(self.title_label)
        # Les stretchs gardent la valeur centrée, que le détail soit visible ou non.
        layout.addStretch(1)
        layout.addWidget(self.value_label)
        layout.addWidget(self.detail_label)
        layout.addStretch(1)


class HealthIndicator(_Tile):
    """Grand bloc coloré : Bon / Attention / Mauvais / Inconnu, avec les raisons."""

    MAX_VISIBLE_REASONS = 3

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("État de santé", parent)
        self.setObjectName("healthIndicator")
        self._status = HealthStatus.UNKNOWN
        self.set_assessment(None)

    @property
    def status(self) -> HealthStatus:
        return self._status

    def set_assessment(self, assessment: HealthAssessment | None) -> None:
        """None : aucune donnée (disque non encore lu)."""
        status = assessment.status if assessment else HealthStatus.UNKNOWN
        reasons = assessment.reasons if assessment else ()
        style = STATUS_STYLES[status]
        self._status = status

        self.value_label.setText(style.label if assessment else NO_VALUE)
        shown = list(reasons[: self.MAX_VISIBLE_REASONS])
        if len(reasons) > len(shown):
            shown.append(f"… et {len(reasons) - len(shown)} autre(s)")
        self.detail_label.setText("\n".join(r[:1].upper() + r[1:] for r in shown))
        self.detail_label.setVisible(bool(shown))
        self.setToolTip("\n".join(reasons))
        self.setAccessibleName(f"État de santé : {style.label}")

        # Le sélecteur par objectName évite que le style ne fuie vers d'autres widgets.
        self.setStyleSheet(
            f"#healthIndicator {{ background-color: {style.background};"
            f" border-radius: 6px; border: none; }}"
            f"#healthIndicator QLabel {{ color: {style.foreground}; background: transparent; }}"
        )


class TemperatureDisplay(_Tile):
    """Température actuelle en grand, sur le fond neutre du thème."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("Température", parent)
        self.set_temperature(None)

    def set_temperature(self, celsius: int | None) -> None:
        text = format_temperature(celsius)
        self.value_label.setText(text)
        self.setAccessibleName(f"Température : {text}")
