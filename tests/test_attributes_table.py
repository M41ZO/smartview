"""Tests du modèle et de la vue du tableau d'attributs (sans affichage)."""

from __future__ import annotations

import json
from collections.abc import Iterator

import pytest
from PySide6.QtCore import (
    QModelIndex,
    QPersistentModelIndex,
    QSortFilterProxyModel,
    Qt,
    QtMsgType,
    qInstallMessageHandler,
)

from smartview.core.health import assess
from smartview.core.models import (
    AttributeIssue,
    Disk,
    HealthAssessment,
    HealthStatus,
    SmartAttribute,
    SmartReport,
)
from smartview.core.smartctl import parse_report
from smartview.ui.attributes_table import (
    COL_ID,
    COL_NAME,
    COL_RAW,
    COL_THRESHOLD,
    COL_VALUE,
    COLUMNS,
    ROW_TINT_ALPHA,
    SORT_ROLE,
    AttributesModel,
    AttributesTable,
)
from smartview.ui.widgets import STATUS_STYLES

from .conftest import fixture_text

pytestmark = pytest.mark.usefixtures("qapp")

# QtTest n'est pas toujours installé (paquet Debian python3-pyside6.qttest à part).
try:  # outil de vérification du contrat Qt, facultatif : les autres tests tournent sans
    from PySide6.QtTest import QAbstractItemModelTester
except ImportError:
    QAbstractItemModelTester = None

DISPLAY = Qt.ItemDataRole.DisplayRole


def load(name: str) -> tuple[SmartReport, HealthAssessment]:
    text = fixture_text(name)
    report = parse_report(Disk("/dev/sda", "sat"), text, json.loads(text)["smartctl"]["exit_status"])
    return report, assess(report)


def fill(model: AttributesModel | AttributesTable, name: str) -> None:
    report, health = load(name)
    model.set_attributes(report.attributes, health.attribute_issues)


def attr(id_: int, raw: int = 0) -> SmartAttribute:
    return SmartAttribute(id_, f"Attr_{id_}", 100, 100, 10, raw, str(raw))


@pytest.fixture
def qt_warnings() -> Iterator[list[str]]:
    """Collecte les avertissements Qt (dont ceux de QAbstractItemModelTester)."""
    messages: list[str] = []

    def handler(kind: QtMsgType, _context: object, message: str) -> None:
        if kind != QtMsgType.QtDebugMsg:
            messages.append(message)

    previous = qInstallMessageHandler(handler)
    yield messages
    qInstallMessageHandler(previous)


@pytest.fixture
def model(qt_warnings: list[str]) -> Iterator[AttributesModel]:
    model = AttributesModel()
    tester = None if QAbstractItemModelTester is None else QAbstractItemModelTester(
        model, QAbstractItemModelTester.FailureReportingMode.Warning)
    yield model
    assert qt_warnings == [], "contrat QAbstractItemModel non respecté"
    del tester


class Spy:
    """Enregistre les signaux structurels du modèle."""

    def __init__(self, model: AttributesModel) -> None:
        self.resets = 0
        self.changed: list[int] = []
        self.removed: list[tuple[int, int]] = []
        self.inserted: list[tuple[int, int]] = []
        model.modelReset.connect(self._reset)
        model.dataChanged.connect(lambda tl, br, roles: self.changed.append(tl.row()))
        model.rowsRemoved.connect(lambda p, a, b: self.removed.append((a, b)))
        model.rowsInserted.connect(lambda p, a, b: self.inserted.append((a, b)))

    def _reset(self) -> None:
        self.resets += 1


def ids_in_view_order(proxy: QSortFilterProxyModel) -> list[int]:
    return [proxy.index(r, COL_ID).data(SORT_ROLE) for r in range(proxy.rowCount())]


def row_of(model: AttributesModel, attr_id: int) -> int:
    return next(r for r in range(model.rowCount()) if model.attribute_at(r).id == attr_id)


# --- Contenu -------------------------------------------------------------------

def test_headers(model: AttributesModel) -> None:
    labels = [model.headerData(c, Qt.Orientation.Horizontal) for c in range(model.columnCount())]
    assert labels == ["ID", "Attribut", "Actuelle", "Pire", "Seuil", "Valeur brute"]
    assert len(COLUMNS) == model.columnCount()


def test_real_sata_content(model: AttributesModel) -> None:
    fill(model, "sata.json")
    assert model.rowCount() == 24
    row = row_of(model, 5)
    assert [model.index(row, c).data(DISPLAY) for c in range(len(COLUMNS))] == \
        ["5", "Secteurs réalloués", "100", "100", "5", "0"]
    # Seuil absent dans le JSON : case vide (pas « 0 », pas « None »).
    assert model.index(row_of(model, 9), COL_THRESHOLD).data(DISPLAY) == ""
    # Valeur brute décodée par smartctl à l'affichage…
    t194 = row_of(model, 194)
    assert model.index(t194, COL_RAW).data(DISPLAY) == "27 (Min/Max 4/69)"
    # … et entier brut conservé pour le tri et l'infobulle.
    assert model.index(t194, COL_RAW).data(SORT_ROLE) == 4_523_035
    assert model.index(t194, COL_RAW).data(Qt.ItemDataRole.ToolTipRole) == \
        "Valeur brute : 4\u202f523\u202f035 (0x00000045041B)"


def test_alignment(model: AttributesModel) -> None:
    fill(model, "sata.json")
    align = Qt.ItemDataRole.TextAlignmentRole
    assert model.index(0, COL_NAME).data(align) & Qt.AlignmentFlag.AlignLeft
    assert model.index(0, COL_RAW).data(align) & Qt.AlignmentFlag.AlignRight


# --- Tri (QSortFilterProxyModel) ----------------------------------------------------

def test_default_sort_is_numeric_on_id() -> None:
    table = AttributesTable()
    fill(table, "sata.json")
    ids = ids_in_view_order(table.proxy_model)
    assert ids == sorted(ids)
    assert ids[:4] == [1, 5, 9, 12]  # un tri texte donnerait 1, 12, 171…


def test_sort_raw_by_integer_not_by_text() -> None:
    table = AttributesTable()
    fill(table, "sata.json")
    table.sortByColumn(COL_RAW, Qt.SortOrder.DescendingOrder)
    proxy = table.proxy_model
    # 230 : brut 17 802 911 090 773, affiché « 4145 4145 2133 ».
    assert proxy.index(0, COL_ID).data(DISPLAY) == "230"
    raws = [proxy.index(r, COL_RAW).data(SORT_ROLE) for r in range(proxy.rowCount())]
    assert raws == sorted(raws, reverse=True)


def test_sort_missing_threshold_first() -> None:
    table = AttributesTable()
    fill(table, "sata.json")
    table.sortByColumn(COL_THRESHOLD, Qt.SortOrder.AscendingOrder)
    proxy = table.proxy_model
    shown = [proxy.index(r, COL_THRESHOLD).data(DISPLAY) for r in range(proxy.rowCount())]
    missing = shown.count("")
    assert missing == 19  # 5 attributs seulement ont un seuil sur ce SSD
    assert shown[:missing] == [""] * missing
    assert [int(v) for v in shown[missing:]] == sorted(int(v) for v in shown[missing:])


def test_sort_by_name_is_case_insensitive() -> None:
    table = AttributesTable()
    table.set_attributes([SmartAttribute(1, "beta", 1, 1, 1, 0, "0"),
                          SmartAttribute(2, "Alpha", 1, 1, 1, 0, "0")])
    table.sortByColumn(COL_NAME, Qt.SortOrder.AscendingOrder)
    assert table.proxy_model.index(0, COL_NAME).data(DISPLAY) == "Alpha"


# --- Surbrillance des lignes en cause --------------------------------------------------

def test_good_disk_has_no_highlight(model: AttributesModel) -> None:
    fill(model, "sata.json")
    for row in range(model.rowCount()):
        assert model.index(row, COL_ID).data(Qt.ItemDataRole.BackgroundRole) is None
        assert model.index(row, COL_ID).data(Qt.ItemDataRole.DecorationRole) is None


def test_caution_row_is_highlighted(model: AttributesModel) -> None:
    fill(model, "sata_reallocated.json")
    row = row_of(model, 5)
    brush = model.index(row, COL_VALUE).data(Qt.ItemDataRole.BackgroundRole)
    assert brush.color().name() == STATUS_STYLES[HealthStatus.CAUTION].background
    assert brush.color().alpha() == ROW_TINT_ALPHA
    assert model.index(row, COL_ID).data(Qt.ItemDataRole.DecorationRole) is not None
    assert model.index(row, COL_NAME).data(Qt.ItemDataRole.ToolTipRole) == "Secteurs réalloués : 8"
    assert model.index(row, COL_VALUE).data(Qt.ItemDataRole.ToolTipRole) == "Secteurs réalloués : 8"
    others = [r for r in range(model.rowCount()) if r != row]
    assert all(model.index(r, 0).data(Qt.ItemDataRole.BackgroundRole) is None for r in others)


def test_bad_row_uses_bad_color(model: AttributesModel) -> None:
    fill(model, "sata_failing.json")
    brush = model.index(row_of(model, 5), COL_ID).data(Qt.ItemDataRole.BackgroundRole)
    assert brush.color().name() == STATUS_STYLES[HealthStatus.BAD].background


# --- Mise à jour sans réinitialisation --------------------------------------------------

def test_same_report_twice_emits_nothing(model: AttributesModel) -> None:
    fill(model, "sata.json")
    spy = Spy(model)
    fill(model, "sata.json")
    assert (spy.resets, spy.changed, spy.removed, spy.inserted) == (0, [], [], [])


def test_refresh_only_signals_changed_rows(model: AttributesModel) -> None:
    fill(model, "sata.json")
    keep = QPersistentModelIndex(model.index(row_of(model, 9), COL_ID))
    spy = Spy(model)
    fill(model, "sata_reallocated.json")  # seul l'attribut 5 change (brut + surbrillance)
    assert spy.resets == 0
    assert spy.changed == [row_of(model, 5)]
    assert keep.isValid() and keep.data(DISPLAY) == "9"


def test_issue_change_alone_signals_row(model: AttributesModel) -> None:
    attrs = [attr(1), attr(5)]
    model.set_attributes(attrs)
    spy = Spy(model)
    model.set_attributes(attrs, {5: AttributeIssue(HealthStatus.CAUTION, ("x",))})
    assert spy.changed == [1]


def test_rows_removed_and_inserted_without_reset(model: AttributesModel) -> None:
    fill(model, "sata.json")
    spy = Spy(model)
    fill(model, "sata_no_smart.json")
    assert model.rowCount() == 0
    assert spy.removed == [(0, 23)] and spy.resets == 0
    fill(model, "sata.json")
    assert spy.inserted == [(0, 23)] and spy.resets == 0


def test_non_contiguous_removal(model: AttributesModel) -> None:
    model.set_attributes([attr(i) for i in (1, 5, 9, 12, 194)])
    spy = Spy(model)
    model.set_attributes([attr(i) for i in (5, 12)])
    assert [model.attribute_at(r).id for r in range(model.rowCount())] == [5, 12]
    assert spy.removed == [(4, 4), (2, 2), (0, 0)]  # du bas vers le haut


def test_mixed_update(model: AttributesModel) -> None:
    model.set_attributes([attr(1), attr(5), attr(9)])
    spy = Spy(model)
    model.set_attributes([attr(9), attr(5, raw=3), attr(250)])
    assert sorted(model.attribute_at(r).id for r in range(model.rowCount())) == [5, 9, 250]
    assert spy.removed == [(0, 0)]
    assert spy.changed == [row_of(model, 5)]
    assert spy.inserted == [(2, 2)]
    assert spy.resets == 0


def test_duplicate_ids_are_kept(model: AttributesModel) -> None:
    model.set_attributes([attr(5), attr(5, raw=1)])
    assert model.rowCount() == 2


# --- Vue : sélection et défilement conservés --------------------------------------------------

def test_view_keeps_selection_and_scroll_on_refresh() -> None:
    table = AttributesTable()
    table.resize(500, 160)  # plus petit que le tableau : barre de défilement
    table.show()
    fill(table, "sata.json")

    proxy = table.proxy_model
    target = next(r for r in range(proxy.rowCount()) if proxy.index(r, COL_ID).data(DISPLAY) == "194")
    table.selectRow(target)
    bar = table.verticalScrollBar()
    assert bar.maximum() > 0
    bar.setValue(bar.maximum() // 2)
    scroll = bar.value()

    fill(table, "sata_reallocated.json")
    selected = table.selected_attribute()
    assert selected is not None and selected.id == 194
    assert bar.value() == scroll
    table.close()


def test_selected_attribute_maps_through_sorted_proxy() -> None:
    table = AttributesTable()
    fill(table, "sata.json")
    table.sortByColumn(COL_RAW, Qt.SortOrder.DescendingOrder)
    table.selectRow(0)
    selected = table.selected_attribute()
    assert selected is not None and selected.id == 230
    assert table.selectionModel().selectedRows()[0].parent() == QModelIndex()


# --- Noms français et infobulle explicative -------------------------------------------------

def test_name_has_no_explanation_tooltip(model: AttributesModel) -> None:
    fill(model, "sata.json")
    assert model.index(row_of(model, 5), COL_NAME).data(Qt.ItemDataRole.ToolTipRole) is None


def test_nvme_fields_are_shown_in_french(model: AttributesModel) -> None:
    model.set_attributes([SmartAttribute(14, "Media and Data Integrity Errors",
                                         None, None, None, 0, "0")])
    assert model.index(0, COL_NAME).data(DISPLAY) == "Erreurs média et intégrité"


def test_sort_by_name_uses_french_labels() -> None:
    table = AttributesTable()
    fill(table, "sata.json")
    table.sortByColumn(COL_NAME, Qt.SortOrder.AscendingOrder)
    names = [table.proxy_model.index(r, COL_NAME).data(DISPLAY)
             for r in range(table.proxy_model.rowCount())]
    assert names == sorted(names, key=str.casefold)
    assert "Secteurs réalloués" in names and "Reallocated_Sector_Ct" not in names


def test_highlighted_row_background_is_painted() -> None:
    # Régression : une règle de feuille de style sur ::item masquait le fond.
    from smartview.ui.theme import LIGHT

    from PySide6.QtWidgets import QVBoxLayout, QWidget

    # Le tableau est transparent : dans l'application, le panneau fournit le fond.
    container = QWidget()
    container.setAutoFillBackground(True)
    table = AttributesTable()
    QVBoxLayout(container).addWidget(table)
    fill(table, "sata_reallocated.json")
    container.resize(700, 400)
    container.show()
    proxy = table.proxy_model
    row5 = next(r for r in range(proxy.rowCount()) if proxy.index(r, COL_ID).data(DISPLAY) == "5")
    image = container.grab().toImage()

    def pixel(row: int):  # type: ignore[no-untyped-def]
        rect = table.visualRect(proxy.index(row, COL_NAME))
        point = table.viewport().mapTo(container, rect.center())
        point.setX(table.viewport().mapTo(container, rect.topRight()).x() - 10)  # zone vide
        return image.pixelColor(point)

    tinted, plain = pixel(row5), pixel(0 if row5 else 1)
    assert plain.name() == LIGHT.background
    assert tinted.blue() < plain.blue() - 20  # teinte jaune visible
