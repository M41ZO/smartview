"""Noms français des attributs SMART.

Les attributs sont identifiés par le NOM que donne smartctl, et non par leur
ID : la signification d'un ID varie selon le constructeur, alors que smartctl
nomme chaque attribut d'après sa base de disques (drivedb). Un nom absent de
ces tables est affiché tel quel, avec des espaces à la place des « _ ».
"""

from __future__ import annotations

from .models import SmartAttribute

# Attributs ATA : nom smartctl -> nom français.
ATA_LABELS: dict[str, str] = {
    "Raw_Read_Error_Rate": "Erreurs de lecture",
    "Throughput_Performance": "Performances de débit",
    "Spin_Up_Time": "Temps de démarrage du moteur",
    "Start_Stop_Count": "Démarrages et arrêts du moteur",
    "Reallocated_Sector_Ct": "Secteurs réalloués",
    "Seek_Error_Rate": "Erreurs de positionnement",
    "Seek_Time_Performance": "Performances de positionnement",
    "Power_On_Hours": "Heures de fonctionnement",
    "Spin_Retry_Count": "Nouvelles tentatives de démarrage",
    "Calibration_Retry_Count": "Nouvelles tentatives de calibrage",
    "Power_Cycle_Count": "Nombre de mises sous tension",
    "Program_Fail_Count": "Échecs d'écriture (flash)",
    "Program_Fail_Cnt_Total": "Échecs d'écriture (flash)",
    "Erase_Fail_Count": "Échecs d'effacement (flash)",
    "Erase_Fail_Count_Total": "Échecs d'effacement (flash)",
    "Erase_Fail_Count_Chip": "Échecs d'effacement (par puce)",
    "Wear_Leveling_Count": "Usure de la mémoire flash",
    "Avg_Write/Erase_Count": "Cycles d'écriture-effacement moyens",
    "Perc_Write/Erase_Count": "Statistiques d'écriture-effacement",
    "Used_Rsvd_Blk_Cnt_Tot": "Blocs de réserve utilisés",
    "Available_Reservd_Space": "Réserve disponible",
    "Unexpect_Power_Loss_Ct": "Coupures de courant inattendues",
    "POR_Recovery_Count": "Récupérations après coupure",
    "Runtime_Bad_Block": "Blocs défectueux détectés en service",
    "End-to-End_Error": "Erreurs de bout en bout",
    "Reported_Uncorrect": "Erreurs non corrigibles signalées",
    "Command_Timeout": "Commandes expirées",
    "High_Fly_Writes": "Écritures avec tête trop haute",
    "Airflow_Temperature_Cel": "Température de l'air",
    "G-Sense_Error_Rate": "Chocs détectés",
    "Power-Off_Retract_Count": "Rangements d'urgence des têtes",
    "Load_Cycle_Count": "Cycles de chargement des têtes",
    "Temperature_Celsius": "Température",
    "Hardware_ECC_Recovered": "Erreurs corrigées par ECC",
    "Reallocated_Event_Count": "Événements de réallocation",
    "Current_Pending_Sector": "Secteurs en attente de réallocation",
    "Offline_Uncorrectable": "Secteurs non corrigibles hors ligne",
    "UDMA_CRC_Error_Count": "Erreurs de transmission (CRC)",
    "SATA_CRC_Error": "Erreurs de transmission (CRC)",
    "CRC_Error_Count": "Erreurs de transmission (CRC)",
    "Multi_Zone_Error_Rate": "Erreurs d'écriture",
    "Head_Flying_Hours": "Heures de vol des têtes",
    "Total_LBAs_Written": "Volume total écrit (blocs)",
    "Total_LBAs_Read": "Volume total lu (blocs)",
    "Total_Writes_GiB": "Volume total écrit (Gio)",
    "Total_Reads_GiB": "Volume total lu (Gio)",
    "TLC_NAND_GB_Writes": "Écritures dans la mémoire flash (Go)",
    "Thermal_Throttle": "Bridage thermique",
    "Lifetime_Remaining%": "Durée de vie restante",
    "Percent_Lifetime_Remain": "Durée de vie restante",
    "SSD_Life_Left": "Durée de vie restante",
    "Media_Wearout_Indicator": "Indicateur d'usure",
    "Unknown_Attribute": "Attribut inconnu",
}

# Champs NVMe : nom anglais (NVME_FIELDS dans models.py) -> nom français.
NVME_LABELS: dict[str, str] = {
    "Critical Warning": "Avertissement critique",
    "Composite Temperature": "Température",
    "Available Spare": "Réserve disponible (%)",
    "Available Spare Threshold": "Seuil de réserve (%)",
    "Percentage Used": "Usure (%)",
    "Data Units Read": "Données lues",
    "Data Units Written": "Données écrites",
    "Host Read Commands": "Commandes de lecture",
    "Host Write Commands": "Commandes d'écriture",
    "Controller Busy Time": "Temps d'activité du contrôleur",
    "Power Cycles": "Nombre de mises sous tension",
    "Power On Hours": "Heures de fonctionnement",
    "Unsafe Shutdowns": "Arrêts non propres",
    "Media and Data Integrity Errors": "Erreurs média et intégrité",
    "Number of Error Information Log Entries": "Entrées du journal d'erreurs",
    "Warning Composite Temperature Time": "Temps au-dessus de la température d'alerte",
    "Critical Composite Temperature Time": "Temps au-dessus de la température critique",
}


def attribute_label(attr: SmartAttribute) -> str:
    """Nom français ; repli sur le nom smartctl rendu lisible."""
    label = ATA_LABELS.get(attr.name) or NVME_LABELS.get(attr.name)
    return label if label is not None else attr.name.replace("_", " ")
