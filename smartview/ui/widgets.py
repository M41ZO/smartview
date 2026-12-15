"""Petits widgets réutilisables : cartes d'état et de température, bandeaux.

Style néomorphique (theme.py) : cartes neutres en relief, état et
température signalés par une pastille et un texte de couleur. Les couleurs
de texte dépendent du thème (contraste vérifié) ; les pastilles et les
fonds de lignes surlignées utilisent STATUS_STYLES.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QObject,
    QPointF,
    QRectF,
    QSize,
    Qt,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import (
    QActionGroup,
    QColor,
    QContextMenuEvent,
    QEnterEvent,
    QFocusEvent,
    QFont,
    QFontDatabase,
    QFontMetrics,
    QIcon,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QListView,
    QMenu,
    QSizePolicy,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from smartview.core.models import (
    HealthAssessment,
    HealthStatus,
    SmartError,
    SmartErrorKind,
    TemperatureAssessment,
    TemperatureLevel,
)
from smartview.core.temperature import temperature_ranges

from .theme import MODES as THEME_MODES
from .theme import (
    SHADOW_MARGIN,
    HoverAnimator,
    NeuSurface,
    current,
    notifier,
    paint_hover,
    paint_surface,
)
from .theme import mode as theme_mode
from .theme import set_mode as set_theme_mode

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
# Widgets (style néomorphique : voir theme.py)
# --------------------------------------------------------------------------

class StatusDot(QWidget):
    """Pastille de couleur (état, niveau de température, type de message)."""

    def __init__(self, size: int = 12, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._color = QColor(STATUS_STYLES[HealthStatus.UNKNOWN].background)

    @property
    def color(self) -> str:
        return self._color.name()

    def set_color(self, color: str) -> None:
        self._color = QColor(color)
        self.update()

    def paintEvent(self, _event: object) -> None:  # noqa: N802 (API Qt)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._color)
        painter.drawEllipse(self.rect().adjusted(1, 1, -1, -1))
        painter.end()


def muted(label: QLabel) -> QLabel:
    """Texte secondaire : suit la palette (rôle PlaceholderText), sans feuille de style."""
    label.setForegroundRole(QPalette.ColorRole.PlaceholderText)
    return label


class _Tile(NeuSurface):
    """Carte en relief « titre / pastille + grande valeur / détail »."""

    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent=parent)
        self.setMinimumWidth(170)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)

        self.title_label = muted(QLabel(title.upper()))
        small = QFont(self.title_label.font())
        small.setPointSizeF(small.pointSizeF() * 0.85)
        small.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 108)
        self.title_label.setFont(small)
        self.dot = StatusDot(14)
        self.value_label = QLabel(NO_VALUE)
        self.detail_label = QLabel()
        for label in (self.title_label, self.detail_label):
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.detail_label.setWordWrap(True)
        self.detail_label.hide()

        big = QFont(self.value_label.font())
        big.setPointSizeF(big.pointSizeF() * 2.2)
        big.setBold(True)
        self.value_label.setFont(big)

        value_row = QHBoxLayout()
        value_row.setSpacing(10)
        value_row.addStretch(1)
        value_row.addWidget(self.dot, 0, Qt.AlignmentFlag.AlignVCenter)
        value_row.addWidget(self.value_label)
        value_row.addStretch(1)

        layout = QVBoxLayout(self)
        layout.addWidget(self.title_label)
        # Les stretchs gardent la valeur centrée, que le détail soit visible ou non.
        layout.addStretch(1)
        layout.addLayout(value_row)
        layout.addWidget(self.detail_label)
        layout.addStretch(1)
        notifier().changed.connect(self._restyle)

    def _set_value_color(self, color: str | None) -> None:
        """Couleur du texte de la valeur ; None : couleur secondaire du thème."""
        # Piège Qt : « color » dans une feuille de style règle aussi le rôle
        # PlaceholderText, mais à 50 % de transparence. Le texte coloré doit donc
        # reprendre le rôle normal (WindowText), sinon il paraît délavé.
        self.value_label.setStyleSheet(f"color: {color};" if color else "")
        if color is None:
            muted(self.value_label)
        else:
            self.value_label.setForegroundRole(QPalette.ColorRole.WindowText)

    def value_color(self) -> str | None:
        sheet = self.value_label.styleSheet()
        return sheet.removeprefix("color: ").removesuffix(";") if sheet else None

    def _restyle(self) -> None:
        raise NotImplementedError


class HealthIndicator(_Tile):
    """Carte d'état : pastille + Bon / Attention / Mauvais / Inconnu, et les raisons."""

    MAX_VISIBLE_REASONS = 3

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("État de santé", parent)
        self._status = HealthStatus.UNKNOWN
        self._has_data = False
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
        self._has_data = assessment is not None

        self.value_label.setText(style.label if assessment else NO_VALUE)
        shown = list(reasons[: self.MAX_VISIBLE_REASONS])
        if len(reasons) > len(shown):
            shown.append(f"… et {len(reasons) - len(shown)} autre(s)")
        self.detail_label.setText("\n".join(sentence(r) for r in shown))
        self.detail_label.setVisible(bool(shown))
        self.setToolTip("\n".join(reasons))
        self.setAccessibleName(f"État de santé : {style.label}")
        self._restyle()

    def _restyle(self) -> None:
        self.dot.setVisible(self._has_data)
        self.dot.set_color(STATUS_STYLES[self._status].background)
        self._set_value_color(current().status_text[self._status] if self._has_data else None)


class MessageBar(NeuSurface):
    """Bandeau en creux, avec une pastille de couleur ; masqué s'il n'y a rien à dire."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(inset=True, radius=14, padding=(14, 8), parent=parent)
        self.dot = StatusDot(10)
        self.label = QLabel()
        self.label.setWordWrap(True)
        self.label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout = QHBoxLayout(self)
        layout.setSpacing(10)
        layout.addWidget(self.dot, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self.label, 1)
        self._status = HealthStatus.UNKNOWN
        self.hide()

    @property
    def status(self) -> HealthStatus:
        return self._status

    def show_message(self, text: str, status: HealthStatus = HealthStatus.CAUTION,
                     details: str = "") -> None:
        self._status = status
        self.dot.set_color(STATUS_STYLES[status].background)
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

# Pastilles : vert (normale), jaune (chaude), rouge (trop chaude).
TEMPERATURE_DOTS: dict[TemperatureLevel, str] = {
    TemperatureLevel.NORMAL: "#2fb380",
    TemperatureLevel.WARM: STATUS_STYLES[HealthStatus.CAUTION].background,
    TemperatureLevel.HOT: STATUS_STYLES[HealthStatus.BAD].background,
}


def temperature_tooltip(assessment: TemperatureAssessment) -> str:
    """Plages appliquées, sous forme de liste lisible."""
    ranges = temperature_ranges(assessment.thresholds)
    lines = [f"Seuils pour un {assessment.profile} :"]
    lines += [f"• {TEMPERATURE_LABELS[level]} : {text}" for level, text in ranges.items()]
    lines.append("Indication seulement : la température ne change pas l'état de santé.")
    return "\n".join(lines)


class TemperatureDisplay(_Tile):
    """Carte de température : valeur et niveau en vert, jaune ou rouge."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("Température", parent)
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
        self.detail_label.setText(label)
        self.detail_label.setVisible(bool(label))
        self.setToolTip(temperature_tooltip(assessment) if assessment else "")
        self.setAccessibleName(f"Température : {text}" + (f", {label.lower()}" if label else ""))
        self._restyle()

    def _restyle(self) -> None:
        known = self._level in TEMPERATURE_DOTS
        self.dot.setVisible(known)
        if known:
            self.dot.set_color(TEMPERATURE_DOTS[self._level])
        color = current().temperature_text[self._level] if known else None
        self._set_value_color(color)
        self.detail_label.setStyleSheet(f"color: {color};" if color else "")


class NeuButton(QToolButton):
    """Bouton néomorphique : en relief, en creux quand enfoncé ou sélectionné,
    plat et grisé quand désactivé. Les sous-classes dessinent leur contenu."""

    RADIUS = 16
    PADDING = (16, 8)  # horizontal, vertical (sur la face)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        # Focus au clavier seulement (Tab) : l'anneau de focus n'apparaît pas
        # après un simple clic de souris.
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        notifier().changed.connect(self.update)
        self.hover = HoverAnimator(self)
        self.hover.changed.connect(self.update)
        self._keyboard_focus = False

    def enterEvent(self, event: QEnterEvent) -> None:  # noqa: N802 (API Qt)
        super().enterEvent(event)
        self.hover.set_hovered(True)

    def leaveEvent(self, event: QEvent) -> None:  # noqa: N802 (API Qt)
        super().leaveEvent(event)
        self.hover.set_hovered(False)

    # Anneau de focus seulement pour un focus venu du clavier : à l'ouverture
    # d'une fenêtre, Qt donne le focus au premier bouton (ActiveWindowFocusReason),
    # ce qui ne doit pas afficher d'anneau.
    KEYBOARD_REASONS = (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason,
                        Qt.FocusReason.ShortcutFocusReason)

    def focusInEvent(self, event: QFocusEvent) -> None:  # noqa: N802 (API Qt)
        super().focusInEvent(event)
        self._keyboard_focus = event.reason() in self.KEYBOARD_REASONS
        self.update()

    def focusOutEvent(self, event: QFocusEvent) -> None:  # noqa: N802 (API Qt)
        super().focusOutEvent(event)
        self._keyboard_focus = False
        self.update()

    def shows_focus_ring(self) -> bool:
        return self.hasFocus() and self._keyboard_focus

    def face(self) -> QRectF:
        return QRectF(self.rect()).adjusted(SHADOW_MARGIN, SHADOW_MARGIN,
                                            -SHADOW_MARGIN, -SHADOW_MARGIN)

    def is_pressed(self) -> bool:
        return self.isDown() or self.isChecked()

    def content_size(self) -> QSize:
        metrics = self.fontMetrics()
        icon = 0 if self.icon().isNull() else 18 + 8
        return QSize(icon + metrics.horizontalAdvance(self.text()), max(metrics.height(), 18))

    def sizeHint(self) -> QSize:  # noqa: N802 (API Qt)
        content = self.content_size()
        horizontal, vertical = self.PADDING
        return QSize(content.width() + 2 * (SHADOW_MARGIN + horizontal),
                     content.height() + 2 * (SHADOW_MARGIN + vertical))

    def minimumSizeHint(self) -> QSize:  # noqa: N802 (API Qt)
        return self.sizeHint()

    def paintEvent(self, _event: object) -> None:  # noqa: N802 (API Qt)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        theme = current()
        face = self.face()
        if self.isEnabled():
            paint_surface(painter, self, self.RADIUS, inset=self.is_pressed())
            paint_hover(painter, face, self.RADIUS, self.hover.progress)
        if self.shows_focus_ring():
            painter.setPen(QPen(QColor(theme.accent), 1.5))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(face.adjusted(1, 1, -1, -1), self.RADIUS, self.RADIUS)
        self.paint_content(painter, face, QColor(theme.text if self.isEnabled() else theme.muted))
        painter.end()

    def paint_content(self, painter: QPainter, face: QRectF, color: QColor) -> None:
        """Contenu par défaut : icône éventuelle + texte, centrés."""
        content = self.content_size()
        x = face.center().x() - content.width() / 2
        if not self.icon().isNull():
            mode = QIcon.Mode.Normal if self.isEnabled() else QIcon.Mode.Disabled
            pixmap = self.icon().pixmap(18, 18, mode)
            painter.drawPixmap(round(x), round(face.center().y() - 9), pixmap)
            x += 18 + 8
        painter.setPen(color)
        painter.drawText(QRectF(x, face.top(), content.width(), face.height()),
                         int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                         self.text())


# Police du titre : UnifrakturMaguntia, livrée avec SmartView (SIL OFL 1.1,
# chargée par theme.load_bundled_fonts). Repli : police par défaut en gras.
TITLE_FONT_FAMILIES: tuple[str, ...] = ("UnifrakturMaguntia",)


def title_font(base: QFont, point_size: float = 30) -> QFont:
    font = QFont(base)
    available = set(QFontDatabase.families())
    family = next((f for f in TITLE_FONT_FAMILIES if f in available), None)
    if family is not None:
        font.setFamily(family)
        font.setBold(False)  # une seule graisse dessinée : pas de faux gras
    else:
        font.setBold(True)
    font.setPointSizeF(point_size)
    return font


class AppTitle(QWidget):
    """Nom de l'application, « gravé » : texte avec la double ombre du thème."""

    def __init__(self, text: str = "SmartView", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._text = text
        self.setFont(title_font(self.font()))
        self.setAccessibleName(text)
        notifier().changed.connect(self.update)

    def text(self) -> str:
        return self._text

    def sizeHint(self) -> QSize:  # noqa: N802 (API Qt)
        metrics = QFontMetrics(self.font())
        return QSize(metrics.horizontalAdvance(self._text) + 12, metrics.height() + 8)

    def minimumSizeHint(self) -> QSize:  # noqa: N802 (API Qt)
        return self.sizeHint()

    def paintEvent(self, _event: object) -> None:  # noqa: N802 (API Qt)
        theme = current()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        painter.setFont(self.font())
        rect = QRectF(self.rect()).adjusted(4, 0, -6, 0)
        align = int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        # Ombre légère (1 px) : les détails fins de la police restent nets.
        for color, delta in ((theme.light_shadow, -1.0), (theme.dark_shadow, 1.0)):
            painter.setPen(QColor(color))
            painter.drawText(rect.translated(delta, delta), align, self._text)
        painter.setPen(QColor(theme.text))
        painter.drawText(rect, align, self._text)
        painter.end()


class NeuMenu(QMenu):
    """Menu aux coins arrondis : fenêtre transparente hors de l'arrondi (sinon
    un fond carré reste visible derrière les coins)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        self.setWindowFlag(Qt.WindowType.NoDropShadowWindowHint, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)


THEME_MODE_LABELS = {
    "system": "automatique (suit le système)",
    "light": "clair",
    "dark": "sombre",
}


class ThemeButton(NeuButton):
    """Petit bouton rond du thème.

    Clic : bascule l'apparence (clair <-> sombre), en un seul clic quel que
    soit le mode de départ. Clic droit : menu Automatique / Clair / Sombre.
    Icône peinte selon le mode : demi-disque, soleil ou croissant.
    """

    RADIUS = 15
    PADDING = (7, 7)
    ICON = 16

    modeChanged = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAccessibleName("Thème")
        self.clicked.connect(self.toggle_appearance)
        notifier().changed.connect(self._refresh)
        self._refresh()

    def mode(self) -> str:
        return theme_mode()

    def content_size(self) -> QSize:
        return QSize(self.ICON, self.ICON)

    def toggle_appearance(self) -> None:
        """Passe à l'apparence opposée à celle affichée (mode forcé)."""
        self.choose("light" if current().name == "dark" else "dark")

    def choose(self, mode: str) -> None:
        app = QApplication.instance()
        if isinstance(app, QApplication):
            set_theme_mode(app, mode)
        self._refresh()
        self.modeChanged.emit(mode)

    def mode_menu(self) -> QMenu:
        """Menu du clic droit : les trois modes, le mode courant coché."""
        menu = NeuMenu(self)
        group = QActionGroup(menu)
        for mode in THEME_MODES:
            action = menu.addAction(THEME_MODE_LABELS[mode].capitalize())
            action.setCheckable(True)
            action.setChecked(mode == theme_mode())
            action.setData(mode)
            group.addAction(action)
            action.triggered.connect(lambda _checked=False, m=mode: self.choose(m))
        return menu

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:  # noqa: N802 (API Qt)
        self.mode_menu().exec(event.globalPos())

    def _refresh(self) -> None:
        other = "clair" if current().name == "dark" else "sombre"
        self.setToolTip(f"Thème : {THEME_MODE_LABELS[theme_mode()]}\n"
                        f"Clic : passer en {other}\n"
                        "Clic droit : automatique, clair ou sombre")
        self.update()

    def paint_content(self, painter: QPainter, face: QRectF, color: QColor) -> None:
        size = self.ICON
        box = QRectF(face.center().x() - size / 2, face.center().y() - size / 2, size, size)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        current_mode = theme_mode()
        if current_mode == "light":  # soleil : disque + 8 rayons
            core = box.adjusted(4.5, 4.5, -4.5, -4.5)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(color)
            painter.drawEllipse(core)
            painter.setPen(QPen(color, 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            center = box.center()
            for i in range(8):
                angle = i * math.pi / 4
                inner, outer = size * 0.36, size * 0.5
                painter.drawLine(
                    QPointF(center.x() + inner * math.cos(angle), center.y() + inner * math.sin(angle)),
                    QPointF(center.x() + outer * math.cos(angle), center.y() + outer * math.sin(angle)))
        elif current_mode == "dark":  # croissant : disque moins un disque décalé
            disc = QPainterPath()
            disc.addEllipse(box.adjusted(1, 1, -1, -1))
            bite = QPainterPath()
            bite.addEllipse(box.adjusted(1, 1, -1, -1).translated(size * 0.32, -size * 0.22))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.fillPath(disc.subtracted(bite), color)
        else:  # automatique : cercle dont la moitié gauche est pleine
            circle = box.adjusted(1, 1, -1, -1)
            painter.setPen(QPen(color, 1.5))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(circle)
            half = QPainterPath()
            half.moveTo(circle.center())
            half.arcTo(circle, 90, 180)
            half.closeSubpath()
            painter.fillPath(half, color)


class RefreshButton(NeuButton):
    """Bouton Rafraîchir : flèche circulaire peinte dans la couleur du texte.

    Pas d'icône du thème système : sa couleur ne suit pas la palette de
    SmartView et la flèche devenait indiscernable sur le fond.
    """

    ICON = 16
    SPIN_DURATION_MS = 600

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        # Un tour complet de la flèche à l'arrivée du curseur (sens de la pointe).
        self._spin = QVariantAnimation(self)
        self._spin.setDuration(self.SPIN_DURATION_MS)
        self._spin.setStartValue(0.0)
        self._spin.setEndValue(360.0)
        self._spin.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._spin.valueChanged.connect(self.update)
        self._spin.finished.connect(self.update)

    @property
    def arrow_angle(self) -> float:
        """Angle courant de la flèche (0 au repos), en degrés."""
        if self._spin.state() != QVariantAnimation.State.Running:
            return 0.0
        return float(self._spin.currentValue())

    def enterEvent(self, event: QEnterEvent) -> None:  # noqa: N802 (API Qt)
        super().enterEvent(event)
        if self.isEnabled() and self._spin.state() != QVariantAnimation.State.Running:
            self._spin.start()

    def content_size(self) -> QSize:
        metrics = self.fontMetrics()
        return QSize(self.ICON + 8 + metrics.horizontalAdvance(self.text()),
                     max(metrics.height(), self.ICON))

    def paint_content(self, painter: QPainter, face: QRectF, color: QColor) -> None:
        content = self.content_size()
        x = face.center().x() - content.width() / 2
        box = QRectF(x, face.center().y() - self.ICON / 2, self.ICON, self.ICON)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Rotation autour du centre de l'icône, dans le sens de la pointe
        # (sens trigonométrique, soit un angle négatif pour QPainter).
        painter.save()
        painter.translate(box.center())
        painter.rotate(-self.arrow_angle)
        painter.translate(-box.center())

        # Arc de 290°, puis pointe de flèche à son extrémité.
        ring = box.adjusted(2, 2, -2, -2)
        start, span = 60, 290  # degrés, sens trigonométrique (convention Qt)
        painter.setPen(QPen(color, 1.9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawArc(ring, start * 16, span * 16)
        end = math.radians(start + span)
        radius = ring.width() / 2
        cx, cy = ring.center().x(), ring.center().y()
        tip_base = QPointF(cx + radius * math.cos(end), cy - radius * math.sin(end))
        tangent = QPointF(-math.sin(end), -math.cos(end))   # sens de parcours de l'arc
        normal = QPointF(math.cos(end), -math.sin(end))     # vers l'extérieur
        head = QPainterPath()
        head.moveTo(tip_base + tangent * 3.6)
        head.lineTo(tip_base + normal * 3.4)
        head.lineTo(tip_base - normal * 3.4)
        head.closeSubpath()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.fillPath(head, color)
        painter.restore()

        painter.setPen(color)
        text_x = box.right() + 8
        painter.drawText(QRectF(text_x, face.top(), face.right() - text_x, face.height()),
                         int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                         self.text())


class _ComboItemDelegate(QStyledItemDelegate):
    """Lignes de la liste déroulante : plus hautes, survol arrondi, coche sur la
    valeur courante."""

    ROW_HEIGHT = 30
    CHECK = 14

    def __init__(self, combo: QComboBox) -> None:
        super().__init__(combo)
        self._combo = combo

    def sizeHint(self, option: QStyleOptionViewItem, index: object) -> QSize:  # noqa: N802
        size = super().sizeHint(option, index)  # type: ignore[arg-type]
        return QSize(size.width() + self.CHECK + 28, max(size.height(), self.ROW_HEIGHT))

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: object) -> None:
        theme = current()
        rect = QRectF(option.rect).adjusted(2, 1, -2, -1)  # type: ignore[attr-defined]
        state = option.state  # type: ignore[attr-defined]
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if state & (QStyle.StateFlag.State_MouseOver | QStyle.StateFlag.State_Selected):
            highlight = QColor(theme.accent)
            highlight.setAlpha(46)
            path = QPainterPath()
            path.addRoundedRect(rect, 8, 8)
            painter.fillPath(path, highlight)
        is_current = index.row() == self._combo.currentIndex()  # type: ignore[attr-defined]
        check_box = QRectF(rect.left() + 8, rect.center().y() - self.CHECK / 2,
                           self.CHECK, self.CHECK)
        if is_current:  # coche
            painter.setPen(QPen(QColor(theme.accent), 2, Qt.PenStyle.SolidLine,
                                Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            check = QPainterPath()
            check.moveTo(check_box.left() + 2, check_box.center().y())
            check.lineTo(check_box.left() + 5.5, check_box.bottom() - 3)
            check.lineTo(check_box.right() - 1.5, check_box.top() + 3)
            painter.drawPath(check)
        font = QFont(option.font)  # type: ignore[attr-defined]
        font.setBold(is_current)
        painter.setFont(font)
        painter.setPen(QColor(theme.text))
        text_rect = rect.adjusted(check_box.width() + 16, 0, -10, 0)
        painter.drawText(text_rect, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                         str(index.data()))  # type: ignore[attr-defined]
        painter.restore()


class NeuComboBox(QComboBox):
    """Liste néomorphique : pastille en relief (en creux quand ouverte), horloge,
    valeur, chevron ; liste déroulante arrondie. Reste un QComboBox (clavier,
    accessibilité, API Qt)."""

    RADIUS = 16
    PADDING = (14, 8)
    ICON = 16
    CHEVRON = 9

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.hover = HoverAnimator(self)
        self.hover.changed.connect(self.update)
        self._popup_open = False
        self._keyboard_focus = False
        view = QListView()
        self.setView(view)
        self.setItemDelegate(_ComboItemDelegate(self))
        view.setMouseTracking(True)
        view.viewport().setAutoFillBackground(False)
        # Fenêtre de la liste : sans cadre et transparente ; on y peint nous-mêmes
        # un fond arrondi (le style peindrait sinon un panneau carré derrière).
        self._popup = view.parentWidget()
        self._popup.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        self._popup.setWindowFlag(Qt.WindowType.NoDropShadowWindowHint, True)
        self._popup.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._popup.setAutoFillBackground(False)
        self._popup.installEventFilter(self)
        notifier().changed.connect(self._restyle)
        self._restyle()

    POPUP_RADIUS = 10

    def _restyle(self) -> None:
        self.view().setStyleSheet(
            "QListView { background: transparent; border: none; padding: 5px; outline: 0; }")
        self._popup.update()
        self.update()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 (API Qt)
        if watched is self._popup and event.type() == QEvent.Type.Paint:
            theme = current()
            painter = QPainter(self._popup)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            rect = QRectF(self._popup.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
            painter.setPen(QPen(QColor(theme.dark_shadow), 1))
            painter.setBrush(QColor(theme.background))
            painter.drawRoundedRect(rect, self.POPUP_RADIUS, self.POPUP_RADIUS)
            painter.end()
            return True  # pas de panneau carré du style
        return super().eventFilter(watched, event)

    # --- états -----------------------------------------------------------------------

    def is_popup_open(self) -> bool:
        return self._popup_open

    def showPopup(self) -> None:  # noqa: N802 (API Qt)
        self._popup_open = True
        self.update()
        super().showPopup()

    def hidePopup(self) -> None:  # noqa: N802 (API Qt)
        super().hidePopup()
        self._popup_open = False
        self.update()

    def enterEvent(self, event: QEnterEvent) -> None:  # noqa: N802 (API Qt)
        super().enterEvent(event)
        self.hover.set_hovered(True)

    def leaveEvent(self, event: QEvent) -> None:  # noqa: N802 (API Qt)
        super().leaveEvent(event)
        self.hover.set_hovered(False)

    def focusInEvent(self, event: QFocusEvent) -> None:  # noqa: N802 (API Qt)
        super().focusInEvent(event)
        self._keyboard_focus = event.reason() in NeuButton.KEYBOARD_REASONS
        self.update()

    def focusOutEvent(self, event: QFocusEvent) -> None:  # noqa: N802 (API Qt)
        super().focusOutEvent(event)
        self._keyboard_focus = False
        self.update()

    # --- géométrie et dessin -------------------------------------------------------------

    def face(self) -> QRectF:
        return QRectF(self.rect()).adjusted(SHADOW_MARGIN, SHADOW_MARGIN,
                                            -SHADOW_MARGIN, -SHADOW_MARGIN)

    def sizeHint(self) -> QSize:  # noqa: N802 (API Qt)
        metrics = self.fontMetrics()
        longest = max((metrics.horizontalAdvance(self.itemText(i)) for i in range(self.count())),
                      default=60)
        horizontal, vertical = self.PADDING
        width = self.ICON + 10 + longest + 12 + self.CHEVRON + 2 * (horizontal + SHADOW_MARGIN)
        height = max(metrics.height(), self.ICON) + 2 * (vertical + SHADOW_MARGIN)
        return QSize(width, height)

    def minimumSizeHint(self) -> QSize:  # noqa: N802 (API Qt)
        return self.sizeHint()

    def paintEvent(self, _event: object) -> None:  # noqa: N802 (API Qt)
        theme = current()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        face = self.face()
        enabled = self.isEnabled()
        if enabled:
            paint_surface(painter, self, self.RADIUS, inset=self._popup_open)
            paint_hover(painter, face, self.RADIUS, self.hover.progress)
        if self.hasFocus() and self._keyboard_focus:
            painter.setPen(QPen(QColor(theme.accent), 1.5))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(face.adjusted(1, 1, -1, -1), self.RADIUS, self.RADIUS)
        color = QColor(theme.text if enabled else theme.muted)
        horizontal, _ = self.PADDING
        icon = QRectF(face.left() + horizontal, face.center().y() - self.ICON / 2,
                      self.ICON, self.ICON)
        self._paint_clock(painter, icon, color)
        chevron_x = face.right() - horizontal - self.CHEVRON
        self._paint_chevron(painter, QPointF(chevron_x, face.center().y()), color)
        painter.setPen(color)
        text = QRectF(icon.right() + 10, face.top(), chevron_x - icon.right() - 20, face.height())
        painter.drawText(text, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                         self.currentText())
        painter.end()

    @staticmethod
    def _paint_clock(painter: QPainter, box: QRectF, color: QColor) -> None:
        dial = box.adjusted(1.5, 1.5, -1.5, -1.5)
        painter.setPen(QPen(color, 1.6))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(dial)
        center = dial.center()
        painter.setPen(QPen(color, 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(center, QPointF(center.x(), dial.top() + 3.5))   # grande aiguille
        painter.drawLine(center, QPointF(dial.right() - 4, center.y()))  # petite aiguille

    def _paint_chevron(self, painter: QPainter, left_middle: QPointF, color: QColor) -> None:
        half = self.CHEVRON / 2
        depth = 2.6 if not self._popup_open else -2.6  # vers le haut quand la liste est ouverte
        path = QPainterPath()
        path.moveTo(left_middle.x(), left_middle.y() - depth)
        path.lineTo(left_middle.x() + half, left_middle.y() + depth)
        path.lineTo(left_middle.x() + self.CHEVRON, left_middle.y() - depth)
        painter.setPen(QPen(color, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                            Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)
