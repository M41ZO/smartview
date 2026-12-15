# SmartView

Affichage de l'état SMART des disques sous Linux (KDE, GNOME), basé sur
`smartctl --json` (smartmontools) et Qt (PySide6).

> Projet en cours de développement : la documentation complète
> (installation, polkit, lancement) arrivera avec la première version.

## Développement

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -e '.[dev]'
pytest
```
