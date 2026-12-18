"""Tableau des attributs SMART : modèle Qt + vue triable.

Architecture modèle / vue de Qt :
- AttributesModel (QAbstractTableModel) contient les données et dit, pour
  chaque case et chaque « rôle », quoi afficher (texte, alignement, couleur
  de fond, infobulle, clé de tri…).
- _SortProxy (QSortFilterProxyModel) s'intercale entre le modèle et la vue
  pour trier, sans toucher à l'ordre des données sources. Il compare les clés
  Python lui-même : la comparaison générique de Qt, via QVariant, classe mal
  les grands entiers bruts avec PySide6 6.8.
- AttributesTable (QTableView) affiche le proxy.

Au rafraîchissement, le modèle n'est jamais réinitialisé (pas de
beginResetModel) : il signale seulement les lignes modifiées, ajoutées ou
retirées. La vue conserve ainsi la sélection et la position de défilement.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence

from PySide6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QPersistentModelIndex,
    QSortFilterProxyModel,
    Qt,
)
from PySide6.QtGui import QBrush, QColor, QPainter
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHeaderView,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableView,
    QWidget,
)

from smartview.core.attributes import attribute_label
from smartview.core.models import AttributeIssue, HealthStatus, SmartAttribute

from .theme import current, separator_color
from .widgets import STATUS_STYLES, format_count, sentence, status_icon

COLUMNS = ("ID", "Attribut", "Actuelle", "Pire", "Seuil", "Valeur brute")
COL_ID, COL_NAME, COL_VALUE, COL_WORST, COL_THRESHOLD, COL_RAW = range(len(COLUMNS))

# Rôle portant la clé de tri : nombres entiers pour les colonnes numériques
# (sinon « 12 » serait trié avant « 5 »), entier brut pour la valeur brute.
SORT_ROLE = Qt.ItemDataRole.UserRole + 1

# Fond des lignes en cause : la couleur d'état, semi-transparente, posée sur
# le fond du thème. Le texte garde la couleur du thème, donc reste lisible en
# clair comme en sombre. Une pastille dans la colonne ID double l'information
# pour ne pas reposer uniquement sur la couleur.
ROW_TINT_ALPHA = 80

_Key = tuple[int, int]  # (ID, rang d'apparition) : tolère un ID en double

Index = QModelIndex | QPersistentModelIndex


def _keyed(attributes: Iterable[SmartAttribute]) -> dict[_Key, SmartAttribute]:
    seen: dict[int, int] = {}
    result: dict[_Key, SmartAttribute] = {}
    for attr in attributes:
        rank = seen.get(attr.id, 0)
        seen[attr.id] = rank + 1
        result[(attr.id, rank)] = attr
    return result


def row_tint(status: HealthStatus) -> QColor:
    color = QColor(STATUS_STYLES[status].background)
    color.setAlpha(ROW_TINT_ALPHA)
    return color


class AttributesModel(QAbstractTableModel):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._keys: list[_Key] = []
        self._rows: list[SmartAttribute] = []
        self._issues: dict[int, AttributeIssue] = {}

    # --- API de lecture Qt ------------------------------------------------------

    def rowCount(self, parent: Index = QModelIndex()) -> int:  # noqa: N802 (API Qt)
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent: Index = QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(COLUMNS)

    def headerData(self, section: int, orientation: Qt.Orientation,  # noqa: N802
                   role: int = Qt.ItemDataRole.DisplayRole) -> object:
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return COLUMNS[section]
        return None

    def data(self, index: Index, role: int = Qt.ItemDataRole.DisplayRole) -> object:
        if not index.isValid():
            return None
        attr = self._rows[index.row()]
        col = index.column()
        issue = self._issues.get(attr.id)

        if role == Qt.ItemDataRole.DisplayRole:
            return self._display(attr, col)
        if role == SORT_ROLE:
            return self._sort_key(attr, col)
        if role == Qt.ItemDataRole.TextAlignmentRole:
            horizontal = Qt.AlignmentFlag.AlignLeft if col == COL_NAME else Qt.AlignmentFlag.AlignRight
            return int(horizontal | Qt.AlignmentFlag.AlignVCenter)
        if role == Qt.ItemDataRole.ToolTipRole:
            return self._tooltip(attr, col, issue)
        if role == Qt.ItemDataRole.BackgroundRole and issue is not None:
            return QBrush(row_tint(issue.status))
        if role == Qt.ItemDataRole.DecorationRole and col == COL_ID and issue is not None:
            return status_icon(issue.status)
        return None

    @staticmethod
    def _display(attr: SmartAttribute, col: int) -> str:
        if col == COL_ID:
            return str(attr.id)
        if col == COL_NAME:
            return attribute_label(attr)
        if col == COL_RAW:
            return attr.raw_string
        value = {COL_VALUE: attr.value, COL_WORST: attr.worst, COL_THRESHOLD: attr.threshold}[col]
        return "" if value is None else str(value)  # seuil absent / NVMe : case vide

    @staticmethod
    def _sort_key(attr: SmartAttribute, col: int) -> int | str:
        if col == COL_ID:
            return attr.id
        if col == COL_NAME:
            return attribute_label(attr).casefold()
        if col == COL_RAW:
            return attr.raw_value
        value = {COL_VALUE: attr.value, COL_WORST: attr.worst, COL_THRESHOLD: attr.threshold}[col]
        return -1 if value is None else value  # cases vides en premier (tri croissant)

    @staticmethod
    def _tooltip(attr: SmartAttribute, col: int, issue: AttributeIssue | None) -> str | None:
        reasons = [sentence(r) for r in issue.reasons] if issue is not None else []
        lines: list[str] = []
        if col == COL_RAW:
            lines.append(f"Valeur brute : {format_count(attr.raw_value)} (0x{attr.raw_value:012X})")
        lines.extend(reasons)
        return "\n".join(lines) or None

    def sort_key(self, row: int, col: int) -> int | str:
        """Clé de tri Python de la case (row, col), sans passer par QVariant."""
        return self._sort_key(self._rows[row], col)

    # --- API de l'application ------------------------------------------------------

    def attribute_at(self, row: int) -> SmartAttribute:
        return self._rows[row]

    def set_attributes(self, attributes: Sequence[SmartAttribute],
                       issues: Mapping[int, AttributeIssue] | None = None) -> None:
        """Met à jour le contenu sans réinitialiser le modèle."""
        new = _keyed(attributes)
        old_issues, self._issues = self._issues, dict(issues or {})

        # 1. Lignes disparues : retirées par blocs contigus, du bas vers le haut.
        row = len(self._keys) - 1
        while row >= 0:
            if self._keys[row] in new:
                row -= 1
                continue
            last = row
            while row > 0 and self._keys[row - 1] not in new:
                row -= 1
            self.beginRemoveRows(QModelIndex(), row, last)
            del self._keys[row:last + 1]
            del self._rows[row:last + 1]
            self.endRemoveRows()
            row -= 1

        # 2. Lignes conservées : signalées seulement si quelque chose a changé.
        last_col = len(COLUMNS) - 1
        for row, key in enumerate(self._keys):
            attr = new[key]
            if attr != self._rows[row] or old_issues.get(attr.id) != self._issues.get(attr.id):
                self._rows[row] = attr
                self.dataChanged.emit(self.index(row, 0), self.index(row, last_col))

        # 3. Nouvelles lignes : ajoutées en fin (le proxy se charge de l'ordre).
        present = set(self._keys)
        added = [(key, attr) for key, attr in new.items() if key not in present]
        if added:
            first = len(self._rows)
            self.beginInsertRows(QModelIndex(), first, first + len(added) - 1)
            self._keys.extend(key for key, _ in added)
            self._rows.extend(attr for _, attr in added)
            self.endInsertRows()

    def clear(self) -> None:
        self.set_attributes(())


class _SortProxy(QSortFilterProxyModel):
    """Tri sur les clés Python du modèle (entiers exacts, textes déjà repliés).

    Chaque colonne n'a qu'un type de clé (int ou str) : la comparaison est sûre.
    """

    def lessThan(self, left: Index, right: Index) -> bool:
        source = self.sourceModel()
        assert isinstance(source, AttributesModel)
        return source.sort_key(left.row(), left.column()) < source.sort_key(right.row(), right.column())


class _RowSeparatorDelegate(QStyledItemDelegate):
    """Trait fin sous chaque ligne.

    Dessiné ici plutôt qu'en feuille de style : une règle QTableView::item
    empêcherait l'affichage du fond des lignes surlignées (BackgroundRole).
    """

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: Index) -> None:
        super().paint(painter, option, index)
        painter.save()
        painter.setPen(separator_color(current()))
        rect = option.rect  # type: ignore[attr-defined]
        painter.drawLine(rect.bottomLeft(), rect.bottomRight())
        painter.restore()


class AttributesTable(QTableView):
    """Vue triable du tableau d'attributs (tri par ID croissant au départ)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.source_model = AttributesModel(self)
        self.proxy_model = _SortProxy(self)
        self.proxy_model.setSourceModel(self.source_model)
        self.proxy_model.setSortRole(SORT_ROLE)
        self.setModel(self.proxy_model)

        self.setSortingEnabled(True)
        self.sortByColumn(COL_ID, Qt.SortOrder.AscendingOrder)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setAlternatingRowColors(False)
        self.setShowGrid(False)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setItemDelegate(_RowSeparatorDelegate(self))
        self.setWordWrap(False)
        self.verticalHeader().hide()
        self.verticalHeader().setDefaultSectionSize(self.fontMetrics().height() + 14)

        header = self.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(COL_NAME, QHeaderView.ResizeMode.Stretch)
        header.setHighlightSections(False)

    def set_attributes(self, attributes: Sequence[SmartAttribute],
                       issues: Mapping[int, AttributeIssue] | None = None) -> None:
        self.source_model.set_attributes(attributes, issues)

    def selected_attribute(self) -> SmartAttribute | None:
        rows = self.selectionModel().selectedRows()
        if not rows:
            return None
        return self.source_model.attribute_at(self.proxy_model.mapToSource(rows[0]).row())
