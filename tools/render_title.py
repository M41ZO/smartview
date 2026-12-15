"""Génère le titre « SmartView » en PNG transparent, dans la police livrée.

Police : UnifrakturMaguntia (smartview/fonts, licence SIL OFL 1.1). Deux
versions : texte foncé pour fonds clairs, texte clair pour fonds sombres.

    python -I tools/render_title.py            # écrit dans data/
    python -I tools/render_title.py DOSSIER     # écrit ailleurs
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QRect, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QFontMetrics, QGuiApplication, QImage, QPainter  # noqa: E402

TEXT = "SmartView"  # V majuscule
PIXEL_SIZE = 200
MARGIN = 16
VARIANTS = {
    "smartview-title-on-light.png": "#2e3440",  # texte foncé (thème clair de SmartView)
    "smartview-title-on-dark.png": "#e3e6ea",   # texte clair (thème sombre de SmartView)
}


def crop_to_content(image: QImage, margin: int) -> QImage:
    """Recadre au plus près des pixels non transparents, plus une marge."""
    left, top, right, bottom = image.width(), image.height(), -1, -1
    for y in range(image.height()):
        for x in range(image.width()):
            if image.pixelColor(x, y).alpha():
                left, right = min(left, x), max(right, x)
                top, bottom = min(top, y), max(bottom, y)
    if right < 0:
        raise ValueError("image vide")
    return image.copy(QRect(left - margin, top - margin,
                            right - left + 1 + 2 * margin, bottom - top + 1 + 2 * margin))


def render(family: str, color: str) -> QImage:
    font = QFont(family)
    font.setPixelSize(PIXEL_SIZE)
    metrics = QFontMetrics(font)
    width = metrics.horizontalAdvance(TEXT) + 6 * MARGIN
    height = metrics.height() + 6 * MARGIN
    image = QImage(width, height, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
    painter.setFont(font)
    painter.setPen(QColor(color))
    painter.drawText(QRect(0, 0, width, height), int(Qt.AlignmentFlag.AlignCenter), TEXT)
    painter.end()
    return crop_to_content(image, MARGIN)


def main(argv: list[str]) -> int:
    root = Path(__file__).resolve().parent.parent
    sys.path.insert(0, str(root))  # python -I : le paquet du dépôt, explicitement
    from smartview.ui.theme import load_bundled_fonts

    out_dir = Path(argv[1]) if len(argv) > 1 else root / "data"
    out_dir.mkdir(parents=True, exist_ok=True)
    _app = QGuiApplication([])
    families = load_bundled_fonts()
    if "UnifrakturMaguntia" not in families:
        print("police UnifrakturMaguntia introuvable dans smartview/fonts", file=sys.stderr)
        return 1
    for name, color in VARIANTS.items():
        image = render("UnifrakturMaguntia", color)
        path = out_dir / name
        if not image.save(str(path), "PNG"):
            print(f"échec de l'écriture : {path}", file=sys.stderr)
            return 1
        print(f"écrit : {path} ({image.width()}×{image.height()} px)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
