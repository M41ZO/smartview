from __future__ import annotations

import json

import pytest

from smartview.core.models import Disk, DriveKind, SmartctlExit, SmartError, SmartErrorKind
from smartview.core.smartctl import (
    build_report_command,
    build_scan_command,
    decode_exit_status,
    is_valid_device_path,
    parse_report,
    parse_scan,
    next_device_type,
)

from .conftest import fixture_text

SDA = Disk("/dev/sda", "sat", "ATA")
HELPER = "/usr/libexec/smartview/smartview-helper"
SMARTCTL = "/usr/sbin/smartctl"


# --- Codes de retour -------------------------------------------------------

def test_exit_status_is_a_bitfield() -> None:
    status = SmartctlExit(0b1100_0100)
    assert SmartctlExit.SMART_COMMAND_FAILED in status
    assert SmartctlExit.ERROR_LOG_HAS_ERRORS in status
    assert SmartctlExit.SELF_TEST_LOG_HAS_ERRORS in status
    assert SmartctlExit.DISK_FAILING not in status
    assert not status.is_fatal


@pytest.mark.parametrize("code, fatal", [(0, False), (1, True), (2, True), (4, False), (8, False)])
def test_fatal_bits(code: int, fatal: bool) -> None:
    assert SmartctlExit(code).is_fatal is fatal


def test_exit_status_prefers_json_value() -> None:
    # Code processus 126 (pkexec ?) mais smartctl a bien répondu avec 0x40.
    data = {"smartctl": {"exit_status": 64}}
    assert decode_exit_status(data, 126) == SmartctlExit.ERROR_LOG_HAS_ERRORS


# --- Échecs avant que smartctl réponde (pkexec, helper) ----------------------

@pytest.mark.parametrize("code, stderr, kind", [
    (126, "Error executing command as another user: Request dismissed",
     SmartErrorKind.AUTH_CANCELLED),
    (127, "Error executing command as another user: Not authorized",
     SmartErrorKind.AUTH_DENIED),
    (127, "Cannot run program /usr/sbin/smartctl: No such file or directory",
     SmartErrorKind.SMARTCTL_MISSING),
    (2, "smartview-helper: type de disque refusé : 'megaraid,0'",
     SmartErrorKind.HELPER_REFUSED),
    (0, "", SmartErrorKind.INVALID_OUTPUT),
])
def test_launch_failures(code: int, stderr: str, kind: SmartErrorKind) -> None:
    with pytest.raises(SmartError) as exc:
        parse_report(SDA, "", code, stderr)
    assert exc.value.kind is kind


def test_truncated_json_is_invalid_output() -> None:
    with pytest.raises(SmartError) as exc:
        parse_report(SDA, '{"smartctl": {"exit_st', 0)
    assert exc.value.kind is SmartErrorKind.INVALID_OUTPUT


# --- Vraies sorties d'erreur de smartctl ------------------------------------

def test_permission_denied() -> None:
    with pytest.raises(SmartError) as exc:
        parse_report(SDA, fixture_text("error_permission_denied.json"), 2)
    assert exc.value.kind is SmartErrorKind.PERMISSION_DENIED
    assert "Permission denied" in exc.value.detail


def test_unknown_device_type_retries_with_sat_once() -> None:
    with pytest.raises(SmartError) as exc:
        parse_report(SDA, fixture_text("error_unknown_device_type.json"), 1)
    assert exc.value.kind is SmartErrorKind.UNKNOWN_DEVICE_TYPE
    assert next_device_type(None, exc.value, "") == "sat"
    assert next_device_type(None, exc.value, "sat") is None


def test_no_retry_on_permission_error() -> None:
    error = SmartError(SmartErrorKind.PERMISSION_DENIED)
    assert next_device_type(None, error, "") is None


# --- Scan ------------------------------------------------------------------

def test_parse_scan_real_output() -> None:
    disks = parse_scan(fixture_text("scan_unprivileged.json"))
    assert disks == [Disk("/dev/sda", "scsi", "SCSI")]


def test_parse_scan_ignores_malformed_entries() -> None:
    stdout = json.dumps({"smartctl": {"exit_status": 0},
                         "devices": [{"type": "sat"}, {"name": "/dev/nvme0", "type": "nvme",
                                                       "protocol": "NVMe"}]})
    assert parse_scan(stdout) == [Disk("/dev/nvme0", "nvme", "NVMe")]


# --- Construction des commandes --------------------------------------------

def test_commands_with_helper() -> None:
    assert build_scan_command(HELPER, SMARTCTL) == ["pkexec", HELPER, "scan"]
    assert build_report_command(SDA, HELPER, SMARTCTL) == \
        ["pkexec", HELPER, "report", "/dev/sda", "sat"]


def test_commands_fallback_to_pkexec_smartctl() -> None:
    assert build_scan_command(None, SMARTCTL) == ["pkexec", SMARTCTL, *["--scan-open", "--json", "-d", "ata", "-d", "scsi", "-d", "nvme"]]
    assert build_report_command(SDA, None, SMARTCTL, device_type="sat,12") == \
        ["pkexec", SMARTCTL, "-a", "--json", "-d", "sat,12", "/dev/sda"]


def test_commands_without_smartctl() -> None:
    with pytest.raises(SmartError) as exc:
        build_scan_command(None, None)
    assert exc.value.kind is SmartErrorKind.SMARTCTL_MISSING


@pytest.mark.parametrize("path", ["/dev/sda", "/dev/sdab", "/dev/nvme0", "/dev/nvme0n1"])
def test_valid_device_paths(path: str) -> None:
    assert is_valid_device_path(path)


@pytest.mark.parametrize("path", [
    "-a", "/dev/sda1", "/dev/../etc/shadow", "/dev/sda;rm", "/dev/sda ", "/dev/sda\n", "/dev/bus/0", "sda", "",
])
def test_invalid_device_paths(path: str) -> None:
    assert not is_valid_device_path(path)
    with pytest.raises(SmartError):
        build_report_command(Disk(path, "sat"), HELPER, SMARTCTL)


@pytest.mark.parametrize("dtype", ["megaraid,0", "-T permissive", "sat;id", "--xall"])
def test_device_type_whitelist(dtype: str) -> None:
    with pytest.raises(SmartError) as exc:
        build_report_command(SDA, HELPER, SMARTCTL, device_type=dtype)
    assert exc.value.kind is SmartErrorKind.HELPER_REFUSED


# --- Vrais rapports (déposés par l'utilisateur) ------------------------------

def test_parse_real_sata_ssd_identity() -> None:
    report = parse_report(SDA, fixture_text("sata.json"))
    assert report.model == "SanDisk SD8SN8U-256G-1006"
    assert report.firmware == "X4120006"
    assert report.serial  # non vérifié en clair volontairement
    assert report.capacity_bytes == 256_060_514_304
    assert report.interface == "SATA 3.2 · 6.0 Gb/s"  # disque interne : pas de « via sat »
    assert report.kind is DriveKind.SSD
    assert report.temperature_c == 27
    assert report.power_on_hours == 7371
    assert report.power_cycles == 9227
    assert (report.smart_available, report.smart_enabled, report.smart_passed) == (True, True, True)
    assert report.exit_status == SmartctlExit(0)
    assert report.nvme_log is None


def test_parse_real_sata_ssd_attributes() -> None:
    attrs = {a.id: a for a in parse_report(SDA, fixture_text("sata.json")).attributes}
    assert len(attrs) == 24
    realloc = attrs[5]
    assert (realloc.name, realloc.value, realloc.worst, realloc.threshold, realloc.raw_value) == \
        ("Reallocated_Sector_Ct", 100, 100, 5, 0)
    assert realloc.prefailure
    # smartctl omet "thresh" pour certains attributs : seuil inconnu, pas 0.
    assert attrs[9].threshold is None and attrs[9].raw_value == 7371
    # La valeur brute « décodée » de smartctl est conservée pour l'affichage.
    assert attrs[194].raw_string == "27 (Min/Max 4/69)"
    assert attrs[230].raw_string == "4145 4145 2133"


# --- Cas limites dérivés de sata.json (tools/derive_fixtures.py) --------------

def test_parse_failing_disk() -> None:
    report = parse_report(SDA, fixture_text("sata_failing.json"), 24)
    assert report.smart_passed is False
    assert SmartctlExit.DISK_FAILING in report.exit_status
    assert SmartctlExit.PREFAIL_BELOW_THRESHOLD in report.exit_status
    realloc = next(a for a in report.attributes if a.id == 5)
    assert realloc.when_failed == "now"


def test_parse_disk_without_smart_is_not_an_error() -> None:
    report = parse_report(SDA, fixture_text("sata_no_smart.json"), 4)
    assert report.smart_available is False
    assert report.model == "SanDisk SD8SN8U-256G-1006"
    assert report.attributes == ()
    assert report.temperature_c is None
    assert SmartctlExit.SMART_COMMAND_FAILED in report.exit_status


def test_usb_bridge_unknown_retries_with_sat() -> None:
    with pytest.raises(SmartError) as exc:
        parse_report(Disk("/dev/sdb", "", ""), fixture_text("usb_key.json"), 1)
    assert exc.value.kind is SmartErrorKind.USB_BRIDGE_UNKNOWN
    assert next_device_type(None, exc.value, "") == "sat"


def test_parse_real_nvme_report() -> None:
    # Vraie sortie : SK hynix BC511 derrière un adaptateur USB Realtek RTL9210,
    # détecté seul par smartctl (-d sntrealtek), lu sans -d.
    disk = Disk("/dev/sdc", "scsi", "SCSI")
    report = parse_report(disk, fixture_text("nvme.json"))
    assert report.kind is DriveKind.NVME
    assert report.model == "BC511 NVMe SK hynix 256GB"
    assert report.firmware == "11004101"
    assert report.serial  # non vérifié en clair volontairement
    assert report.capacity_bytes == 256_060_514_304
    assert report.interface == "NVMe 1.3 (via sntrealtek)"
    assert (report.temperature_c, report.power_on_hours, report.power_cycles) == (55, 5473, 662)
    assert report.smart_available is True and report.smart_passed is True
    assert report.nvme_log is not None
    assert (report.nvme_log.available_spare, report.nvme_log.available_spare_threshold,
            report.nvme_log.percentage_used) == (100, 50, 1)
    assert len(report.attributes) == 17
    assert report.attributes[0].name == "Critical Warning"
    assert all(a.value is None and a.threshold is None for a in report.attributes)


def test_nvme_attribute_ids_follow_spec_order() -> None:
    from smartview.core.models import nvme_attribute_id

    assert nvme_attribute_id("critical_warning") == 1
    assert nvme_attribute_id("percentage_used") == 5
    assert nvme_attribute_id("media_errors") == 14


def test_missing_disk_is_device_not_found() -> None:
    # Vraie sortie : smartctl -a --json -d sat /dev/sdz (disque absent).
    with pytest.raises(SmartError) as exc:
        parse_report(Disk("/dev/sdz", "sat"), fixture_text("error_device_not_found.json"), 2)
    assert exc.value.kind is SmartErrorKind.DEVICE_NOT_FOUND
    assert next_device_type(None, exc.value, "sat") is None


# --- Régression : SATA vu comme « scsi » par --scan (test réel du 15/12) ------------------

def test_scan_uses_scan_open_to_detect_real_type() -> None:
    # --scan liste sans ouvrir : un SATA y apparaît « scsi », même en root.
    # --scan-open ouvre chaque disque et détecte le vrai type (sat, nvme…).
    assert build_scan_command(None, SMARTCTL) == ["pkexec", SMARTCTL, *["--scan-open", "--json", "-d", "ata", "-d", "scsi", "-d", "nvme"]]


def test_scsi_scan_type_is_never_forced() -> None:
    # Forcer -d scsi sur un SATA cache tout le SMART ; sans -d, smartctl détecte seul.
    disk = Disk("/dev/sda", "scsi", "SCSI")
    assert build_report_command(disk, None, SMARTCTL) == \
        ["pkexec", SMARTCTL, "-a", "--json", "/dev/sda"]
    assert build_report_command(disk, HELPER, SMARTCTL) == ["pkexec", HELPER, "report", "/dev/sda"]
    # Une nouvelle tentative explicite reste possible.
    assert build_report_command(disk, None, SMARTCTL, device_type="sat")[-3:] == \
        ["-d", "sat", "/dev/sda"]


def test_parse_real_scan_open_without_root() -> None:
    disks = parse_scan(fixture_text("scan_open_unprivileged.json"))
    assert disks == [Disk("/dev/sda", "scsi", "SCSI")]


def test_sata_forced_scsi_has_no_fake_temperature() -> None:
    # Vraie sortie : smartctl -a --json -d scsi /dev/sda (root) sur le SanDisk SATA.
    report = parse_report(Disk("/dev/sda", "scsi"), fixture_text("sata_forced_scsi.json"), 4)
    assert report.smart_available is False
    assert report.temperature_c is None  # « current: 0 » = non disponible en SCSI
    assert report.capacity_bytes == 256_060_514_304



# --- Régression : clé USB absente du scan (test réel du 15/12) -----------------------------

def test_scan_lists_usb_disks_explicitly() -> None:
    # Sans -d, smartctl 7.4 exclut les disques USB ; -d scsi les inclut.
    assert "-d" in build_scan_command(None, SMARTCTL)
    from smartview.core.smartctl import SCAN_DEVICE_TYPES
    assert SCAN_DEVICE_TYPES == ("ata", "scsi", "nvme")
    assert "sat" not in SCAN_DEVICE_TYPES  # combiné, il fait disparaître l'USB


def test_parse_real_scan_with_usb_key() -> None:
    # Vraie sortie : smartctl --scan-open --json -d ata -d scsi -d nvme (sans root),
    # avec une clé USB branchée sur /dev/sdb.
    disks = parse_scan(fixture_text("scan_open_with_usb_unprivileged.json"))
    assert [d.path for d in disks] == ["/dev/sda", "/dev/sdb"]



# --- Régression : clé USB sans SMART (vraies sorties du 15/12) ------------------------------

def test_real_usb_key_without_type_is_unknown_bridge() -> None:
    # sudo smartctl -a --json /dev/sdb : « Unknown USB bridge », code 1.
    with pytest.raises(SmartError) as exc:
        parse_report(Disk("/dev/sdb", "scsi"), fixture_text("usb_key.json"), 1)
    assert exc.value.kind is SmartErrorKind.USB_BRIDGE_UNKNOWN
    assert "0x346d:0x5678" in exc.value.detail


def test_real_usb_key_with_sat_fails_without_message() -> None:
    # sudo smartctl -a --json -d sat /dev/sdb : code 2, aucun message.
    with pytest.raises(SmartError) as exc:
        parse_report(Disk("/dev/sdb", "scsi"), fixture_text("usb_key_sat.json"), 2)
    assert exc.value.kind is SmartErrorKind.DEVICE_OPEN_FAILED
    assert exc.value.detail == ""


def test_generic_retry_failure_reports_original_error() -> None:
    from smartview.core.smartctl import error_after_retry

    original = SmartError(SmartErrorKind.USB_BRIDGE_UNKNOWN, "Unknown USB bridge [0x346d:0x5678]")
    for generic in (SmartErrorKind.DEVICE_OPEN_FAILED, SmartErrorKind.INVALID_OUTPUT):
        assert error_after_retry(original, SmartError(generic)) is original
    # Une erreur précise de la nouvelle tentative reste signalée telle quelle.
    for precise in (SmartErrorKind.PERMISSION_DENIED, SmartErrorKind.AUTH_CANCELLED,
                    SmartErrorKind.TIMEOUT, SmartErrorKind.DEVICE_NOT_FOUND):
        retry_error = SmartError(precise)
        assert error_after_retry(original, retry_error) is retry_error


# --- Clé USB : identité lue en -d scsi (vraie sortie du 15/12) -------------------------------

def test_real_usb_key_scsi_output_gives_identity_without_smart() -> None:
    # sudo smartctl -a --json -d scsi /dev/sdb : code 2 (bit 1), aucun message,
    # mais identité présente -> rapport « SMART non disponible », pas une erreur.
    report = parse_report(Disk("/dev/sdb", "scsi"), fixture_text("usb_key_scsi.json"), 2)
    assert report.model == "VendorC ProductCode"
    assert report.firmware == "3.20"
    assert report.capacity_bytes == 15_728_640_000
    assert report.smart_available is False
    assert report.attributes == () and report.temperature_c is None
    assert SmartctlExit.DEVICE_OPEN_FAILED in report.exit_status


def test_fatal_output_with_message_is_still_an_error() -> None:
    # Même code 2, mais avec un message (permission refusée) : erreur, identité ou non.
    with pytest.raises(SmartError) as exc:
        parse_report(SDA, fixture_text("error_permission_denied.json"), 2)
    assert exc.value.kind is SmartErrorKind.PERMISSION_DENIED


def test_fatal_output_without_identity_is_still_an_error() -> None:
    # Vraie sortie -d sat de la clé : seul « device » est présent.
    with pytest.raises(SmartError) as exc:
        parse_report(Disk("/dev/sdb", "scsi"), fixture_text("usb_key_sat.json"), 2)
    assert exc.value.kind is SmartErrorKind.DEVICE_OPEN_FAILED


@pytest.mark.parametrize("first, error, attempted, expected", [
    (None, SmartErrorKind.USB_BRIDGE_UNKNOWN, "", "sat"),
    (None, SmartErrorKind.UNKNOWN_DEVICE_TYPE, "", "sat"),
    (None, SmartErrorKind.USB_BRIDGE_UNKNOWN, "scsi", None),  # -d scsi explicite : fin
    (SmartErrorKind.USB_BRIDGE_UNKNOWN, SmartErrorKind.DEVICE_OPEN_FAILED, "sat", "scsi"),
    (SmartErrorKind.USB_BRIDGE_UNKNOWN, SmartErrorKind.INVALID_OUTPUT, "sat", "scsi"),
    (SmartErrorKind.USB_BRIDGE_UNKNOWN, SmartErrorKind.PERMISSION_DENIED, "sat", None),
    (SmartErrorKind.USB_BRIDGE_UNKNOWN, SmartErrorKind.DEVICE_OPEN_FAILED, "scsi", None),
    (None, SmartErrorKind.DEVICE_OPEN_FAILED, "sat", None),   # pas de chaîne USB
    (None, SmartErrorKind.PERMISSION_DENIED, "", None),
])
def test_retry_chain(first: SmartErrorKind | None, error: SmartErrorKind, attempted: str,
                     expected: str | None) -> None:
    from smartview.core.smartctl import next_device_type

    first_error = SmartError(first) if first else None
    assert next_device_type(first_error, SmartError(error), attempted) == expected


def test_effective_device_type() -> None:
    from smartview.core.smartctl import effective_device_type

    assert effective_device_type(Disk("/dev/sda", "scsi")) == ""   # jamais forcé
    assert effective_device_type(Disk("/dev/sda", "sat")) == "sat"
    assert effective_device_type(Disk("/dev/sda", "scsi"), "scsi") == "scsi"  # tentative explicite
