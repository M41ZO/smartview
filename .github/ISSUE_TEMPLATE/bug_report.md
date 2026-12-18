---
name: Rapport de bug
about: Signaler un problème de SmartView
labels: bug
---

**Description du problème**


**Étapes pour reproduire**

1.
2.

**Comportement attendu**


**Environnement**

- Version de SmartView :
- Paquet : `smartview` / `smartview-autonome` / installation manuelle
- Distribution et version :
- Bureau (KDE, GNOME…) et session (X11 / Wayland) :

**Sortie de smartctl (si le problème concerne un disque)**

```sh
sudo smartctl -a --json /dev/sdX   # remplacez sdX par votre disque
```

> ⚠️ **Avant de coller la sortie, retirez vos identifiants** : la valeur de
> `serial_number`, ainsi que `wwn` et `logical_unit_id` s'ils sont présents.
> Ils identifient votre matériel.
