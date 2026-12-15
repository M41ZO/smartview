"""Calcul de l'état global d'un disque : Bon / Attention / Mauvais / Inconnu."""

from __future__ import annotations

from .models import HealthAssessment, HealthStatus, SmartctlExit, SmartReport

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


def assess(report: SmartReport) -> HealthAssessment:
    if report.smart_available is False:
        return HealthAssessment(HealthStatus.UNKNOWN, ("SMART non disponible sur ce disque",))
    if report.smart_enabled is False:
        return HealthAssessment(HealthStatus.UNKNOWN, ("SMART désactivé sur ce disque",))

    bad: list[str] = []
    caution: list[str] = []

    if report.smart_passed is False:
        bad.append("le test SMART global a échoué")
    if report.exit_status & SmartctlExit.DISK_FAILING and report.smart_passed is not False:
        bad.append("smartctl signale un disque en échec")
    if report.exit_status & SmartctlExit.PREFAIL_BELOW_THRESHOLD:
        bad.append("smartctl signale un attribut pre-fail sous son seuil")
    if report.exit_status & SmartctlExit.USAGE_BELOW_THRESHOLD_PAST:
        caution.append("smartctl signale un attribut passé sous son seuil par le passé")

    for attr in report.attributes:
        label = f"{attr.id} ({attr.name})"
        if (attr.prefailure and attr.value is not None and attr.threshold
                and attr.value <= attr.threshold):
            bad.append(f"attribut pre-fail {label} au seuil : {attr.value} ≤ {attr.threshold}")
        elif attr.when_failed == "past":
            caution.append(f"attribut {label} sous son seuil par le passé")
        if attr.id in CAUTION_RAW_ATTRIBUTES and attr.raw_value > 0 and report.nvme_log is None:
            caution.append(f"{CAUTION_RAW_ATTRIBUTES[attr.id]} : {attr.raw_value}")

    log = report.nvme_log
    if log is not None:
        if log.critical_warning:
            bad.append(f"avertissement critique NVMe (0x{log.critical_warning:02x})")
        if log.available_spare_threshold and log.available_spare < log.available_spare_threshold:
            bad.append(f"réserve disponible {log.available_spare} % "
                       f"sous le seuil de {log.available_spare_threshold} %")
        if log.media_errors > 0:
            caution.append(f"erreurs média / intégrité : {log.media_errors}")
        if log.percentage_used >= NVME_PERCENTAGE_USED_CAUTION:
            caution.append(f"usure : {log.percentage_used} %")

    if bad:
        return HealthAssessment(HealthStatus.BAD, tuple(bad + caution))
    if caution:
        return HealthAssessment(HealthStatus.CAUTION, tuple(caution))
    if report.smart_passed is None and not report.attributes:
        return HealthAssessment(HealthStatus.UNKNOWN, ("aucune donnée SMART lue",))
    return HealthAssessment(HealthStatus.GOOD)
