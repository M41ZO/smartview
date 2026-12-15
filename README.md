# SmartView

Affichage de l'état SMART des disques sous Linux (KDE, GNOME), basé sur
`smartctl --json` (smartmontools) et Qt (PySide6).

> Projet en cours de développement : la documentation complète
> (installation, polkit, lancement) arrivera avec la première version.

## Droits root et polkit

SmartView ne se lance **jamais** en root (il refuse de démarrer). Seule la
lecture SMART est exécutée en root, via `pkexec`.

### Installation recommandée : smartview-helper

```sh
sudo ./polkit/smartview-polkit.sh install
```

Installe `/usr/libexec/smartview/smartview-helper` (propriété de root) et
l'action polkit `org.smartview.read-smart`. Le helper n'accepte que deux
commandes en lecture seule (`scan` et `report /dev/<disque> [<type>]`) et
refuse tout autre argument. Le mot de passe administrateur est demandé, puis
l'autorisation est gardée environ 5 minutes (`auth_admin_keep`).

Sans le helper, SmartView utilise `pkexec smartctl` directement : le mot de
passe est alors demandé à chaque appel (scan, puis chaque disque).

### Option : lecture sans mot de passe (groupe smartview)

```sh
sudo ./polkit/smartview-polkit.sh install --group
sudo usermod -aG smartview "$USER"
```

Crée le groupe dédié `smartview` et la règle
`/etc/polkit-1/rules.d/50-smartview.rules`. **Les membres du groupe
`smartview` lisent l'état SMART des disques sans mot de passe**, uniquement
depuis une session locale active, et uniquement à travers smartview-helper
(aucune autre action polkit n'est concernée).

**Après `usermod`, déconnectez-vous puis reconnectez-vous** : l'appartenance à
un groupe n'est prise en compte qu'à l'ouverture de session (`id` doit
afficher `smartview`).

### Désinstallation et état

```sh
sudo ./polkit/smartview-polkit.sh uninstall   # retire helper, action, règle et groupe
./polkit/smartview-polkit.sh status
```

Les commandes sont idempotentes. Pour retirer seulement la règle de groupe :
`uninstall` puis `install` (sans `--group`).

### Limites connues de `auth_admin_keep`

- L'autorisation est liée au **processus qui appelle pkexec** (polkit garde
  l'autorisation pour « la même action et le même sujet », et le sujet de
  pkexec est son processus parent) : tous les appels faits par une même
  instance de SmartView en profitent, mais elle est **perdue quand
  SmartView redémarre**.
- Elle **expire environ 5 minutes après avoir été obtenue** ; l'utiliser ne
  la prolonge pas. Avec le rafraîchissement automatique, la fenêtre de mot de
  passe réapparaît donc à peu près toutes les 5 minutes. Si elle est annulée,
  le rafraîchissement automatique est suspendu jusqu'au prochain
  rafraîchissement manuel. Pour un rafraîchissement automatique sans
  interruption, utilisez l'option `--group`.
- `pkcheck --list-temp` affiche les autorisations temporaires de la session
  et leur heure d'expiration.

## Développement

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -e '.[dev]'
pytest
```
