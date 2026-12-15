"""Structures de données du core. Aucune dépendance Qt."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, IntFlag


class HealthStatus(Enum):
    """État global d'un disque, du meilleur au pire."""

    GOOD = "good"
    CAUTION = "caution"
    BAD = "bad"
    UNKNOWN = "unknown"


class DriveKind(Enum):
    HDD = "HDD"
    SSD = "SSD"
    NVME = "NVMe"
    UNKNOWN = "?"


class SmartctlExit(IntFlag):
    """Code de retour de smartctl : un champ de bits (cf. man smartctl, « RETURN VALUES »)."""

    COMMAND_LINE_ERROR = 1 << 0     # ligne de commande invalide / type de disque non détecté
    DEVICE_OPEN_FAILED = 1 << 1     # ouverture impossible (droits, disque absent, mode veille)
    SMART_COMMAND_FAILED = 1 << 2   # une commande SMART a échoué ou checksum invalide
    DISK_FAILING = 1 << 3           # SMART status : « DISK FAILING »
    PREFAIL_BELOW_THRESHOLD = 1 << 4  # attribut pre-fail <= seuil
    USAGE_BELOW_THRESHOLD_PAST = 1 << 5  # attribut d'usage <= seuil dans le passé
    ERROR_LOG_HAS_ERRORS = 1 << 6   # journal d'erreurs non vide
    SELF_TEST_LOG_HAS_ERRORS = 1 << 7  # un auto-test a signalé une erreur

    @property
    def is_fatal(self) -> bool:
        """Vrai si smartctl n'a pas pu lire le disque (pas de données exploitables)."""
        return bool(self & (SmartctlExit.COMMAND_LINE_ERROR | SmartctlExit.DEVICE_OPEN_FAILED))


class SmartErrorKind(Enum):
    SMARTCTL_MISSING = "smartctl_missing"
    AUTH_CANCELLED = "auth_cancelled"        # dialogue pkexec fermé (code 126)
    AUTH_DENIED = "auth_denied"              # non autorisé (code 127)
    PERMISSION_DENIED = "permission_denied"  # smartctl lancé sans les droits root
    USB_BRIDGE_UNKNOWN = "usb_bridge_unknown"
    UNKNOWN_DEVICE_TYPE = "unknown_device_type"
    DEVICE_OPEN_FAILED = "device_open_failed"
    INVALID_OUTPUT = "invalid_output"        # pas de JSON exploitable
    HELPER_REFUSED = "helper_refused"        # smartview-helper a rejeté les arguments
    LAUNCH_FAILED = "launch_failed"          # le processus (pkexec) n'a pas pu démarrer
    TIMEOUT = "timeout"


class SmartError(Exception):
    """Erreur empêchant d'obtenir un rapport SMART pour un disque."""

    def __init__(self, kind: SmartErrorKind, detail: str = "") -> None:
        super().__init__(f"{kind.value}: {detail}" if detail else kind.value)
        self.kind = kind
        self.detail = detail


@dataclass(frozen=True)
class Disk:
    """Disque tel que renvoyé par `smartctl --scan`."""

    path: str          # ex. /dev/sda, /dev/nvme0
    device_type: str   # valeur à passer à -d (sat, nvme, scsi, …)
    protocol: str = ""  # ATA, NVMe, SCSI


@dataclass(frozen=True)
class SmartAttribute:
    """Une ligne du tableau d'attributs.

    Pour le NVMe, il n'y a ni valeur normalisée, ni pire, ni seuil : ces champs
    valent None et seule la valeur brute est renseignée.
    """

    id: int
    name: str
    value: int | None
    worst: int | None
    threshold: int | None
    raw_value: int
    raw_string: str
    prefailure: bool = False
    when_failed: str = ""  # "", "now" ou "past" (ATA uniquement)


@dataclass(frozen=True)
class NvmeHealthLog:
    """Champs du `nvme_smart_health_information_log` utiles au calcul de l'état."""

    critical_warning: int
    available_spare: int
    available_spare_threshold: int
    percentage_used: int
    media_errors: int


@dataclass(frozen=True)
class SmartReport:
    disk: Disk
    model: str = ""
    serial: str = ""
    firmware: str = ""
    capacity_bytes: int | None = None
    interface: str = ""
    kind: DriveKind = DriveKind.UNKNOWN
    temperature_c: int | None = None
    power_on_hours: int | None = None
    power_cycles: int | None = None
    smart_available: bool | None = None
    smart_enabled: bool | None = None
    smart_passed: bool | None = None
    attributes: tuple[SmartAttribute, ...] = ()
    nvme_log: NvmeHealthLog | None = None
    exit_status: SmartctlExit = SmartctlExit(0)
    messages: tuple[str, ...] = field(default=())


@dataclass(frozen=True)
class HealthAssessment:
    status: HealthStatus
    reasons: tuple[str, ...] = ()
