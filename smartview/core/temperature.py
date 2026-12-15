"""Niveau de température : Normale / Chaude / Trop chaude.

Purement informatif : n'a AUCUN effet sur l'état de santé (health.assess).
Les seuils sont choisis à partir des plages de fonctionnement courantes ; ce
ne sont pas ceux d'un constructeur.
"""

from __future__ import annotations

from .models import (
    DriveKind,
    SmartReport,
    TemperatureAssessment,
    TemperatureLevel,
    TemperatureThresholds,
)

HDD_THRESHOLDS = TemperatureThresholds(warm=45, hot=55)
SSD_THRESHOLDS = TemperatureThresholds(warm=60, hot=70)

# Type de disque -> (nom affiché, seuils). Modifier ici suffit à changer la règle.
# Type inconnu : seuils du disque dur, les plus prudents.
TEMPERATURE_THRESHOLDS: dict[DriveKind, tuple[str, TemperatureThresholds]] = {
    DriveKind.HDD: ("disque dur", HDD_THRESHOLDS),
    DriveKind.SSD: ("SSD", SSD_THRESHOLDS),
    DriveKind.NVME: ("SSD", SSD_THRESHOLDS),
    DriveKind.UNKNOWN: ("type inconnu", HDD_THRESHOLDS),
}


def assess_temperature(report: SmartReport) -> TemperatureAssessment:
    profile, thresholds = TEMPERATURE_THRESHOLDS[report.kind]
    celsius = report.temperature_c
    if celsius is None:
        level = TemperatureLevel.UNKNOWN
    elif celsius >= thresholds.hot:
        level = TemperatureLevel.HOT
    elif celsius >= thresholds.warm:
        level = TemperatureLevel.WARM
    else:
        level = TemperatureLevel.NORMAL
    return TemperatureAssessment(level, celsius, profile, thresholds)


def temperature_ranges(thresholds: TemperatureThresholds) -> dict[TemperatureLevel, str]:
    """Plages lisibles : « moins de 45 °C », « de 45 à 54 °C », « 55 °C et plus »."""
    return {
        TemperatureLevel.NORMAL: f"moins de {thresholds.warm} °C",
        TemperatureLevel.WARM: f"de {thresholds.warm} à {thresholds.hot - 1} °C",
        TemperatureLevel.HOT: f"{thresholds.hot} °C et plus",
    }
