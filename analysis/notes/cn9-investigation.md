> Note historique du reverse engineering. Pour utiliser le composant, suivre le [README actuel](../../README.md). Les chemins de travail anciens sont conserves comme contexte.

# Campagne CN9 WIFI

L'objectif est d'identifier le transport et les éventuels échanges d'initialisation
du HCR3818ENPT / Hodgen 0061800967. Le mapping des températures et les commandes
attendront des captures réelles. L'[étude CN9](cn9-wifi.md) distingue les éléments
de comparaison hOn/SmartAir2 des faits établis sur ce réfrigérateur.

## Observations disponibles

Les mesures au multimètre communiquées par le propriétaire sont **5 V sur W-TX
et 0 V sur W-RX**. La référence GND utilisée, les amplitudes instantanées et
l'isolation restent à documenter. Une valeur continue ne permet pas de déduire
le débit, le protocole ou même une absence d'activité. Ces valeurs sont compatibles
avec une sortie au repos haut et une entrée sans module, sans le démontrer.

La prochaine étape matérielle est de qualifier l'isolation et l'adaptation des
deux entrées RX, en particulier face aux 5 V mesurés. Aucun raccordement direct
aux GPIO 3,3 V ni raccordement USB/masse à une carte d'isolation inconnue.
La procédure est détaillée dans [hardware.md](hardware.md). Un oscilloscope ou
un analyseur doit lui aussi avoir une interface de mesure adaptée à cette isolation.

## Profil principal

Après qualification électrique, le profil
[diagnostic-cn9-s3-n16r8.yaml](../examples/diagnostic-cn9-s3-n16r8.yaml) prévoit :

| Voie | Entrée S3 | Fil observé après adaptation | Usage |
|---|---|---|---|
| A / UART1 | GPIO4 | CN9 W-TX | Activité et premiers messages |
| B / UART2 | GPIO5 | CN9 W-RX | Autre fil, même s'il reste silencieux |
| C / UART0 | GPIO6 | CN3 D-TX | Témoin facultatif |

Il ne raccorde aucun TX ESP et conserve l'émulation exclue du binaire. Les noms
W-TX/W-RX reprennent les inscriptions de la carte, sans valider leur direction.
Une entrée témoin inutilisée doit être terminée convenablement côté ESP pour
éviter une capture de parasites. Ne pas connecter CN3 simplement pour remplir
la troisième voie.

Le premier firmware déjà flashé sur COM4 utilisait B = CN3 D-TX et C = CN4 BUS.
Le nouveau profil duplex est préparé séparément de cette image historique ;
il faut le flasher avant d'utiliser ses nouvelles étiquettes. La variante
[witnesses](../examples/diagnostic-cn9-s3-n16r8-witnesses.yaml) conserve l'ancien
agencement. Les anciens profils WROOM-32 et S3 restent disponibles.

## Acquisition passive

1. Alimenter l'ESP indépendamment et attendre `Capture Ready` avant le démarrage
   du réfrigérateur. Garder un réglage fixe **9600, 8N1, non inversé** sur A et B.
   L'archive conserve les 32 premiers records par voie, pas toute une session.
2. Démarrer la collecte TCP avant l'événement. Ajouter le marqueur
   `fridge_power_on` au moment de la remise sous tension. Respecter les consignes
   constructeur et les délais de redémarrage du compresseur ; aucun cycle rapide
   automatique n'est demandé. La capture démarre avec l'ESP, pas avec le client TCP.
3. Enregistrer une période au repos puis des événements séparés et marqués :
   porte, consigne depuis l'afficheur, Super Freeze. Garder une seule variable
   physique par expérience et relever les valeurs affichées.
4. Vérifier les erreurs et pertes avant d'interpréter les octets. Si aucun
   décodage plausible n'apparaît, essayer 9600 inversé puis le scan passif.
   Un scan démarré après l'allumage peut manquer une initialisation unique.
   Documenter les conditions de chaque essai plutôt que multiplier les cycles.

```powershell
haier-capture collect haier-cn9-s3.local captures/cn9-01.jsonl --display
# Vue générique en premier : aucun en-tête imposé.
haier-capture analyze captures/cn9-01.jsonl --focus CN9 --output captures/cn9-01.md
# Comparaison facultative avec le transport Haier connu :
haier-capture analyze captures/cn9-01.jsonl --focus CN9 --mode haier_wifi --output captures/cn9-01-ff.md
```

Le focus sélectionne les voies selon les étiquettes du `hello`/des records bruts.
Il préserve le fichier source et calcule les pertes sur tous les canaux, y compris
les témoins. Sans étiquette CN9, le rapport signale des métadonnées insuffisantes.

Le rapport démarrage inclut les bursts génériques, HEX/DEC/ASCII, leur décalage
par rapport au marqueur et les fragments inconnus ou d'un seul octet. La fenêtre
par défaut va de −2 s à +60 s pour inclure un contexte précédant un marqueur HA
retardé ; `--startup-before-seconds` et `--startup-seconds` la règlent. Ce contexte
peut contenir des messages antérieurs au démarrage et ne les prouve pas initiaux.
Sans marqueur, le premier RX sert uniquement d'origine d'observation.

## Décisions à partir des captures

| Résultat | Interprétation et suite |
|---|---|
| Octets répétables, format inconnu | Segmentation générique, checksums et comparaison des événements |
| FF FF / CRC cohérents | Transport candidat ; aucune équivalence hOn, climatiseur ou mapping métier déduite |
| Activité seulement au démarrage | Comparer plusieurs captures et leur chronologie avant de parler de handshake |
| W-TX actif, W-RX silencieux sans module | Une réponse du module peut manquer ; pas de trame inventée |
| Deux fils silencieux | État de l'interface indéterminé : vérifier mesures, polarité, réglages et conditions de démarrage |

L'émulation reste désactivée. Sa liste blanche demeure vide tant que des trames
du matériel concerné n'ont pas été identifiées et validées avec leurs preuves.
L'essai ponctuel de deux variantes de version de référence sur PC, autorisé
ensuite explicitement par le propriétaire, est documenté dans [ftdi.md](ftdi.md).
Il reste séparé de ce profil et n'enrichit pas sa liste blanche. Aucun « ping »
inventé ni recherche exhaustive d'octets n'est ajouté au diagnostic.
