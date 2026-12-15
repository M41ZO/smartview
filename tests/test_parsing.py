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
    retry_device_type,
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
    assert retry_device_type(exc.value, "") == "sat"
    assert retry_device_type(exc.value, "sat") is None


def test_no_retry_on_permission_error() -> None:
    error = SmartError(SmartErrorKind.PERMISSION_DENIED)
    assert retry_device_type(error, "") is None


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
    assert build_scan_command(None, SMARTCTL) == ["pkexec", SMARTCTL, "--scan", "--json"]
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

def test_parse_real_sata_report() -> None:
    report = parse_report(SDA, fixture_text("sata.json"))
    assert report.model and report.serial and report.firmware
    assert report.capacity_bytes and report.capacity_bytes > 0
    assert report.kind in (DriveKind.HDD, DriveKind.SSD)
    assert report.temperature_c is not None
    assert report.power_on_hours is not None and report.power_cycles is not None
    assert report.smart_available is True
    assert report.attributes and all(a.value is not None for a in report.attributes)
    assert report.nvme_log is None


def test_parse_real_nvme_report() -> None:
    disk = Disk("/dev/nvme0", "nvme", "NVMe")
    report = parse_report(disk, fixture_text("nvme.json"))
    assert report.kind is DriveKind.NVME
    assert report.model and report.serial and report.firmware
    assert report.capacity_bytes and report.capacity_bytes > 0
    assert report.interface.startswith("NVMe")
    assert report.temperature_c is not None
    assert report.nvme_log is not None
    assert report.attributes[0].name == "Critical Warning"
    assert all(a.value is None and a.threshold is None for a in report.attributes)
