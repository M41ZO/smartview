"""Construction des commandes smartctl et interprétation de leur sortie JSON.

Ce module ne lance aucun processus : l'exécution (asynchrone) est faite par
l'UI via QProcess. Ainsi les tests, le mode démo et l'application réelle
partagent exactement le même code de parsing.
"""

from __future__ import annotations

import json
import os
import re
import shutil
from typing import Any

from .models import (
    Disk,
    DriveKind,
    NvmeHealthLog,
    SmartAttribute,
    SmartctlExit,
    SmartError,
    SmartErrorKind,
    SmartReport,
)

HELPER_PATH = "/usr/libexec/smartview/smartview-helper"
PKEXEC = "pkexec"

# Types acceptés pour -d. Doit rester identique à la liste blanche du helper
# (le helper, exécuté en root, ne doit importer aucun module de ce paquet).
ALLOWED_DEVICE_TYPES: frozenset[str] = frozenset({
    "auto", "ata", "scsi", "nvme",
    "sat", "sat,12", "sat,16", "sat,auto",
    "usbcypress", "usbjmicron", "usbprolific", "usbsunplus",
    "sntasmedia", "sntjmicron", "sntrealtek",
})

DEVICE_PATH_RE = re.compile(r"^/dev/(sd[a-z]{1,2}|nvme[0-9]{1,2}(n[0-9]{1,2})?|hd[a-z])$")

# Codes de sortie propres à pkexec (cf. man pkexec).
PKEXEC_DISMISSED = 126
PKEXEC_NOT_AUTHORIZED = 127

# Champs du journal de santé NVMe, dans l'ordre de la spécification
# (même numérotation que CrystalDiskInfo : 01 à 11 en hexadécimal).
NVME_FIELDS: tuple[tuple[str, str], ...] = (
    ("critical_warning", "Critical Warning"),
    ("temperature", "Composite Temperature"),
    ("available_spare", "Available Spare"),
    ("available_spare_threshold", "Available Spare Threshold"),
    ("percentage_used", "Percentage Used"),
    ("data_units_read", "Data Units Read"),
    ("data_units_written", "Data Units Written"),
    ("host_reads", "Host Read Commands"),
    ("host_writes", "Host Write Commands"),
    ("controller_busy_time", "Controller Busy Time"),
    ("power_cycles", "Power Cycles"),
    ("power_on_hours", "Power On Hours"),
    ("unsafe_shutdowns", "Unsafe Shutdowns"),
    ("media_errors", "Media and Data Integrity Errors"),
    ("num_err_log_entries", "Number of Error Information Log Entries"),
    ("warning_temp_time", "Warning Composite Temperature Time"),
    ("critical_comp_time", "Critical Composite Temperature Time"),
)


# --------------------------------------------------------------------------
# Localisation des exécutables et construction des commandes
# --------------------------------------------------------------------------

def find_smartctl() -> str | None:
    """Chemin absolu de smartctl. /usr/sbin n'est pas toujours dans le PATH utilisateur."""
    search = os.pathsep.join([os.environ.get("PATH", ""), "/usr/sbin", "/sbin", "/usr/local/sbin"])
    return shutil.which("smartctl", path=search)


def helper_installed(path: str = HELPER_PATH) -> bool:
    return os.path.isfile(path) and os.access(path, os.X_OK)


def is_valid_device_path(path: str) -> bool:
    return DEVICE_PATH_RE.fullmatch(path) is not None


def build_scan_command(helper: str | None, smartctl: str | None) -> list[str]:
    """Commande de scan, exécutée avec les droits root.

    Sans root, smartctl --scan identifie un disque SATA comme « scsi » : le
    scan doit donc lui aussi passer par pkexec pour obtenir le bon type (sat).
    """
    if helper:
        return [PKEXEC, helper, "scan"]
    if smartctl:
        return [PKEXEC, smartctl, "--scan", "--json"]
    raise SmartError(SmartErrorKind.SMARTCTL_MISSING)


def build_report_command(
    disk: Disk, helper: str | None, smartctl: str | None, device_type: str | None = None
) -> list[str]:
    """Commande de lecture du rapport complet d'un disque.

    `device_type` permet de forcer -d (ex. "sat" pour un bridge USB) ; par
    défaut on reprend le type renvoyé par le scan.
    """
    dtype = device_type if device_type is not None else disk.device_type
    if not is_valid_device_path(disk.path):
        raise SmartError(SmartErrorKind.HELPER_REFUSED, f"chemin refusé : {disk.path!r}")
    if dtype and dtype not in ALLOWED_DEVICE_TYPES:
        raise SmartError(SmartErrorKind.HELPER_REFUSED, f"type refusé : {dtype!r}")
    if helper:
        return [PKEXEC, helper, "report", disk.path, *([dtype] if dtype else [])]
    if smartctl:
        return [PKEXEC, smartctl, "-a", "--json", *(["-d", dtype] if dtype else []), disk.path]
    raise SmartError(SmartErrorKind.SMARTCTL_MISSING)


# --------------------------------------------------------------------------
# Décodage commun
# --------------------------------------------------------------------------

def _messages(data: dict[str, Any]) -> tuple[str, ...]:
    msgs = data.get("smartctl", {}).get("messages", [])
    return tuple(str(m.get("string", "")) for m in msgs if isinstance(m, dict))


def _load(stdout: str, exit_code: int, stderr: str) -> dict[str, Any]:
    """Charge le JSON de smartctl ou explique pourquoi il est absent.

    pkexec utilise les codes 126 et 127, qui pourraient en théorie être aussi
    des combinaisons de bits de smartctl. On lève l'ambiguïté ainsi : si stdout
    contient du JSON, c'est smartctl qui a répondu.
    """
    try:
        data = json.loads(stdout) if stdout.strip() else None
    except json.JSONDecodeError:
        data = None
    if isinstance(data, dict) and "smartctl" in data:
        return data

    err = stderr.strip()
    if exit_code == PKEXEC_DISMISSED:
        raise SmartError(SmartErrorKind.AUTH_CANCELLED, err)
    if exit_code == PKEXEC_NOT_AUTHORIZED:
        if "cannot run program" in err.lower() or "no such file" in err.lower():
            raise SmartError(SmartErrorKind.SMARTCTL_MISSING, err)
        raise SmartError(SmartErrorKind.AUTH_DENIED, err)
    if err.startswith("smartview-helper:"):
        raise SmartError(SmartErrorKind.HELPER_REFUSED, err)
    raise SmartError(SmartErrorKind.INVALID_OUTPUT, err or f"code de sortie {exit_code}")


def decode_exit_status(data: dict[str, Any], process_exit_code: int) -> SmartctlExit:
    """Le JSON contient lui-même le code de retour : on le préfère à celui du processus."""
    value = data.get("smartctl", {}).get("exit_status", process_exit_code)
    return SmartctlExit(int(value) & 0xFF)


def _raise_if_fatal(status: SmartctlExit, messages: tuple[str, ...]) -> None:
    if not status.is_fatal:
        return
    text = "\n".join(messages)
    low = text.lower()
    if "permission denied" in low or "operation not permitted" in low:
        raise SmartError(SmartErrorKind.PERMISSION_DENIED, text)
    if "unknown usb bridge" in low:
        raise SmartError(SmartErrorKind.USB_BRIDGE_UNKNOWN, text)
    if "unable to detect device type" in low or "please specify device type" in low:
        raise SmartError(SmartErrorKind.UNKNOWN_DEVICE_TYPE, text)
    raise SmartError(SmartErrorKind.DEVICE_OPEN_FAILED, text)


def retry_device_type(error: SmartError, attempted_type: str) -> str | None:
    """Type -d à essayer après un échec, ou None s'il ne faut pas réessayer.

    Un bridge USB non reconnu est le plus souvent un adaptateur SAT : on
    réessaie une seule fois avec -d sat.
    """
    if error.kind in (SmartErrorKind.USB_BRIDGE_UNKNOWN, SmartErrorKind.UNKNOWN_DEVICE_TYPE) \
            and attempted_type != "sat":
        return "sat"
    return None


# --------------------------------------------------------------------------
# Scan
# --------------------------------------------------------------------------

def parse_scan(stdout: str, exit_code: int = 0, stderr: str = "") -> list[Disk]:
    data = _load(stdout, exit_code, stderr)
    disks: list[Disk] = []
    for dev in data.get("devices", []):
        name = dev.get("name")
        if not isinstance(name, str):
            continue
        disks.append(Disk(path=name, device_type=str(dev.get("type", "")),
                          protocol=str(dev.get("protocol", ""))))
    return disks


# --------------------------------------------------------------------------
# Rapport
# --------------------------------------------------------------------------

def _int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _str(data: dict[str, Any], *keys: str) -> str:
    for key in keys:
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _capacity(data: dict[str, Any]) -> int | None:
    cap = _int(data.get("user_capacity", {}).get("bytes"))
    if cap:
        return cap
    cap = _int(data.get("nvme_total_capacity"))
    if cap:
        return cap
    namespaces = data.get("nvme_namespaces") or []
    if namespaces:
        return _int(namespaces[0].get("capacity", {}).get("bytes"))
    return None


def _kind(data: dict[str, Any]) -> DriveKind:
    protocol = data.get("device", {}).get("protocol", "")
    if protocol == "NVMe" or "nvme_smart_health_information_log" in data:
        return DriveKind.NVME
    rate = data.get("rotation_rate")
    if rate == 0:
        return DriveKind.SSD
    if isinstance(rate, int) and rate > 0:
        return DriveKind.HDD
    return DriveKind.UNKNOWN


def _interface(data: dict[str, Any]) -> str:
    device = data.get("device", {})
    protocol = device.get("protocol", "")
    if protocol == "NVMe":
        version = data.get("nvme_version", {}).get("string", "")
        return f"NVMe {version}".strip()
    if protocol == "ATA":
        parts = [data.get("sata_version", {}).get("string", "") or "ATA"]
        speed = data.get("interface_speed", {})
        current = speed.get("current", {}).get("string")
        maxi = speed.get("max", {}).get("string")
        if current and maxi and current != maxi:
            parts.append(f"{current} (max {maxi})")
        elif current or maxi:
            parts.append(current or maxi)
        text = " · ".join(parts)
    else:
        text = protocol
    # Sous Linux, un disque SATA interne est lui aussi de type "sat" : on ne
    # signale que les types propres aux bridges USB (usbjmicron, sntasmedia…).
    dtype = device.get("type", "")
    if dtype.startswith(("usb", "snt")):
        text = f"{text} (via {dtype})" if text else dtype
    return text


def _temperature(data: dict[str, Any]) -> int | None:
    temp = _int(data.get("temperature", {}).get("current"))
    if temp is not None:
        return temp
    return _int(data.get("nvme_smart_health_information_log", {}).get("temperature"))


def _ata_attributes(data: dict[str, Any]) -> tuple[SmartAttribute, ...]:
    table = data.get("ata_smart_attributes", {}).get("table", [])
    attrs: list[SmartAttribute] = []
    for row in table:
        raw = row.get("raw", {})
        flags = row.get("flags", {})
        attrs.append(SmartAttribute(
            id=int(row.get("id", 0)),
            name=str(row.get("name", "")),
            value=_int(row.get("value")),
            worst=_int(row.get("worst")),
            threshold=_int(row.get("thresh")),
            raw_value=_int(raw.get("value")) or 0,
            raw_string=str(raw.get("string", raw.get("value", ""))),
            prefailure=bool(flags.get("prefailure", False)),
            when_failed=str(row.get("when_failed", "")),
        ))
    return tuple(attrs)


def _nvme_attributes(log: dict[str, Any]) -> tuple[SmartAttribute, ...]:
    attrs: list[SmartAttribute] = []
    for index, (key, label) in enumerate(NVME_FIELDS, start=1):
        value = _int(log.get(key))
        if value is None:
            continue
        attrs.append(SmartAttribute(
            id=index, name=label, value=None, worst=None, threshold=None,
            raw_value=value, raw_string=str(value),
        ))
    return tuple(attrs)


def _nvme_health(log: dict[str, Any]) -> NvmeHealthLog | None:
    if not log:
        return None
    return NvmeHealthLog(
        critical_warning=_int(log.get("critical_warning")) or 0,
        available_spare=_int(log.get("available_spare")) or 0,
        available_spare_threshold=_int(log.get("available_spare_threshold")) or 0,
        percentage_used=_int(log.get("percentage_used")) or 0,
        media_errors=_int(log.get("media_errors")) or 0,
    )


def parse_report(disk: Disk, stdout: str, exit_code: int = 0, stderr: str = "") -> SmartReport:
    """Transforme la sortie de `smartctl -a --json` en SmartReport.

    Lève SmartError si aucune donnée exploitable n'a pu être lue. Un disque
    sans SMART n'est pas une erreur : smart_available vaut alors False.
    """
    data = _load(stdout, exit_code, stderr)
    status = decode_exit_status(data, exit_code)
    messages = _messages(data)
    _raise_if_fatal(status, messages)

    support = data.get("smart_support", {})
    nvme_log = data.get("nvme_smart_health_information_log", {})
    available = support.get("available")
    if available is None and nvme_log:
        available = True  # certaines versions ne publient pas smart_support pour le NVMe
    enabled = support.get("enabled")
    if enabled is None and nvme_log:
        enabled = True
    passed = data.get("smart_status", {}).get("passed")

    return SmartReport(
        disk=disk,
        model=_str(data, "model_name", "scsi_model_name", "scsi_product"),
        serial=_str(data, "serial_number"),
        firmware=_str(data, "firmware_version", "scsi_revision"),
        capacity_bytes=_capacity(data),
        interface=_interface(data),
        kind=_kind(data),
        temperature_c=_temperature(data),
        power_on_hours=_int(data.get("power_on_time", {}).get("hours")),
        power_cycles=_int(data.get("power_cycle_count")),
        smart_available=available if isinstance(available, bool) else None,
        smart_enabled=enabled if isinstance(enabled, bool) else None,
        smart_passed=passed if isinstance(passed, bool) else None,
        attributes=_nvme_attributes(nvme_log) if nvme_log else _ata_attributes(data),
        nvme_log=_nvme_health(nvme_log),
        exit_status=status,
        messages=messages,
    )
