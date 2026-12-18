# Journal des modifications

Format inspiré de [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/) ;
versions selon [SemVer](https://semver.org/lang/fr/).

## [0.1.3] - 2026-12-18

Première version publique.

### Fonctionnalités

- Lecture de l'état SMART via `smartctl --json` : SATA (HDD et SSD), NVMe,
  disques et clés USB (adaptateurs reconnus, puis `-d sat` et `-d scsi`).
- État global Bon / Attention / Mauvais / Inconnu, avec ses raisons ; lignes
  en cause surlignées dans le tableau des attributs (noms en français).
- Température colorée selon le type de disque (sans effet sur l'état).
- Rafraîchissement manuel ou automatique ; mode `--demo` sans root ni disque.
- Interface néomorphique, thème clair ou sombre (automatique ou forcé).
- Lecture root par un helper polkit en lecture seule ; règle de groupe
  facultative pour lire sans mot de passe.

### Paquets

- `smartview` : Debian 13 et dérivées (PySide6 de la distribution).
- `smartview-autonome` : Ubuntu 22.04 / 24.04, Linux Mint 21 / 22, Debian 12
  (PySide6 6.8.2 embarqué et réduit).

### Corrigé (par rapport aux paquets 0.1.2 non publiés)

- Tri de la colonne « Valeur brute » : avec PySide6 6.8, les grandes valeurs
  (au-delà de 2³¹) étaient mal classées. Le tri compare désormais les clés
  Python elles-mêmes.

[0.1.3]: https://github.com/M41ZO/smartview/releases/tag/v0.1.3
