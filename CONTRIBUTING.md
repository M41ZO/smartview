# Contribuer à SmartView

Merci de votre intérêt ! Le projet est écrit en Python (PySide6) et
documenté en français.

## Mise en place

```sh
git clone https://github.com/M41ZO/smartview.git
cd smartview
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
.venv/bin/pytest
QT_QPA_PLATFORM=offscreen .venv/bin/smartview --demo   # ou sans QT_QPA_PLATFORM
```

Les tests n'ont besoin ni de root, ni de disque, ni d'affichage.

## Principes du projet

- **`smartview/core/` n'importe jamais Qt** : la logique (parsing, état de
  santé, température) y est testée sans interface.
- **L'interface ne s'exécute jamais en root.** Toute lecture privilégiée passe
  par `polkit/smartview-helper`, dont la surface doit rester minimale.
- **Fixtures : uniquement de vraies sorties de `smartctl --json`**, jamais
  écrites à la main. Les cas limites en sont dérivés par
  `tools/derive_fixtures.py`.
- **Anonymisez toute nouvelle sortie réelle** avant de la proposer (numéro de
  série, WWN, identifiant d'unité logique) :

  ```sh
  python -I tools/anonymize_fixtures.py && python -I tools/derive_fixtures.py
  ```

  Un test échoue tant qu'une fixture contient un identifiant réel.

## Proposer une modification

1. Une branche par sujet, des commits petits et clairs.
2. Des tests pour tout changement de comportement ; `pytest` doit passer.
3. Une pull request qui explique le *pourquoi*.

## Paquets

- `./packaging/native/build.sh` : paquet `smartview` (Debian 13 et dérivées).
- `./packaging/autonome/build.sh` : paquet `smartview-autonome` (PySide6
  embarqué ; Ubuntu, Linux Mint, Debian 12).

Voir le README pour les détails.
