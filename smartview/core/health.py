"""Calcul de l'état global d'un disque : Bon / Attention / Mauvais / Inconnu.

En plus de l'état et de ses raisons, assess() indique quels attributs du
tableau expliquent cet état (attribute_issues), pour que l'UI puisse les
mettre en évidence sans dupliquer les règles.
"""

from __future__ import annotations

from .attributes import attribute_label
from .models import (
    AttributeIssue,
    HealthAssessment,
    HealthStatus,
    SmartctlExit,
    SmartReport,
    nvme_attribute_id,
)

# Attributs ATA dont une valeur brute non nulle déclenche « Attention ».
# Ajouter ou retirer un identifiant ici suffit à changer la règle.
# 188 (Command_Timeout) est volontairement exclu : son brut est un compteur
# cumulatif dont le format varie selon le constructeur (non nul sur des
# disques sains). Il reste affiché dans le tableau.
CAUTION_RAW_ATTRIBUTES: dict[int, str] = {
    5: "secteurs réalloués",
    187: "erreurs non corrigibles signalées",
    196: "événements de réallocation",
    197: "secteurs en attente de réallocation",
    198: "secteurs non corrigibles hors ligne",
}

# NVMe : seuil d'usure (Percentage Used) à partir duquel on passe en « Attention ».
NVME_PERCENTAGE_USED_CAUTION = 90


class _Findings:
    """Accumule les raisons, globales ou liées à un attribut du tableau."""

    def __init__(self) -> None:
        self.bad: list[str] = []
        self.caution: list[str] = []
        self.issues: dict[int, AttributeIssue] = {}

    def add(self, status: HealthStatus, reason: str, attribute_id: int | None = None) -> None:
        (self.bad if status is HealthStatus.BAD else self.caution).append(reason)
        if attribute_id is None:
            return
        previous = self.issues.get(attribute_id)
        if previous is None:
            self.issues[attribute_id] = AttributeIssue(status, (reason,))
        else:
            worst = HealthStatus.BAD if HealthStatus.BAD in (status, previous.status) else status
            self.issues[attribute_id] = AttributeIssue(worst, previous.reasons + (reason,))


def assess(report: SmartReport) -> HealthAssessment:
    if report.smart_available is False:
        return HealthAssessment(HealthStatus.UNKNOWN, ("SMART non disponible sur ce disque",))
    if report.smart_enabled is False:
        return HealthAssessment(HealthStatus.UNKNOWN, ("SMART désactivé sur ce disque",))

    BAD, CAUTION = HealthStatus.BAD, HealthStatus.CAUTION
    found = _Findings()

    if report.smart_passed is False:
        found.add(BAD, "le test SMART global a échoué")
    if report.exit_status & SmartctlExit.DISK_FAILING and report.smart_passed is not False:
        found.add(BAD, "smartctl signale un disque en échec")
    if report.exit_status & SmartctlExit.PREFAIL_BELOW_THRESHOLD:
        found.add(BAD, "smartctl signale un attribut pre-fail sous son seuil")
    if report.exit_status & SmartctlExit.USAGE_BELOW_THRESHOLD_PAST:
        found.add(CAUTION, "smartctl signale un attribut passé sous son seuil par le passé")

    for attr in report.attributes:
        label = f"{attr.id} ({attribute_label(attr)})"
        if (attr.prefailure and attr.value is not None and attr.threshold
                and attr.value <= attr.threshold):
            found.add(BAD, f"attribut pre-fail {label} au seuil : {attr.value}\u00a0≤\u00a0{attr.threshold}",
                      attr.id)
        elif attr.when_failed == "past":
            found.add(CAUTION, f"attribut {label} sous son seuil par le passé", attr.id)
        if attr.id in CAUTION_RAW_ATTRIBUTES and attr.raw_value > 0 and report.nvme_log is None:
            found.add(CAUTION, f"{CAUTION_RAW_ATTRIBUTES[attr.id]} : {attr.raw_value}", attr.id)

    log = report.nvme_log
    if log is not None:
        if log.critical_warning:
            found.add(BAD, f"avertissement critique NVMe (0x{log.critical_warning:02x})",
                      nvme_attribute_id("critical_warning"))
        if log.available_spare_threshold and log.available_spare < log.available_spare_threshold:
            found.add(BAD, f"réserve disponible {log.available_spare} % "
                           f"sous le seuil de {log.available_spare_threshold} %",
                      nvme_attribute_id("available_spare"))
        if log.media_errors > 0:
            found.add(CAUTION, f"erreurs média / intégrité : {log.media_errors}",
                      nvme_attribute_id("media_errors"))
        if log.percentage_used >= NVME_PERCENTAGE_USED_CAUTION:
            found.add(CAUTION, f"usure : {log.percentage_used} %",
                      nvme_attribute_id("percentage_used"))

    if found.bad:
        return HealthAssessment(BAD, tuple(found.bad + found.caution), found.issues)
    if found.caution:
        return HealthAssessment(CAUTION, tuple(found.caution), found.issues)
    if report.smart_passed is None and not report.attributes:
        return HealthAssessment(HealthStatus.UNKNOWN, ("aucune donnée SMART lue",))
    return HealthAssessment(HealthStatus.GOOD)
