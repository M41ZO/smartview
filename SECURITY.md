# Sécurité

SmartView lit des données SMART avec les droits root, via un petit programme
auxiliaire lancé par `pkexec` : `/usr/libexec/smartview/smartview-helper`.
L'interface graphique, elle, ne s'exécute jamais en root.

## Signaler une vulnérabilité

Merci de **ne pas ouvrir de ticket public** pour une faille de sécurité.
Utilisez plutôt le signalement privé de GitHub : onglet **Security**, puis
**Report a vulnerability**.

Précisez la version de SmartView, le paquet utilisé (`smartview` ou
`smartview-autonome`), la distribution, et les étapes pour reproduire.

## Ce qui est particulièrement sensible

- `polkit/smartview-helper`, exécuté en root : il n'accepte que `scan` et
  `report /dev/<disque> [<type>]`, refuse tout argument commençant par `-`,
  valide le chemin du disque et le type `-d` (liste blanche), appelle
  `smartctl` par son chemin absolu, sans shell.
- L'action polkit `org.smartview.read-smart` et la règle de groupe facultative
  `50-smartview.rules`.
- Le paquet `smartview-autonome`, qui embarque PySide6 et Qt : leurs mises à
  jour de sécurité demandent une reconstruction du paquet.
