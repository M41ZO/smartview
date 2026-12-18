<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="data/smartview-title-on-dark.png">
    <img alt="SmartView" src="data/smartview-title-on-light.png" width="420">
  </picture>
</h1>

<p align="center">
  <a href="https://github.com/M41ZO/smartview/actions/workflows/tests.yml"><img alt="Tests" src="https://github.com/M41ZO/smartview/actions/workflows/tests.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="Licence GPL-3.0-or-later" src="https://img.shields.io/badge/licence-GPL--3.0--or--later-blue"></a>
</p>

Affichage de l'état SMART des disques sous Linux (KDE, GNOME), dans l'esprit
de CrystalDiskInfo. SmartView s'appuie sur `smartctl --json` (smartmontools)
et Qt 6 (PySide6).

- Un bouton par disque, avec pastille d'état, température et chemin.
- Pour chaque disque :
  - état global (**Bon**, **Attention**, **Mauvais** ou **Inconnu**) avec ses
    raisons ;
  - température en vert, jaune ou rouge selon le type de disque (voir
    [Température](#température)) ;
  - modèle, numéro de série, firmware, capacité, interface ;
  - heures de fonctionnement et nombre de démarrages ;
  - tableau des attributs SMART, triable, avec les noms en français ; les
    lignes qui expliquent l'état sont surlignées.
- Disques SATA HDD, SATA SSD et NVMe, y compris les disques et clés USB. Un
  périphérique USB non reconnu est relu avec `-d sat`, puis avec `-d scsi`.
  Pour une clé USB sans SMART, ce dernier mode affiche au moins son identité
  (modèle, capacité), avec l'état « Inconnu ».
- Rafraîchissement manuel (bouton ou F5) ou automatique (1, 5, 15 ou 60 min,
  à choisir dans la liste en haut), avec mémorisation du choix.
- Mode `--demo` : données d'exemple, sans root ni matériel.
- Style néomorphique (surfaces en relief ou en creux), en thème clair ou
  sombre. Un clic sur le petit bouton rond à gauche du titre bascule entre
  clair et sombre. Un clic droit propose aussi « automatique », qui suit le
  système, y compris s'il change pendant l'exécution. Le choix est mémorisé.
- Titre « SmartView » en haut à droite, dans la police UnifrakturMaguntia,
  livrée avec l'application (voir [Crédits](#crédits)).

## Installation

Deux paquets Debian, **à choisir selon le système** (ils ne peuvent pas être
installés ensemble ; apt remplace l'un par l'autre) :

| Système | Paquet | PySide6 (Qt) | Taille |
|---|---|---|---|
| Debian 13 (trixie) et dérivées (Parrot 7, Kali…) | `smartview` | celui de la distribution | ~100 Ko |
| Ubuntu 22.04 / 24.04, Linux Mint 21 / 22, Debian 12 | `smartview-autonome` | embarqué (PySide6 6.8.2, réduit) | ~23 Mo (86 Mo installé) |

Les deux s'installent de la même façon :

```sh
sudo apt install ./dist/smartview_0.1.3_all.deb              # Debian 13+
sudo apt install ./dist/smartview-autonome_0.1.3_amd64.deb   # Ubuntu, Mint, Debian 12
```

**apt télécharge et installe automatiquement les dépendances manquantes**
depuis les dépôts de la distribution. Utilisez bien `apt install` avec un
chemin vers le fichier (`./`), et **non** `dpkg -i`, qui ne télécharge pas
les dépendances. Les installateurs graphiques qui s'appuient sur apt (gdebi,
par exemple) font de même.

Chaque paquet installe la commande `smartview`, l'entrée de menu (catégorie
*Système*), le helper polkit et son action. Aucune autre étape n'est
nécessaire ; le mot de passe administrateur est demandé à la lecture. Pour
désinstaller : `sudo apt remove smartview` (ou `smartview-autonome`).

### Construire les paquets

Chaque paquet a son propre script ; les deux rangent le résultat dans `dist/`
(ignoré par git).

**`smartview`** (natif, `debian/`, debhelper) :

```sh
sudo apt install debhelper dh-python pybuild-plugin-pyproject python3-all \
    python3-setuptools python3-pytest devscripts lintian
./packaging/native/build.sh
```

**`smartview-autonome`** (`packaging/autonome/`, sans debhelper ni root) :

```sh
./packaging/autonome/build.sh                       # télécharge PySide6 (une fois)
SMARTVIEW_OFFLINE=1 ./packaging/autonome/build.sh   # sans réseau, depuis le cache
```

Le script télécharge les roues officielles de PySide6 depuis PyPI, dans la
version figée dans `packaging/autonome/requirements.txt`. Il **refuse toute
roue dont l'empreinte SHA-256 diffère**. Il réduit ensuite PySide6 aux modules
utilisés (QtCore, QtGui, QtWidgets) et à leurs dépendances réelles, de 269 Mo
à 87 Mo (`prune_pyside.py`). PySide6 et Qt sont sous licence LGPL v3 : leurs
licences et l'origine des binaires figurent dans
`/usr/share/doc/smartview-autonome/copyright`.

Vérifié dans des conteneurs vierges (Ubuntu 22.04 et 24.04, Debian 12) :
dépendances installées par apt, greffons d'affichage X11 et Wayland chargés,
application démarrée, suite de tests réussie (Python 3.10, 3.11 et 3.12).

### Lecture sans mot de passe (facultatif)

La règle de groupe n'est activée par aucun des deux paquets ; un exemple est
fourni. Pour l'activer (remplacez `smartview` par `smartview-autonome` dans le
chemin si besoin) :

```sh
sudo groupadd --system smartview
sudo install -m 0644 /usr/share/doc/smartview/examples/50-smartview.rules \
    /etc/polkit-1/rules.d/
sudo usermod -aG smartview "$USER"   # puis se reconnecter
```

Depuis le dépôt, `sudo ./polkit/smartview-polkit.sh install --group` fait la
même chose ; il ne modifie pas les fichiers fournis par les paquets.

### Installation manuelle (autres systèmes, développement)

#### 1. Dépendances système

```sh
sudo apt install smartmontools python3-venv
```

Python 3.10 ou plus récent est requis.

#### 2. SmartView

Depuis le dossier du projet (`git clone https://github.com/M41ZO/smartview.git`), choisissez l'une des deux méthodes.

**Avec pipx** (commande `smartview` disponible dans `~/.local/bin`) :

```sh
sudo apt install pipx
pipx install .
```

**Avec un venv** dans le dossier du projet :

```sh
python3 -m venv .venv
.venv/bin/pip install .
```

#### 3. Droits de lecture SMART (polkit)

```sh
sudo ./polkit/smartview-polkit.sh install
```

Voir la section [Droits root et polkit](#droits-root-et-polkit), et l'option
`--group` pour lire le SMART sans mot de passe.

#### 4. Entrée dans le menu des applications

Avec pipx :

```sh
install -Dm644 data/smartview.desktop ~/.local/share/applications/smartview.desktop
```

Avec le venv, le chemin de la commande doit être absolu :

```sh
mkdir -p ~/.local/share/applications
sed -E "s#^(Exec|TryExec)=smartview\$#\1=$PWD/.venv/bin/smartview#" \
    data/smartview.desktop > ~/.local/share/applications/smartview.desktop
```

SmartView apparaît alors dans la catégorie *Système* du menu (KDE et GNOME).

## Lancement

```sh
smartview                 # avec pipx
.venv/bin/smartview       # avec le venv
smartview --demo          # données d'exemple, sans root ni disque
python -m smartview       # équivalent, depuis un environnement où SmartView est installé
```

Au démarrage, SmartView liste les disques puis lit leur rapport SMART, l'un
après l'autre, sans jamais bloquer la fenêtre. Le bouton *Rafraîchir* (F5)
relance une lecture complète.

## Droits root et polkit

SmartView ne se lance **jamais** en root (il refuse de démarrer). Seule la
lecture SMART est exécutée en root, via `pkexec`.

### Installation recommandée : smartview-helper

```sh
sudo ./polkit/smartview-polkit.sh install
```

Cette commande installe `/usr/libexec/smartview/smartview-helper`
(propriété de root) et l'action polkit `org.smartview.read-smart`.

Le helper n'accepte que deux commandes, en lecture seule :
`scan` et `report /dev/<disque> [<type>]`. Il refuse tout autre argument.

Le mot de passe administrateur est demandé, puis l'autorisation est gardée
environ 5 minutes (`auth_admin_keep`).

Sans le helper, SmartView utilise `pkexec smartctl` directement. Le mot de
passe est alors demandé à chaque appel : au scan, puis pour chaque disque.

### Option : lecture sans mot de passe (groupe smartview)

```sh
sudo ./polkit/smartview-polkit.sh install --group
sudo usermod -aG smartview "$USER"
```

Ces commandes créent le groupe dédié `smartview` et la règle
`/etc/polkit-1/rules.d/50-smartview.rules`.

**Les membres du groupe `smartview` lisent l'état SMART des disques sans mot
de passe.** La règle ne s'applique que :
- depuis une session locale active ;
- à travers smartview-helper (aucune autre action polkit n'est concernée).

**Après `usermod`, déconnectez-vous puis reconnectez-vous** : l'appartenance à
un groupe n'est prise en compte qu'à l'ouverture de session. La commande `id`
doit afficher `smartview`.

### Désinstallation et état

```sh
sudo ./polkit/smartview-polkit.sh uninstall   # retire helper, action, règle et groupe
./polkit/smartview-polkit.sh status
```

Les commandes sont idempotentes. Pour retirer seulement la règle de groupe,
lancez `uninstall`, puis `install` (sans `--group`).

### Limites connues de `auth_admin_keep`

- **L'autorisation est liée au processus qui appelle pkexec.** polkit garde
  l'autorisation pour « la même action et le même sujet », et le sujet de
  pkexec est son processus parent. Tous les appels faits par une même instance
  de SmartView en profitent, mais l'autorisation est **perdue quand SmartView
  redémarre**.
- **Elle expire environ 5 minutes après avoir été obtenue**, et l'utiliser ne
  la prolonge pas. Avec le rafraîchissement automatique, la fenêtre de mot de
  passe réapparaît donc à peu près toutes les 5 minutes.
  - Si vous l'annulez, le rafraîchissement automatique est suspendu jusqu'au
    prochain rafraîchissement manuel.
  - Pour un rafraîchissement automatique sans interruption, utilisez l'option
    `--group`.
- `pkcheck --list-temp` affiche les autorisations temporaires de la session
  et leur heure d'expiration.

## Lecture de l'état

| État | Couleur | Conditions |
|---|---|---|
| **Mauvais** | rouge | Test SMART global en échec (ou bit 3 du code de retour) ; attribut *pre-fail* à son seuil ou en dessous (ou bit 4) ; NVMe : avertissement critique, ou réserve disponible sous son seuil |
| **Attention** | jaune | Valeur brute non nulle pour un attribut surveillé ; attribut passé sous son seuil par le passé (ou bit 5) ; NVMe : erreurs média, ou usure ≥ 90 % |
| **Inconnu** | gris | SMART absent ou désactivé, ou disque illisible |
| **Bon** | bleu | Aucune des conditions ci-dessus |

Les attributs surveillés (« Attention » dès que leur valeur brute est non
nulle) sont listés dans `CAUTION_RAW_ATTRIBUTES` :

| ID | Attribut |
|---|---|
| 5 | Secteurs réalloués |
| 187 | Erreurs non corrigibles signalées |
| 196 | Événements de réallocation |
| 197 | Secteurs en attente de réallocation |
| 198 | Secteurs non corrigibles hors ligne |

Pour modifier la liste, éditez `CAUTION_RAW_ATTRIBUTES` dans
`smartview/core/health.py`.

L'attribut 188 (*Command Timeout*) est volontairement exclu. Sa valeur brute
est un compteur cumulatif dont le format varie selon le constructeur, et elle
n'est pas nulle sur des disques sains. Il reste affiché dans le tableau.

## Tableau des attributs

Les attributs sont affichés avec un nom français, par exemple « Secteurs
réalloués » pour `Reallocated_Sector_Ct`.

La traduction s'appuie sur le **nom** que donne smartctl, et non sur l'ID : la
signification d'un ID varie selon le constructeur, alors que smartctl nomme
chaque attribut d'après sa base de disques. Un attribut absent de la table
garde son nom smartctl, avec des espaces à la place des `_`. Les noms se
trouvent dans `smartview/core/attributes.py`.

## Température

La carte *Température* change de couleur selon le type de disque. C'est une
indication seulement : **la température ne change jamais l'état de santé**.

**Disque dur (HDD)**
- Normale : moins de 45 °C (vert)
- Chaude : de 45 à 54 °C (jaune)
- Trop chaude : 55 °C et plus (rouge)

**SSD (SATA ou NVMe)**
- Normale : moins de 60 °C (vert)
- Chaude : de 60 à 69 °C (jaune)
- Trop chaude : 70 °C et plus (rouge)

**Type inconnu** : mêmes plages que le disque dur, les plus prudentes.

Le niveau (« Chaude », « Trop chaude ») est aussi écrit sous la valeur, et
l'infobulle rappelle les plages appliquées. Ces seuils sont choisis d'après
les plages de fonctionnement courantes, et non d'après les données du
constructeur. Pour les modifier, éditez `TEMPERATURE_THRESHOLDS` dans
`smartview/core/temperature.py`.

## Dépannage

| Message | Cause probable / solution |
|---|---|
| *smartctl est introuvable* | `sudo apt install smartmontools` |
| *Authentification annulée* | La fenêtre polkit a été fermée. Cliquez sur *Rafraîchir* pour réessayer. |
| *Autorisation refusée par polkit* | Votre compte n'est pas administrateur et n'est pas membre du groupe `smartview`. |
| *Permission refusée à l'ouverture du disque* | smartctl a été lancé sans droits root. Vérifiez l'installation polkit (`status`). |
| *Périphérique USB sans accès SMART* | La clé ou le boîtier USB ne répond ni en `-d sat`, ni en `-d scsi`. C'est courant pour les clés USB : il n'y a rien à corriger. |
| *Requête refusée par smartview-helper* | Type de disque non pris en charge (RAID matériel, par exemple). |

Un disque débranché est retiré de la liste au rafraîchissement suivant, sans
message d'erreur. Il réapparaît s'il est rebranché.

## Architecture

```
smartview/
  core/              # sans Qt : testable seul
    models.py        # dataclasses (Disk, SmartReport, SmartAttribute…), code de retour
    smartctl.py      # commandes, parsing JSON (ATA, NVMe, USB), classification des erreurs
    health.py        # état Bon / Attention / Mauvais / Inconnu et attributs en cause
    temperature.py   # niveau de température (seuils HDD / SSD)
    attributes.py    # noms français des attributs
  ui/
    theme.py         # palettes clair / sombre, surfaces néomorphiques, survol, polices
    smart_service.py # QProcess asynchrone, file d'attente, mode démo
    widgets.py       # cartes, bandeaux, boutons, liste, titre
    attributes_table.py # modèle Qt + tri (QSortFilterProxyModel)
    disk_tab.py      # boutons de disques, page d'un disque
    main_window.py   # fenêtre, rafraîchissement automatique, thème
  demo_data/         # vraies sorties de smartctl --json (+ cas dérivés) : démo et tests
  fonts/             # UnifrakturMaguntia (SIL OFL 1.1) et sa licence
  app.py             # point d'entrée, --demo, refus du root
polkit/              # smartview-helper, action et règle polkit, script d'installation
debian/              # paquet natif « smartview » (Debian 13+)
packaging/
  native/build.sh    # construit smartview dans dist/
  autonome/          # paquet « smartview-autonome » : PySide6 embarqué et réduit
data/                # smartview.desktop, titre en PNG transparent
tools/               # derive_fixtures.py, anonymize_fixtures.py, render_title.py
tests/
```

Le core ne lance aucun processus. Il construit les commandes et interprète
leur sortie. L'UI exécute smartctl dans des QProcess, un disque à la fois. Le
mode démo passe par exactement le même chemin, mais lit des fichiers.

Le code de retour de smartctl est interprété comme un champ de bits. Sa valeur
est lue dans le JSON, ce qui la distingue des codes 126/127 de pkexec.

## Développement

```sh
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
.venv/bin/pytest
```

Les tests n'ont besoin ni de root, ni de disque, ni d'affichage (Qt en mode
`offscreen`) :

- les tests de l'UI s'exécutent avec des processus simulés ou de vrais
  QProcess inoffensifs ;
- la règle polkit est exécutée par Node.js, s'il est installé ;
- le script d'installation est testé en root simulé (`unshare -r`), dans une
  arborescence temporaire.

Fixtures : `smartview/demo_data/` ne contient que de vraies sorties de
smartctl. Les cas limites (disque en échec, secteurs réalloués, sans SMART,
bridge USB inconnu) en sont dérivés par `tools/derive_fixtures.py`, qui ne
modifie que les champs concernés :

```sh
python -I tools/derive_fixtures.py
```

Les identifiants uniques des sorties réelles (numéro de série, WWN,
identifiant d'unité logique) sont remplacés par des valeurs fictives. Les
données SMART ne changent pas. Après l'ajout d'une nouvelle sortie réelle,
lancez :

```sh
python -I tools/anonymize_fixtures.py && python -I tools/derive_fixtures.py
```

Un test échoue tant qu'une fixture contient un identifiant réel.

## Limites actuelles

- **NVMe** : validé sur une vraie sortie (SK hynix BC511 derrière un
  adaptateur USB Realtek RTL9210, détecté par smartctl en `-d sntrealtek`),
  mais pas encore sur un NVMe branché directement en PCIe.
- RAID matériel (`megaraid`, `cciss`…) non pris en charge.
- Linux uniquement ; paquet autonome pour amd64 seulement.

## Crédits

- Police du titre : **UnifrakturMaguntia**, © 2010 j. 'mach' wust et
  © 2009 Peter Wiegel, sous licence SIL Open Font License 1.1
  (`smartview/fonts/OFL.txt`). Les images `data/smartview-title-*.png` en
  sont tirées ; pour les régénérer : `python -I tools/render_title.py`.

## Licence

SmartView est un logiciel libre, distribué sous la licence **GNU GPL
version 3 ou ultérieure** (voir `LICENSE`). La police du titre est sous
licence SIL OFL 1.1 (voir [Crédits](#crédits)).
