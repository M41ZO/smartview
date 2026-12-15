"""Thème néomorphique de SmartView : palettes clair / sombre et surfaces.

Principe du néomorphisme : les surfaces ont la couleur du fond et ressortent
grâce à deux ombres, une claire en haut à gauche et une sombre en bas à
droite (relief), ou à l'intérieur (creux). Qt ne dessine qu'une ombre par
widget (QGraphicsDropShadowEffect) : les ombres sont donc peintes ici, puis
gardées en cache.

Le thème suit le choix clair / sombre du système (y compris s'il change
pendant l'exécution), avec une palette propre à SmartView.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from importlib.resources import files

from PySide6.QtCore import QEasingCurve, QObject, QRectF, QSize, Qt, QVariantAnimation, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFontDatabase,
    QGuiApplication,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPalette,
)
from PySide6.QtWidgets import QApplication, QFrame, QWidget

from smartview.core.models import HealthStatus, TemperatureLevel


@dataclass(frozen=True)
class Theme:
    name: str
    background: str
    light_shadow: str
    dark_shadow: str
    text: str
    muted: str
    accent: str
    # Couleurs de TEXTE sur le fond (contraste ≥ 4.5:1, vérifié par test).
    status_text: dict[HealthStatus, str] = field(hash=False)
    temperature_text: dict[TemperatureLevel, str] = field(hash=False)
    # Dégradé des faces (en %, via QColor.lighter/darker) : bombé pour le relief,
    # creusé pour les creux. 0 : faces plates.
    face_gradient: int = 0


LIGHT = Theme(
    # Contrastes renforcés sur le fond clair : texte ≥ 13:1, secondaire ≥ 7:1,
    # états et températures ≥ 6:1 (vérifié par test).
    name="light", background="#e4e9f0", light_shadow="#ffffff", dark_shadow="#98a4b8",
    text="#1e222a", muted="#444d58", accent="#2f6fd0",
    status_text={HealthStatus.GOOD: "#17569d", HealthStatus.CAUTION: "#704f00",
                 HealthStatus.BAD: "#a4231b", HealthStatus.UNKNOWN: "#444d58"},
    temperature_text={TemperatureLevel.NORMAL: "#16623d", TemperatureLevel.WARM: "#704f00",
                      TemperatureLevel.HOT: "#a4231b", TemperatureLevel.UNKNOWN: "#444d58"},
)
DARK = Theme(
    # Relief renforcé (« trop vide » sinon) : ombres plus marquées et faces bombées.
    name="dark", background="#2b2f35", light_shadow="#4a515c", dark_shadow="#0e0f11",
    text="#e3e6ea", muted="#a3abb6", accent="#3d8bfd",
    status_text={HealthStatus.GOOD: "#5aa2f5", HealthStatus.CAUTION: "#f2c230",
                 HealthStatus.BAD: "#ff6b6b", HealthStatus.UNKNOWN: "#a3abb6"},
    temperature_text={TemperatureLevel.NORMAL: "#4cc38a", TemperatureLevel.WARM: "#f2c230",
                      TemperatureLevel.HOT: "#ff6b6b", TemperatureLevel.UNKNOWN: "#a3abb6"},
    face_gradient=10,
)

_current: Theme = LIGHT


class _Notifier(QObject):
    changed = Signal()


_notifier: _Notifier | None = None


def notifier() -> _Notifier:
    """Signal émis après chaque changement de thème (widgets aux couleurs dynamiques)."""
    global _notifier
    if _notifier is None:
        _notifier = _Notifier()
    return _notifier


def current() -> Theme:
    return _current


# --------------------------------------------------------------------------
# Application du thème
# --------------------------------------------------------------------------

def contrast_ratio(foreground: str, background: str) -> float:
    """Rapport de contraste WCAG 2 entre deux couleurs."""
    def luminance(hex_color: str) -> float:
        color = QColor(hex_color)
        channels = []
        for value in (color.redF(), color.greenF(), color.blueF()):
            channels.append(value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4)
        red, green, blue = channels
        return 0.2126 * red + 0.7152 * green + 0.0722 * blue

    lighter, darker = sorted((luminance(foreground), luminance(background)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


def palette_for(theme: Theme) -> QPalette:
    pal = QPalette()
    bg, text, muted = QColor(theme.background), QColor(theme.text), QColor(theme.muted)
    roles = {
        QPalette.ColorRole.Window: bg, QPalette.ColorRole.Base: bg,
        QPalette.ColorRole.AlternateBase: bg, QPalette.ColorRole.Button: bg,
        QPalette.ColorRole.WindowText: text, QPalette.ColorRole.Text: text,
        QPalette.ColorRole.ButtonText: text, QPalette.ColorRole.ToolTipBase: bg,
        QPalette.ColorRole.ToolTipText: text, QPalette.ColorRole.PlaceholderText: muted,
        QPalette.ColorRole.Highlight: QColor(theme.accent),
        QPalette.ColorRole.HighlightedText: QColor("#ffffff"),
        QPalette.ColorRole.Light: QColor(theme.light_shadow),
        QPalette.ColorRole.Dark: QColor(theme.dark_shadow),
        QPalette.ColorRole.Mid: QColor(theme.dark_shadow),
    }
    for role, color in roles.items():
        pal.setColor(role, color)
    for role in (QPalette.ColorRole.WindowText, QPalette.ColorRole.Text,
                 QPalette.ColorRole.ButtonText):
        pal.setColor(QPalette.ColorGroup.Disabled, role, muted)
    return pal


def stylesheet_for(theme: Theme) -> str:
    """Feuille de style globale : infobulles, listes, menus, barres de défilement, en-têtes."""
    accent = QColor(theme.accent)
    accent_soft = f"rgba({accent.red()}, {accent.green()}, {accent.blue()}, 46)"
    return f"""
QToolTip {{ background: {theme.background}; color: {theme.text};
            border: 1px solid {theme.dark_shadow}; border-radius: 6px; padding: 6px; }}
QComboBox {{ background: transparent; border: none; padding: 2px 6px; color: {theme.text}; }}
QComboBox QAbstractItemView {{ background: {theme.background}; color: {theme.text};
    selection-background-color: {theme.accent}; selection-color: #ffffff;
    border: 1px solid {theme.dark_shadow}; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle {{ background: {theme.dark_shadow}; border-radius: 3px; }}
QScrollBar::handle:vertical {{ min-height: 24px; }}
QScrollBar::handle:horizontal {{ min-width: 24px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QHeaderView {{ background: transparent; }}
QHeaderView::section {{ background: transparent; color: {theme.muted}; border: none;
    padding: 6px 6px; font-weight: bold; }}
QTableView {{ background: transparent; border: none; color: {theme.text};
    selection-background-color: {theme.accent}; selection-color: #ffffff; }}
QStatusBar {{ color: {theme.muted}; }}
QMenu {{ background: {theme.background}; color: {theme.text};
         border: 1px solid {theme.dark_shadow}; border-radius: 10px; padding: 5px; }}
QMenu::item {{ padding: 6px 18px 6px 28px; border-radius: 7px; }}
QMenu::item:selected {{ background: {accent_soft}; color: {theme.text}; }}
QMenu::indicator {{ width: 12px; height: 12px; left: 8px; }}
"""


def separator_color(theme: Theme) -> QColor:
    """Trait entre les lignes du tableau (ombre sombre, semi-transparente)."""
    color = QColor(theme.dark_shadow)
    color.setAlpha(110)
    return color


def apply(app: QApplication, theme: Theme) -> None:
    global _current, _system_palette_is_dark
    if _system_palette_is_dark is None:
        # Première application : dernière occasion de lire la palette du système.
        _system_palette_is_dark = app.palette().color(QPalette.ColorRole.Window).lightness() < 128
    _current = theme
    app.setPalette(palette_for(theme))
    app.setStyleSheet(stylesheet_for(theme))
    _shadow_cache.clear()
    notifier().changed.emit()


# Mode de thème choisi par l'utilisateur : suivre le système, ou forcer.
MODES = ("system", "light", "dark")
_mode = "system"
# Luminosité de la palette du SYSTÈME, mémorisée au démarrage : une fois notre
# propre palette appliquée, on ne pourrait plus la lire.
_system_palette_is_dark: bool | None = None


def mode() -> str:
    return _mode


def system_theme(app: QApplication) -> Theme:
    """Thème clair ou sombre selon le système (repli : luminosité de sa palette)."""
    scheme = QGuiApplication.styleHints().colorScheme()
    if scheme == Qt.ColorScheme.Dark:
        return DARK
    if scheme == Qt.ColorScheme.Light:
        return LIGHT
    if _system_palette_is_dark is not None:
        return DARK if _system_palette_is_dark else LIGHT
    return DARK if app.palette().color(QPalette.ColorRole.Window).lightness() < 128 else LIGHT


def resolve(app: QApplication) -> Theme:
    """Thème à appliquer pour le mode courant."""
    if _mode == "light":
        return LIGHT
    if _mode == "dark":
        return DARK
    return system_theme(app)


def set_mode(app: QApplication, new_mode: str) -> None:
    """Change de mode (« system », « light » ou « dark ») et applique le thème."""
    global _mode
    if new_mode not in MODES:
        raise ValueError(f"mode de thème inconnu : {new_mode!r}")
    _mode = new_mode
    apply(app, resolve(app))


def _on_system_scheme_changed(app: QApplication) -> None:
    if _mode == "system":  # un mode forcé ignore les changements du système
        apply(app, system_theme(app))


# Polices livrées dans smartview/fonts (licence SIL OFL 1.1, voir OFL.txt).
BUNDLED_FONTS = ("UnifrakturMaguntia-Book.ttf",)
_loaded_families: list[str] | None = None


def load_bundled_fonts() -> list[str]:
    """Charge les polices du paquet (une seule fois) ; renvoie leurs familles.

    Chargement depuis les octets : fonctionne aussi depuis un paquet installé.
    """
    global _loaded_families
    if _loaded_families is None:
        _loaded_families = []
        for name in BUNDLED_FONTS:
            data = (files("smartview.fonts") / name).read_bytes()
            font_id = QFontDatabase.addApplicationFontFromData(data)
            if font_id != -1:
                _loaded_families += QFontDatabase.applicationFontFamilies(font_id)
    return list(_loaded_families)


def install(app: QApplication, initial_mode: str = "system") -> None:
    """Applique le thème (mode mémorisé, par défaut celui du système) et suit
    les changements du système en mode automatique.

    À appeler au démarrage, AVANT de créer les fenêtres : sans cela, la
    fenêtre garde la palette du système alors que les surfaces sont peintes
    avec la palette de SmartView (texte illisible). Le thème est détecté
    avant le passage au style Fusion, par simple précaution.
    """
    global _mode, _system_palette_is_dark
    load_bundled_fonts()
    _system_palette_is_dark = app.palette().color(QPalette.ColorRole.Window).lightness() < 128
    _mode = initial_mode if initial_mode in MODES else "system"
    app.setStyle("Fusion")  # rendu identique partout, piloté par notre palette
    apply(app, resolve(app))
    QGuiApplication.styleHints().colorSchemeChanged.connect(
        lambda _scheme: _on_system_scheme_changed(app))


# --------------------------------------------------------------------------
# Surfaces en relief / en creux
# --------------------------------------------------------------------------

SHADOW_MARGIN = 10   # place réservée autour de la face pour les ombres
SHADOW_OFFSET = 6    # décalage des ombres
SHADOW_BLUR = 6      # facteur de flou (réduction puis agrandissement lissés)

_shadow_cache: dict[tuple[object, ...], QImage] = {}
_CACHE_LIMIT = 256


def _blurred(path: QPainterPath, size: QSize, color: str, blur: int, dpr: float) -> QImage:
    """Forme floutée par réduction / agrandissement lissés (proche d'un flou gaussien)."""
    pixels = QSize(max(1, round(size.width() * dpr)), max(1, round(size.height() * dpr)))
    image = QImage(pixels, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(dpr, dpr)
    painter.fillPath(path, QColor(color))
    painter.end()
    factor = max(1, round(blur * dpr))
    small = image.scaled(max(1, pixels.width() // factor), max(1, pixels.height() // factor),
                         Qt.AspectRatioMode.IgnoreAspectRatio,
                         Qt.TransformationMode.SmoothTransformation)
    result = small.scaled(pixels, Qt.AspectRatioMode.IgnoreAspectRatio,
                          Qt.TransformationMode.SmoothTransformation)
    result.setDevicePixelRatio(dpr)
    return result


def _face_brush(face: QRectF, theme: Theme, convex: bool) -> QBrush:
    """Face plate, ou dégradé diagonal : bombée (claire en haut à gauche) en
    relief, creusée (sombre en haut à gauche) en creux."""
    base = QColor(theme.background)
    if not theme.face_gradient:
        return QBrush(base)
    light = base.lighter(100 + theme.face_gradient)
    dark = base.darker(100 + theme.face_gradient)
    gradient = QLinearGradient(face.topLeft(), face.bottomRight())
    gradient.setColorAt(0.0, light if convex else dark)
    gradient.setColorAt(1.0, dark if convex else light)
    return QBrush(gradient)


def surface_image(size: QSize, radius: float, inset: bool, theme: Theme, dpr: float) -> QImage:
    """Image complète d'une surface (ombres + face), mise en cache."""
    key = (size.width(), size.height(), radius, inset, theme.name, dpr)
    cached = _shadow_cache.get(key)
    if cached is not None:
        return cached
    face = QRectF(0, 0, size.width(), size.height()).adjusted(
        SHADOW_MARGIN, SHADOW_MARGIN, -SHADOW_MARGIN, -SHADOW_MARGIN)
    face_path = QPainterPath()
    face_path.addRoundedRect(face, radius, radius)

    image = QImage(QSize(round(size.width() * dpr), round(size.height() * dpr)),
                   QImage.Format.Format_ARGB32_Premultiplied)
    image.setDevicePixelRatio(dpr)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    offset = SHADOW_OFFSET
    if not inset:
        for color, delta in ((theme.light_shadow, -offset), (theme.dark_shadow, offset)):
            painter.drawImage(delta, delta, _blurred(face_path, size, color, SHADOW_BLUR, dpr))
        painter.fillPath(face_path, _face_brush(face, theme, convex=True))
    else:
        painter.fillPath(face_path, _face_brush(face, theme, convex=False))
        painter.setClipPath(face_path)
        outside = QPainterPath()
        outside.addRect(QRectF(-50, -50, size.width() + 100, size.height() + 100))
        for color, delta in ((theme.dark_shadow, offset), (theme.light_shadow, -offset)):
            hole = QPainterPath()
            hole.addRoundedRect(face.translated(delta, delta), radius, radius)
            painter.drawImage(0, 0, _blurred(outside.subtracted(hole), size, color,
                                             SHADOW_BLUR - 1, dpr))
    painter.end()
    if len(_shadow_cache) >= _CACHE_LIMIT:
        _shadow_cache.clear()
    _shadow_cache[key] = image
    return image


def paint_surface(painter: QPainter, widget: QWidget, radius: float, inset: bool) -> None:
    painter.drawImage(0, 0, surface_image(widget.size(), radius, inset, current(),
                                          widget.devicePixelRatioF()))


class NeuSurface(QFrame):
    """Conteneur en relief (raised) ou en creux (inset).

    Les marges intérieures réservent la place des ombres : le contenu se
    place sur la face, comme dans un QFrame ordinaire.
    """

    def __init__(self, inset: bool = False, radius: float = 16, padding: tuple[int, int] = (14, 12),
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._inset = inset
        self._radius = radius
        horizontal, vertical = padding
        self.setContentsMargins(SHADOW_MARGIN + horizontal, SHADOW_MARGIN + vertical,
                                SHADOW_MARGIN + horizontal, SHADOW_MARGIN + vertical)
        notifier().changed.connect(self.update)

    @property
    def inset(self) -> bool:
        return self._inset

    def set_inset(self, inset: bool) -> None:
        if inset != self._inset:
            self._inset = inset
            self.update()

    def paintEvent(self, _event: object) -> None:  # noqa: N802 (API Qt)
        painter = QPainter(self)
        paint_surface(painter, self, self._radius, self._inset)
        painter.end()


# --------------------------------------------------------------------------
# Survol (effet subtil sur les éléments cliquables)
# --------------------------------------------------------------------------

HOVER_DURATION_MS = 150
HOVER_ALPHA = 90  # opacité maximale du voile clair posé sur la face (sur 255)


class HoverAnimator(QObject):
    """Progression du survol, de 0 (repos) à 1 (survolé), animée."""

    changed = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._progress = 0.0
        self._animation = QVariantAnimation(self)
        self._animation.setDuration(HOVER_DURATION_MS)
        self._animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._animation.valueChanged.connect(self._on_value)

    @property
    def progress(self) -> float:
        return self._progress

    def set_hovered(self, hovered: bool) -> None:
        self._animation.stop()
        self._animation.setStartValue(self._progress)
        self._animation.setEndValue(1.0 if hovered else 0.0)
        self._animation.start()

    def _on_value(self, value: object) -> None:
        self._progress = float(value)  # type: ignore[arg-type]
        self.changed.emit()


def paint_hover(painter: QPainter, face: QRectF, radius: float, progress: float) -> None:
    """Voile clair sur la face, proportionnel à la progression du survol."""
    if progress <= 0:
        return
    color = QColor(current().light_shadow)
    color.setAlpha(round(HOVER_ALPHA * min(progress, 1.0)))
    path = QPainterPath()
    path.addRoundedRect(face, radius, radius)
    painter.fillPath(path, color)
