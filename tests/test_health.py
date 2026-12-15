"""Règles de santé, testées sur des SmartReport construits directement.

Les derniers tests portent sur la vraie sortie sata.json et sur les cas
limites qui en sont dérivés (tools/derive_fixtures.py).
"""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from smartview.core.health import CAUTION_RAW_ATTRIBUTES, NVME_PERCENTAGE_USED_CAUTION, assess
from smartview.core.models import (
    Disk,
    HealthStatus,
    NvmeHealthLog,
    SmartAttribute,
    SmartctlExit,
    SmartReport,
)

SDA = Disk("/dev/sda", "sat", "ATA")
NVME = Disk("/dev/nvme0", "nvme", "NVMe")


def attr(id_: int, value: int = 100, thresh: int = 10, raw: int = 0,
         prefail: bool = False, when_failed: str = "") -> SmartAttribute:
    return SmartAttribute(id_, f"Attr_{id_}", value, value, thresh, raw, str(raw),
                          prefail, when_failed)


HEALTHY_ATA = SmartReport(
    disk=SDA, smart_available=True, smart_enabled=True, smart_passed=True,
    attributes=(attr(1, prefail=True), attr(5, prefail=True), attr(9, thresh=0, raw=1234)),
)

HEALTHY_NVME = SmartReport(
    disk=NVME, smart_available=True, smart_enabled=True, smart_passed=True,
    nvme_log=NvmeHealthLog(critical_warning=0, available_spare=100,
                           available_spare_threshold=10, percentage_used=3, media_errors=0),
)


def with_attr(report: SmartReport, new: SmartAttribute) -> SmartReport:
    others = tuple(a for a in report.attributes if a.id != new.id)
    return replace(report, attributes=others + (new,))


def with_nvme(**changes: int) -> SmartReport:
    assert HEALTHY_NVME.nvme_log is not None
    return replace(HEALTHY_NVME, nvme_log=replace(HEALTHY_NVME.nvme_log, **changes))


# --- Bon / Inconnu ----------------------------------------------------------

def test_healthy_ata_is_good() -> None:
    result = assess(HEALTHY_ATA)
    assert result.status is HealthStatus.GOOD
    assert result.reasons == ()


def test_healthy_nvme_is_good() -> None:
    assert assess(HEALTHY_NVME).status is HealthStatus.GOOD


@pytest.mark.parametrize("changes", [{"smart_available": False}, {"smart_enabled": False}])
def test_smart_unavailable_is_unknown(changes: dict[str, bool]) -> None:
    assert assess(replace(HEALTHY_ATA, **changes)).status is HealthStatus.UNKNOWN


def test_no_data_is_unknown() -> None:
    report = SmartReport(disk=SDA)
    assert assess(report).status is HealthStatus.UNKNOWN


def test_error_log_bits_alone_do_not_change_status() -> None:
    status = SmartctlExit.ERROR_LOG_HAS_ERRORS | SmartctlExit.SELF_TEST_LOG_HAS_ERRORS
    assert assess(replace(HEALTHY_ATA, exit_status=status)).status is HealthStatus.GOOD


# --- Attention ---------------------------------------------------------------

@pytest.mark.parametrize("attr_id", sorted(CAUTION_RAW_ATTRIBUTES))
def test_caution_raw_attributes(attr_id: int) -> None:
    result = assess(with_attr(HEALTHY_ATA, attr(attr_id, raw=3)))
    assert result.status is HealthStatus.CAUTION
    assert any(CAUTION_RAW_ATTRIBUTES[attr_id] in r for r in result.reasons)


def test_caution_list_contains_requested_ids() -> None:
    assert {5, 187, 196, 197, 198} <= set(CAUTION_RAW_ATTRIBUTES)
    assert 188 not in CAUTION_RAW_ATTRIBUTES  # compteur constructeur, non fiable


def test_command_timeout_does_not_affect_status() -> None:
    assert assess(with_attr(HEALTHY_ATA, attr(188, raw=318))).status is HealthStatus.GOOD


def test_caution_attribute_with_zero_raw_is_good() -> None:
    assert assess(with_attr(HEALTHY_ATA, attr(197, raw=0))).status is HealthStatus.GOOD


def test_past_failure_is_caution() -> None:
    report = with_attr(HEALTHY_ATA, attr(190, value=40, thresh=45, when_failed="past"))
    assert assess(report).status is HealthStatus.CAUTION


def test_exit_bit5_is_caution() -> None:
    report = replace(HEALTHY_ATA, exit_status=SmartctlExit.USAGE_BELOW_THRESHOLD_PAST)
    assert assess(report).status is HealthStatus.CAUTION


def test_old_age_attribute_below_threshold_is_not_bad() -> None:
    report = with_attr(HEALTHY_ATA, attr(194, value=5, thresh=10, prefail=False))
    assert assess(report).status is HealthStatus.GOOD


def test_nvme_media_errors_is_caution() -> None:
    assert assess(with_nvme(media_errors=1)).status is HealthStatus.CAUTION


def test_nvme_wear_threshold() -> None:
    below = with_nvme(percentage_used=NVME_PERCENTAGE_USED_CAUTION - 1)
    at = with_nvme(percentage_used=NVME_PERCENTAGE_USED_CAUTION)
    assert assess(below).status is HealthStatus.GOOD
    assert assess(at).status is HealthStatus.CAUTION


def test_caution_ids_are_ignored_for_nvme() -> None:
    # Les ID NVMe (1..17) ne correspondent pas aux attributs ATA : 5 = Percentage Used.
    report = replace(HEALTHY_NVME, attributes=(attr(5, raw=3),))
    assert assess(report).status is HealthStatus.GOOD


# --- Mauvais -----------------------------------------------------------------

def test_failed_overall_status_is_bad() -> None:
    assert assess(replace(HEALTHY_ATA, smart_passed=False)).status is HealthStatus.BAD


@pytest.mark.parametrize("bit", [SmartctlExit.DISK_FAILING, SmartctlExit.PREFAIL_BELOW_THRESHOLD])
def test_failing_exit_bits_are_bad(bit: SmartctlExit) -> None:
    assert assess(replace(HEALTHY_ATA, exit_status=bit)).status is HealthStatus.BAD


def test_prefail_at_threshold_is_bad() -> None:
    report = with_attr(HEALTHY_ATA, attr(5, value=10, thresh=10, prefail=True))
    assert assess(report).status is HealthStatus.BAD


def test_prefail_with_zero_threshold_is_never_bad() -> None:
    report = with_attr(HEALTHY_ATA, attr(1, value=0, thresh=0, prefail=True))
    assert assess(report).status is HealthStatus.GOOD


def test_bad_wins_over_caution_and_keeps_all_reasons() -> None:
    report = with_attr(replace(HEALTHY_ATA, smart_passed=False), attr(197, raw=8))
    result = assess(report)
    assert result.status is HealthStatus.BAD
    assert len(result.reasons) == 2


def test_nvme_critical_warning_is_bad() -> None:
    result = assess(with_nvme(critical_warning=0x04))
    assert result.status is HealthStatus.BAD
    assert "0x04" in result.reasons[0]


def test_nvme_spare_below_threshold_is_bad() -> None:
    assert assess(with_nvme(available_spare=5)).status is HealthStatus.BAD


# --- Sorties réelles et cas dérivés -------------------------------------------

def real(name: str) -> SmartReport:
    from smartview.core.smartctl import parse_report

    from .conftest import fixture_text

    data = fixture_text(name)
    return parse_report(SDA, data, json.loads(data)["smartctl"]["exit_status"])


def test_real_sata_ssd_is_good() -> None:
    report = real("sata.json")
    result = assess(report)
    assert result.status is HealthStatus.GOOD
    assert result.reasons == ()
    # Command_Timeout (188) brut = 318 : toujours présent dans le tableau.
    timeout = next(a for a in report.attributes if a.id == 188)
    assert timeout.raw_value == 318


def test_real_sata_ssd_has_no_caution_false_positive() -> None:
    # Les attributs surveillés présents sur ce disque sont tous à 0 en brut.
    attrs = {a.id: a for a in real("sata.json").attributes}
    present = set(CAUTION_RAW_ATTRIBUTES) & set(attrs)
    assert present == {5, 187, 198}  # 196 et 197 absents de ce SSD
    assert all(attrs[i].raw_value == 0 for i in present)


def test_reallocated_sectors_is_caution() -> None:
    result = assess(real("sata_reallocated.json"))
    assert result.status is HealthStatus.CAUTION
    assert "secteurs réalloués : 8" in result.reasons


def test_failing_disk_is_bad() -> None:
    result = assess(real("sata_failing.json"))
    assert result.status is HealthStatus.BAD
    assert "le test SMART global a échoué" in result.reasons
    assert any(r.startswith("attribut pre-fail 5 ") for r in result.reasons)


def test_disk_without_smart_is_unknown() -> None:
    assert assess(real("sata_no_smart.json")).status is HealthStatus.UNKNOWN


# --- Attributs en cause (surbrillance dans le tableau) -----------------------------

def test_good_disk_has_no_attribute_issue() -> None:
    assert assess(real("sata.json")).attribute_issues == {}


def test_reallocated_sectors_flag_attribute_5_only() -> None:
    issues = assess(real("sata_reallocated.json")).attribute_issues
    assert set(issues) == {5}
    assert issues[5].status is HealthStatus.CAUTION
    assert issues[5].reasons == ("secteurs réalloués : 8",)


def test_attribute_issue_keeps_worst_status_and_all_reasons() -> None:
    # Attribut 5 : pre-fail au seuil (Mauvais) ET brut > 0 (Attention).
    issues = assess(real("sata_failing.json")).attribute_issues
    assert set(issues) == {5}
    assert issues[5].status is HealthStatus.BAD
    assert len(issues[5].reasons) == 2


def test_global_reasons_are_not_attached_to_attributes() -> None:
    result = assess(replace(HEALTHY_ATA, exit_status=SmartctlExit.DISK_FAILING))
    assert result.status is HealthStatus.BAD
    assert result.attribute_issues == {}


def test_past_failure_flags_its_attribute() -> None:
    report = with_attr(HEALTHY_ATA, attr(190, value=40, thresh=45, when_failed="past"))
    assert assess(report).attribute_issues[190].status is HealthStatus.CAUTION


@pytest.mark.parametrize("changes, attr_id, status", [
    ({"critical_warning": 1}, 1, HealthStatus.BAD),
    ({"available_spare": 5}, 3, HealthStatus.BAD),
    ({"percentage_used": 95}, 5, HealthStatus.CAUTION),
    ({"media_errors": 2}, 14, HealthStatus.CAUTION),
])
def test_nvme_issues_use_displayed_ids(changes: dict[str, int], attr_id: int,
                                       status: HealthStatus) -> None:
    issues = assess(with_nvme(**changes)).attribute_issues
    assert set(issues) == {attr_id}
    assert issues[attr_id].status is status


# --- NVMe réel (derrière un adaptateur USB) et cas dérivés ---------------------------------

def test_real_nvme_is_good() -> None:
    result = assess(real("nvme.json"))
    assert result.status is HealthStatus.GOOD
    assert result.reasons == () and result.attribute_issues == {}


def test_nvme_critical_warning_is_bad_and_flags_its_row() -> None:
    result = assess(real("nvme_failing.json"))
    assert result.status is HealthStatus.BAD
    assert "le test SMART global a échoué" in result.reasons
    assert "avertissement critique NVMe (0x04)" in result.reasons
    assert set(result.attribute_issues) == {1}  # « Avertissement critique »


def test_worn_nvme_is_caution_and_flags_wear_and_media_errors() -> None:
    result = assess(real("nvme_worn.json"))
    assert result.status is HealthStatus.CAUTION
    assert "usure : 95 %" in result.reasons
    assert "erreurs média / intégrité : 2" in result.reasons
    assert set(result.attribute_issues) == {5, 14}  # Usure (%), Erreurs média
