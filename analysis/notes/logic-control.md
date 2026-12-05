> Note historique du reverse engineering. Pour utiliser le composant, suivre le [README actuel](../../README.md). Les chemins de travail anciens sont conserves comme contexte.

# Pilotage direct de Saleae Logic 2

Le script `scripts/logic_capture.py` se connecte au serveur Automation de
l'application déjà ouverte sur `127.0.0.1:10430`. Dans Logic, activer ce serveur
dans Preferences → Automation. Il n'est pas nécessaire de relancer l'application.

Préparer le SDK dans un environnement séparé afin de préserver les dépendances
ESPHome et celles de l'outil de capture :

```powershell
python -m venv build/logic-venv
./build/logic-venv/Scripts/python.exe -m pip install logic2-automation
./build/logic-venv/Scripts/python.exe scripts/logic_capture.py --list
./build/logic-venv/Scripts/python.exe scripts/logic_capture.py --seconds 5 --rate 2000000
```

Le script sélectionne uniquement un périphérique physique, refuse les
simulateurs et exige un identifiant explicite si plusieurs appareils sont
présents (`--device-id`). Il capture les entrées numériques CH0 = CN3 D-TX et
CH1 = CN3 D-RX par défaut, puis sauvegarde `capture.sal`, `digital.csv` et un manifeste
dans un nouveau répertoire horodaté sous `captures/`. `--output` permet de
choisir ce répertoire, qui doit être absent pour préserver les preuves.
Le taux et la durée du manifeste sont ceux demandés à Logic ; les métadonnées
du fichier natif et la durée observée dans le CSV restent les références de
la capture effective. Aucun seuil réglable n'est imposé à l'ancien Logic.

Pour un autre connecteur, renseigner ses étiquettes explicitement, par exemple
`--tap-0 CN10.T-TX --tap-1 CN10.T-RX`. `--channels 0 1` sélectionne les deux
indices d'entrée ; ils peuvent être changés selon le matériel. Les étiquettes
ne sélectionnent ni protocole, ni décodeur, et ne prouvent pas la direction des
signaux. Les valeurs par défaut préservent les campagnes CN3 existantes.

Pour un essai physique, `--stop-file build/essai.stop --seconds 180` utilise
le mode manuel : la capture s'arrête lorsque ce fichier local apparaît, avec
une limite totale de 180 s. Le fichier doit être absent au démarrage.
`--seconds` est borné à 300 s. Les heures de demande et d'acquittement du début
sont conservées dans le manifeste ; les confirmations utilisateur restent des
marqueurs reçus avec une latence inconnue. Ce mécanisme évite de couper trop tôt
un aller-retour physique. Il n'envoie aucune commande à l'appareil observé.

Il n'y a pas de génération de signal, de commande UART ni de modification
du FTDI. Le script ferme uniquement la capture qu'il a créée, après sauvegarde,
et sa connexion API ; il laisse l'application et ses autres captures ouvertes.
L'équipement et le raccordement restent soumis à la qualification électrique
décrite dans `hardware.md`.

## Vérification du 4 décembre 2026

La connexion a été vérifiée avec Logic 2.4.14, API 1.0.0 et le SDK
logic2-automation 1.0.11. Le périphérique `[identifiant analyseur]` est annoncé de type
LOGIC et `is_simulation=false`. Une capture à 2 Méch/s, demandée pour 5 s,
est conservée dans `captures/logic-direct-20261204T192219Z/` ; le CSV couvre
5,099520 s et comporte 4493 transitions CH0 et 4539 transitions CH1.

Ce nouveau relevé retrouve les impulsions proches de 1 ms et confirme les
observations du CSV précédent. Il ne valide pas pour autant un débit UART
ou un protocole Haier. Le bilan local est `signal-summary.json` à côté des
fichiers natif/CSV. La capture antérieure `raw/digital.csv` reste intacte.

Documentation : [API officielle Saleae](https://docs.saleae.com/automation/guides/getting-started).
