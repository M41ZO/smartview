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

from smartview.core.models import (
    HealthAssessment,
    HealthStatus,
    SmartError,
    SmartErrorKind,
    TemperatureAssessment,
    TemperatureLevel,
)
from smartview.core.temperature import temperature_ranges

NO_VALUE = "—"

ERROR_MESSAGES: dict[SmartErrorKind, str] = {
    SmartErrorKind.SMARTCTL_MISSING:
        "smartctl est introuvable. Installez smartmontools : sudo apt install smartmontools",
    SmartErrorKind.AUTH_CANCELLED:
        "Authentification annulée : les disques n'ont pas été relus.",
    SmartErrorKind.AUTH_DENIED:
        "Autorisation refusée par polkit : impossible de lire les données SMART.",
    SmartErrorKind.PERMISSION_DENIED:
        "Permission refusée à l'ouverture du disque (smartctl n'a pas les droits root).",
    SmartErrorKind.USB_BRIDGE_UNKNOWN:
        "Périphérique USB sans accès SMART : adaptateur USB non reconnu, même avec -d sat. "
        "C'est courant pour les clés USB et certains boîtiers externes.",
    SmartErrorKind.UNKNOWN_DEVICE_TYPE:
        "Type de disque non détecté par smartctl.",
    SmartErrorKind.DEVICE_NOT_FOUND:
        "Disque introuvable : il a peut-être été débranché.",
    SmartErrorKind.DEVICE_OPEN_FAILED:
        "Impossible d'ouvrir le disque.",
    SmartErrorKind.INVALID_OUTPUT:
        "Réponse de smartctl illisible.",
    SmartErrorKind.HELPER_REFUSED:
        "Requête refusée par smartview-helper (disque ou type non pris en charge).",
    SmartErrorKind.LAUNCH_FAILED:
        "Impossible de lancer pkexec. Le paquet pkexec (polkit) est-il installé ?",
    SmartErrorKind.TIMEOUT:
        "smartctl n'a pas répondu à temps.",
}


def describe_error(error: SmartError) -> str:
    return ERROR_MESSAGES.get(error.kind, error.kind.value)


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


COMMAND_NAMES = ("smartctl", "pkexec", "smartview-helper")


def sentence(text: str) -> str:
    """Majuscule initiale, sauf si la phrase commence par un nom de commande."""
    if not text or text.split(" ", 1)[0] in COMMAND_NAMES:
        return text
    return text[0].upper() + text[1:]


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
        self.detail_label.setText("\n".join(sentence(r) for r in shown))
        self.detail_label.setVisible(bool(shown))
        self.setToolTip("\n".join(reasons))
        self.setAccessibleName(f"État de santé : {style.label}")

        # Le sélecteur par objectName évite que le style ne fuie vers d'autres widgets.
        self.setStyleSheet(
            f"#healthIndicator {{ background-color: {style.background};"
            f" border-radius: 6px; border: none; }}"
            f"#healthIndicator QLabel {{ color: {style.foreground}; background: transparent; }}"
        )


class MessageBar(QFrame):
    """Bandeau d'information ou d'erreur, masqué quand il n'y a rien à dire.

    Fond : couleur d'état semi-transparente sur le fond du thème ; le texte
    garde la couleur du thème (lisible en clair comme en sombre).
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("messageBar")
        self.label = QLabel()
        self.label.setWordWrap(True)
        self.label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.addWidget(self.label)
        self.hide()

    def show_message(self, text: str, status: HealthStatus = HealthStatus.CAUTION,
                     details: str = "") -> None:
        color = QColor(STATUS_STYLES[status].background)
        self.setStyleSheet(
            f"#messageBar {{ background-color: rgba({color.red()}, {color.green()},"
            f" {color.blue()}, 70); border: 1px solid {color.name()}; border-radius: 4px; }}"
            f"#messageBar QLabel {{ background: transparent; }}")
        self.label.setText(text)
        self.setToolTip(details)
        self.show()

    def show_error(self, error: SmartError) -> None:
        self.show_message(describe_error(error), HealthStatus.BAD, error.detail)

    def clear(self) -> None:
        self.label.clear()
        self.setToolTip("")
        self.hide()


TEMPERATURE_LABELS: dict[TemperatureLevel, str] = {
    TemperatureLevel.NORMAL: "Normale",
    TemperatureLevel.WARM: "Chaude",
    TemperatureLevel.HOT: "Trop chaude",
}

# Couleurs reprises des états de santé ; « normale » garde le fond du thème
# (un fond bleu se confondrait avec l'état « Bon »).
TEMPERATURE_STYLES: dict[TemperatureLevel, StatusStyle] = {
    TemperatureLevel.WARM: STATUS_STYLES[HealthStatus.CAUTION],
    TemperatureLevel.HOT: STATUS_STYLES[HealthStatus.BAD],
}


def temperature_tooltip(assessment: TemperatureAssessment) -> str:
    """Plages appliquées, sous forme de liste lisible."""
    ranges = temperature_ranges(assessment.thresholds)
    lines = [f"Seuils pour un {assessment.profile} :"]
    lines += [f"• {TEMPERATURE_LABELS[level]} : {text}" for level, text in ranges.items()]
    lines.append("Indication seulement : la température ne change pas l'état de santé.")
    return "\n".join(lines)


class TemperatureDisplay(_Tile):
    """Température actuelle en grand ; fond jaune (chaude) ou rouge (trop chaude)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("Température", parent)
        self.setObjectName("temperatureDisplay")
        self._level = TemperatureLevel.UNKNOWN
        self.set_assessment(None)

    @property
    def level(self) -> TemperatureLevel:
        return self._level

    def set_assessment(self, assessment: TemperatureAssessment | None) -> None:
        """None : aucune donnée (disque non encore lu)."""
        level = assessment.level if assessment else TemperatureLevel.UNKNOWN
        self._level = level
        text = format_temperature(assessment.celsius if assessment else None)
        self.value_label.setText(text)

        label = TEMPERATURE_LABELS.get(level, "")
        shown = level in TEMPERATURE_STYLES  # le niveau n'est écrit que s'il alerte
        self.detail_label.setText(label if shown else "")
        self.detail_label.setVisible(shown)
        self.setToolTip(temperature_tooltip(assessment) if assessment else "")
        self.setAccessibleName(f"Température : {text}" + (f", {label.lower()}" if label else ""))

        style = TEMPERATURE_STYLES.get(level)
        if style is None:
            self.setStyleSheet("")  # fond neutre du thème
        else:
            self.setStyleSheet(
                f"#temperatureDisplay {{ background-color: {style.background};"
                f" border-radius: 6px; border: none; }}"
                f"#temperatureDisplay QLabel {{ color: {style.foreground};"
                f" background: transparent; }}")
