"""Noms français et explications des attributs SMART.

Les attributs sont identifiés par le NOM que donne smartctl, et non par leur
ID : la signification d'un ID varie selon le constructeur, alors que smartctl
nomme chaque attribut d'après sa base de disques (drivedb). Un nom absent de
ces tables est affiché tel quel, avec des espaces à la place des « _ ».
"""

from __future__ import annotations

from dataclasses import dataclass

from .models import SmartAttribute


@dataclass(frozen=True)
class AttributeInfo:
    label: str        # nom affiché, en français
    description: str  # ce que mesure l'attribut et comment lire sa valeur


def _info(label: str, description: str) -> AttributeInfo:
    return AttributeInfo(label, description)


_CRC = _info(
    "Erreurs de transmission (CRC)",
    "Erreurs de transfert entre le disque et l'ordinateur. Elles viennent le plus "
    "souvent du câble ou du connecteur, pas du disque lui-même. Le brut devrait "
    "rester stable.")
_PROGRAM_FAIL = _info(
    "Échecs d'écriture (flash)",
    "Nombre d'échecs de programmation (écriture) de cellules de mémoire flash. "
    "Le brut devrait rester faible ; s'il augmente, la mémoire s'use.")
_ERASE_FAIL = _info(
    "Échecs d'effacement (flash)",
    "Nombre d'échecs d'effacement de blocs de mémoire flash. Le brut devrait "
    "rester faible ; s'il augmente, la mémoire s'use.")
_LIFE_LEFT = _info(
    "Durée de vie restante",
    "Estimation de la durée de vie restante du SSD. La valeur actuelle part de "
    "100 et diminue avec l'usure ; près du seuil, prévoyez un remplacement.")

# Attributs ATA, par nom smartctl.
ATA_ATTRIBUTES: dict[str, AttributeInfo] = {
    "Raw_Read_Error_Rate": _info(
        "Erreurs de lecture",
        "Taux d'erreurs matérielles lors de la lecture du support. Le brut est "
        "souvent codé par le constructeur (il peut être très élevé sur un disque "
        "sain) : fiez-vous plutôt à la valeur actuelle, qui doit rester au-dessus "
        "du seuil."),
    "Throughput_Performance": _info(
        "Performances de débit",
        "Performance de débit mesurée par le constructeur. Une baisse de la valeur "
        "actuelle peut annoncer un problème."),
    "Spin_Up_Time": _info(
        "Temps de démarrage du moteur",
        "Temps mis par les plateaux pour atteindre leur vitesse de rotation. Une "
        "valeur actuelle en baisse peut signaler un problème de moteur ou "
        "d'alimentation."),
    "Start_Stop_Count": _info(
        "Démarrages et arrêts du moteur",
        "Nombre de cycles de démarrage et d'arrêt des plateaux. Informatif."),
    "Reallocated_Sector_Ct": _info(
        "Secteurs réalloués",
        "Nombre de secteurs défectueux remplacés par des secteurs de réserve. Le "
        "brut devrait rester à 0 ; s'il augmente, la surface se dégrade : "
        "surveillez le disque et sauvegardez vos données."),
    "Seek_Error_Rate": _info(
        "Erreurs de positionnement",
        "Erreurs de positionnement des têtes de lecture. Le brut est souvent codé "
        "par le constructeur : fiez-vous plutôt à la valeur actuelle."),
    "Seek_Time_Performance": _info(
        "Performances de positionnement",
        "Performance moyenne du positionnement des têtes. Une baisse de la valeur "
        "actuelle peut signaler un problème mécanique."),
    "Power_On_Hours": _info(
        "Heures de fonctionnement",
        "Durée totale de mise sous tension, en heures (l'unité peut différer sur "
        "certains modèles). Informatif."),
    "Spin_Retry_Count": _info(
        "Nouvelles tentatives de démarrage",
        "Nombre de fois où le moteur a dû réessayer de démarrer. Le brut devrait "
        "rester à 0 ; s'il augmente, le moteur ou l'alimentation peuvent être en "
        "cause."),
    "Calibration_Retry_Count": _info(
        "Nouvelles tentatives de calibrage",
        "Nombre de calibrages des têtes qui ont dû être recommencés. Un brut qui "
        "augmente peut annoncer un problème mécanique."),
    "Power_Cycle_Count": _info(
        "Nombre de mises sous tension",
        "Nombre de cycles complets d'allumage et d'extinction. Informatif."),
    "Program_Fail_Count": _PROGRAM_FAIL,
    "Program_Fail_Cnt_Total": _PROGRAM_FAIL,
    "Erase_Fail_Count": _ERASE_FAIL,
    "Erase_Fail_Count_Total": _ERASE_FAIL,
    "Erase_Fail_Count_Chip": _info(
        "Échecs d'effacement (par puce)",
        "Nombre d'échecs d'effacement de blocs, compté par puce de mémoire flash. "
        "Le brut devrait rester faible ; s'il augmente, la mémoire s'use."),
    "Wear_Leveling_Count": _info(
        "Usure de la mémoire flash",
        "Indicateur d'usure des cellules flash. La valeur actuelle part de 100 et "
        "diminue avec l'usure ; près du seuil, le SSD approche de sa fin de vie."),
    "Avg_Write/Erase_Count": _info(
        "Cycles d'écriture-effacement moyens",
        "Nombre moyen de cycles d'écriture-effacement subis par les blocs de "
        "mémoire flash. Le brut augmente avec l'utilisation ; la valeur actuelle "
        "diminue à mesure que le SSD s'use."),
    "Perc_Write/Erase_Count": _info(
        "Statistiques d'écriture-effacement",
        "Statistiques d'usure de la mémoire flash, dans un format propre au "
        "constructeur. Informatif."),
    "Used_Rsvd_Blk_Cnt_Tot": _info(
        "Blocs de réserve utilisés",
        "Nombre de blocs de réserve déjà utilisés pour remplacer des blocs "
        "défectueux. Le brut devrait rester faible."),
    "Available_Reservd_Space": _info(
        "Réserve disponible",
        "Part des blocs de réserve encore disponibles pour remplacer les blocs "
        "défectueux. La valeur actuelle diminue quand la réserve est consommée."),
    "Unexpect_Power_Loss_Ct": _info(
        "Coupures de courant inattendues",
        "Nombre d'arrêts sans extinction propre (coupure, appui long sur le "
        "bouton). Sans gravité isolément, mais des coupures fréquentes augmentent "
        "le risque de corruption des données."),
    "POR_Recovery_Count": _info(
        "Récupérations après coupure",
        "Nombre de démarrages ayant suivi une coupure de courant inattendue. "
        "Informatif."),
    "Runtime_Bad_Block": _info(
        "Blocs défectueux détectés en service",
        "Nombre de blocs de mémoire trouvés défectueux pendant l'utilisation. Le "
        "brut devrait rester à 0 ou très faible."),
    "End-to-End_Error": _info(
        "Erreurs de bout en bout",
        "Erreurs de contrôle d'intégrité des données entre la mémoire cache du "
        "disque et le support. Le brut devrait rester à 0."),
    "Reported_Uncorrect": _info(
        "Erreurs non corrigibles signalées",
        "Nombre d'erreurs que le code correcteur (ECC) n'a pas pu corriger. Le brut "
        "devrait rester à 0 ; sinon, des données ont pu être perdues."),
    "Command_Timeout": _info(
        "Commandes expirées",
        "Nombre de commandes qui n'ont pas abouti à temps. Le format du brut varie "
        "selon le constructeur, et il est souvent non nul sur des disques sains : "
        "SmartView ne l'utilise pas pour l'état de santé."),
    "High_Fly_Writes": _info(
        "Écritures avec tête trop haute",
        "Écritures effectuées alors que la tête volait trop haut au-dessus du "
        "plateau. Un brut qui augmente peut signaler un problème mécanique ou des "
        "vibrations."),
    "Airflow_Temperature_Cel": _info(
        "Température de l'air",
        "Température de l'air à l'intérieur du disque, en °C. Informatif."),
    "G-Sense_Error_Rate": _info(
        "Chocs détectés",
        "Nombre d'erreurs provoquées par des chocs ou des vibrations. Utile "
        "surtout pour les ordinateurs portables."),
    "Power-Off_Retract_Count": _info(
        "Rangements d'urgence des têtes",
        "Nombre de fois où les têtes ont été rangées en urgence, à cause d'une "
        "coupure de courant. Informatif."),
    "Load_Cycle_Count": _info(
        "Cycles de chargement des têtes",
        "Nombre de fois où les têtes ont été rangées sur leur rampe de repos puis "
        "relevées. Les disques sont prévus pour des centaines de milliers de "
        "cycles ; une hausse très rapide use le mécanisme."),
    "Temperature_Celsius": _info(
        "Température",
        "Température du disque en °C. Le brut regroupe souvent la température "
        "actuelle, la minimale et la maximale. Voir aussi la tuile Température."),
    "Hardware_ECC_Recovered": _info(
        "Erreurs corrigées par ECC",
        "Nombre d'erreurs corrigées à la volée par le code correcteur. Le brut est "
        "souvent élevé et codé par le constructeur : informatif."),
    "Reallocated_Event_Count": _info(
        "Événements de réallocation",
        "Nombre d'opérations de réallocation de secteurs, réussies ou non. Le brut "
        "devrait rester à 0."),
    "Current_Pending_Sector": _info(
        "Secteurs en attente de réallocation",
        "Secteurs instables, en attente d'être relus ou remplacés. Le brut devrait "
        "rester à 0 ; sinon, des lectures ont échoué : sauvegardez vos données."),
    "Offline_Uncorrectable": _info(
        "Secteurs non corrigibles hors ligne",
        "Secteurs impossibles à lire lors des vérifications automatiques en "
        "arrière-plan. Le brut devrait rester à 0."),
    "UDMA_CRC_Error_Count": _CRC,
    "SATA_CRC_Error": _CRC,
    "CRC_Error_Count": _CRC,
    "Multi_Zone_Error_Rate": _info(
        "Erreurs d'écriture",
        "Erreurs détectées lors de l'écriture des données. Un brut qui augmente "
        "peut signaler une dégradation."),
    "Head_Flying_Hours": _info(
        "Heures de vol des têtes",
        "Temps passé par les têtes en position de lecture ou d'écriture. "
        "Informatif."),
    "Total_LBAs_Written": _info(
        "Volume total écrit (blocs)",
        "Quantité totale de données écrites, en blocs logiques (souvent de 512 "
        "octets). Informatif ; utile pour estimer l'usure d'un SSD."),
    "Total_LBAs_Read": _info(
        "Volume total lu (blocs)",
        "Quantité totale de données lues, en blocs logiques (souvent de 512 "
        "octets). Informatif."),
    "Total_Writes_GiB": _info(
        "Volume total écrit (Gio)",
        "Quantité totale de données écrites par l'ordinateur, en gibioctets. "
        "Informatif ; utile pour estimer l'usure d'un SSD."),
    "Total_Reads_GiB": _info(
        "Volume total lu (Gio)",
        "Quantité totale de données lues par l'ordinateur, en gibioctets. "
        "Informatif."),
    "TLC_NAND_GB_Writes": _info(
        "Écritures dans la mémoire flash (Go)",
        "Quantité de données réellement écrites dans la mémoire flash, en "
        "gigaoctets. Elle peut dépasser le volume écrit par l'ordinateur "
        "(amplification d'écriture). Informatif."),
    "Thermal_Throttle": _info(
        "Bridage thermique",
        "Indique si le SSD a réduit ses performances pour limiter sa température. "
        "Informatif."),
    "Lifetime_Remaining%": _LIFE_LEFT,
    "Percent_Lifetime_Remain": _LIFE_LEFT,
    "SSD_Life_Left": _LIFE_LEFT,
    "Media_Wearout_Indicator": _info(
        "Indicateur d'usure",
        "Usure de la mémoire flash. La valeur actuelle part de 100 et diminue avec "
        "l'usure ; près du seuil, prévoyez un remplacement."),
    "Unknown_Attribute": _info(
        "Attribut inconnu",
        "Attribut que smartctl ne sait pas nommer pour ce modèle."),
}

# Champs NVMe, par nom anglais (NVME_FIELDS dans models.py).
NVME_ATTRIBUTES: dict[str, AttributeInfo] = {
    "Critical Warning": _info(
        "Avertissement critique",
        "Indicateurs d'alerte du contrôleur : réserve faible, température, "
        "fiabilité dégradée, passage en lecture seule… Doit valoir 0."),
    "Composite Temperature": _info(
        "Température",
        "Température du SSD en °C. Voir aussi la tuile Température."),
    "Available Spare": _info(
        "Réserve disponible (%)",
        "Pourcentage de blocs de réserve encore disponibles. Problème s'il passe "
        "sous le seuil de réserve."),
    "Available Spare Threshold": _info(
        "Seuil de réserve (%)",
        "En dessous de ce pourcentage de réserve disponible, le SSD déclenche un "
        "avertissement critique."),
    "Percentage Used": _info(
        "Usure (%)",
        "Estimation de l'usure par rapport à la durée de vie prévue par le "
        "constructeur. 100 % signifie que la durée de vie nominale est atteinte ; "
        "la valeur peut dépasser 100."),
    "Data Units Read": _info(
        "Données lues",
        "Quantité lue par l'ordinateur, en unités de 512 000 octets (une unité "
        "vaut environ 0,5 Mo). Informatif."),
    "Data Units Written": _info(
        "Données écrites",
        "Quantité écrite par l'ordinateur, en unités de 512 000 octets (une unité "
        "vaut environ 0,5 Mo). Informatif ; utile pour estimer l'usure."),
    "Host Read Commands": _info(
        "Commandes de lecture",
        "Nombre de commandes de lecture reçues de l'ordinateur. Informatif."),
    "Host Write Commands": _info(
        "Commandes d'écriture",
        "Nombre de commandes d'écriture reçues de l'ordinateur. Informatif."),
    "Controller Busy Time": _info(
        "Temps d'activité du contrôleur",
        "Temps passé par le contrôleur à traiter des commandes, en minutes. "
        "Informatif."),
    "Power Cycles": _info(
        "Nombre de mises sous tension",
        "Nombre de cycles complets d'allumage et d'extinction. Informatif."),
    "Power On Hours": _info(
        "Heures de fonctionnement",
        "Durée totale de mise sous tension, en heures. Informatif."),
    "Unsafe Shutdowns": _info(
        "Arrêts non propres",
        "Nombre d'arrêts sans extinction propre (coupure de courant…). Sans "
        "gravité isolément, mais des arrêts fréquents augmentent le risque de "
        "corruption des données."),
    "Media and Data Integrity Errors": _info(
        "Erreurs média et intégrité",
        "Erreurs d'intégrité des données non corrigées, détectées par le "
        "contrôleur. Doit valoir 0."),
    "Number of Error Information Log Entries": _info(
        "Entrées du journal d'erreurs",
        "Nombre d'entrées dans le journal d'erreurs du contrôleur. Souvent non nul "
        "sans gravité (commandes non prises en charge) : informatif."),
    "Warning Composite Temperature Time": _info(
        "Temps au-dessus de la température d'alerte",
        "Minutes passées au-dessus de la température d'alerte fixée par le "
        "constructeur."),
    "Critical Composite Temperature Time": _info(
        "Temps au-dessus de la température critique",
        "Minutes passées au-dessus de la température critique fixée par le "
        "constructeur."),
}

VENDOR_DESCRIPTION = ("Attribut propre au constructeur : sa signification exacte "
                      "dépend du modèle.")

PREFAILURE_NOTE = ("Attribut critique (pre-fail) : si la valeur actuelle descend au "
                   "seuil, une panne est probable.")
OLD_AGE_NOTE = "Attribut d'usure (old-age) : suit le vieillissement normal du disque."


def describe_attribute(attr: SmartAttribute) -> AttributeInfo:
    """Nom français et explication ; repli sur le nom smartctl lisible."""
    info = ATA_ATTRIBUTES.get(attr.name) or NVME_ATTRIBUTES.get(attr.name)
    if info is not None:
        return info
    return AttributeInfo(attr.name.replace("_", " "), VENDOR_DESCRIPTION)


def attribute_label(attr: SmartAttribute) -> str:
    return describe_attribute(attr).label
