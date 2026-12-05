> Note historique du reverse engineering. Pour utiliser le composant, suivre le [README actuel](../../README.md). Les chemins de travail anciens sont conserves comme contexte.

# Capture USB–UART, notamment FTDI

L'entrée `collect-serial` reçoit directement les octets d'un adaptateur USB–UART
et les sauvegarde en JSONL v1, compatible avec `analyze`, `mark` et `replay`.
Le composant ESPHome et son export TCP restent disponibles.

## Raccordement d'écoute

Le sélecteur doit effectivement régler les niveaux logiques ou l'entrée RX doit
être compatible avec l'amplitude mesurée. La broche d'alimentation 5 V ne suffit
pas à le prouver. Pour un UART 0–5 V, employer une entrée RX spécifiée pour ces
niveaux. Il faut un adaptateur TTL UART, pas un convertisseur RS-232.

Le câblage passif prévoit RX adaptateur sur W-TX de CN9, avec une architecture de
masse/isolation qualifiée. Laisser TX, RTS, DTR et VCC/5 V non raccordés. Le
programme n'envoie aucun octet, mais TX reste une sortie au repos si le fil est
présent ; ce n'est alors pas une écoute électriquement passive.

Un adaptateur USB ordinaire relie sa masse au PC. L'absence de continuité
GND–terre ne démontre pas une isolation du secteur. Le choix d'une liaison de
masse ne qualifie pas cette isolation ; voir [hardware.md](hardware.md).

Un adaptateur simple n'a qu'une entrée RX : les fils W-TX et W-RX ne sont pas
enregistrés simultanément. Ne pas relier deux sorties ensemble. Aucune commande
ni trame de handshake n'est fournie par cette entrée série.

## Collecter

```powershell
python -m pip install ".[serial]"
haier-capture ports
haier-capture collect-serial COM3 captures/cn9-usb-01.jsonl --duration 600 --baud 9600 --bits 8 --parity N --stop 1 --tap CN9.W-TX
haier-capture analyze captures/cn9-usb-01.jsonl --focus CN9 --output captures/cn9-usb-01.md
```

Les options `--baud`, `--bits`, `--parity`, `--stop`, `--tap` décrivent chaque
session. `--display` affiche HEX/DEC/ASCII. Le programme ouvre un port natif,
sans interpréter les URL pySerial. L'option `ports` n'ouvre aucun port.
Un nouveau UUID identifie chaque ouverture ; le fichier est ajouté sans écraser
les sessions précédentes. Privilégier un fichier par essai.

Le collecteur configure DTR/RTS inactifs avant l'ouverture et désactive XON/XOFF,
RTS/CTS et DSR/DTR. Certains pilotes peuvent néanmoins modifier brièvement des
sorties à l'ouverture. Aucune fonction `write`, BREAK ou programmation EEPROM
n'est appelée. L'inversion matérielle du FTDI n'est ni lue ni modifiée ; le champ
`inverted` vaut `null`. Complémenter les octets reçus ne corrigerait pas une
inversion des niveaux avant le décodage UART.

Pour un pilotage depuis un autre terminal, choisir un fichier d'arrêt absent :

```powershell
haier-capture collect-serial COM3 captures/cn9-usb-02.jsonl --stop-file build/cn9-usb-02.stop
# Dans un autre terminal, termine la réception puis vide la file sur disque :
New-Item -ItemType File build/cn9-usb-02.stop
```

Ctrl-C ou l'expiration de `--duration` arrête aussi la collecte. Une déconnexion
enregistre une erreur puis ferme le port ; il n'y a pas de reconnexion
automatique masquant un changement d'appareil. Ne pas ouvrir un terminal série
concurrent sur le même port.

## Horodatage et intégrité

Une tâche de lecture dédiée alimente une file bornée de 4096 blocs de 512 octets
au maximum, séparée des écritures disque et de l'affichage. Chaque saturation
compte les blocs et octets éliminés ; le numéro de séquence est alloué avant
l'enfilage. Un tampon pilote RX de 64 Kio est demandé quand la plateforme le
permet. Les compteurs de file ne prouvent pas l'absence de pertes en amont.

`source=usb_serial`, `timestamp_source=host_read_monotonic` et `uart=null`
identifient cette source. `t_us` date la lecture sur le PC, pas le front du signal
ni l'instant de réception par le FTDI. USB et le pilote peuvent agréger plusieurs
trames ou fragmenter un échange. `timeout=0` ne prétend pas disposer d'un timeout
UART matériel. Les silences estimés par l'analyse sont des hypothèses basées sur
ces temps de lecture. Un analyseur logique adapté reste nécessaire pour mesurer
les intervalles électriques précis.

Les stats finales distinguent `bytes`, `saved_bytes`, `dropped_bytes`,
`dropped_records`, `queue_high` et `read_errors`. `tx_bytes_submitted=0` désigne
les octets soumis par ce logiciel, pas une mesure électrique du fil TX.
`driver_uart_errors=null` et `driver_loss_unknown=true` signalent que pySerial
ne fournit pas ici un décompte fiable des erreurs de trame/parité ou pertes
FIFO/pilote. Les stats périodiques sont des instantanés, les stats finales sont
établies après arrêt du lecteur et vidage de la file.

La collecte doit être ouverte **avant** l'événement physique. Une ouverture peut
purger les octets antérieurs dans le pilote ; ils ne sont pas récupérables. Le
programme ajoute l'heure UTC de réception pour corréler les notes humaines.
Les marqueurs `mark` restent des annotations hors ligne dans une copie ; un
message « allumé » est un repère de confirmation, pas l'instant électrique exact.

Sources primaires : [API pySerial](https://pyserial.readthedocs.io/en/latest/pyserial_api.html),
[FT232R](https://www.ftdichip.com/Support/Documents/DataSheets/ICs/DS_FT232R_V212.pdf),
[schéma FTDI Basic](https://cdn.sparkfun.com/assets/f/0/c/d/7/FTDI_Basic-v24-5V.pdf).

## Essai de version expérimental

Le propriétaire a ensuite demandé explicitement de tester les requêtes trouvées
dans d'autres implémentations. Le script séparé
`scripts/cn9-version-probe.py` propose uniquement deux constantes, documentées
comme demande de version dans le protocole de référence pour climatiseurs :

| Variante | Octets sur le fil attendus | Source |
|---|---|---|
| Sans CRC | `FF FF 0A 00 00 00 00 00 00 61 00 07 72` | Type 61, capacités 0007, checksum 72 |
| Avec CRC | `FF FF 0A 40 00 00 00 00 00 61 00 07 B2 FF 55 01` | Flag 40, checksum B2, CRC ARC FF01, FF échappé FF55 |

Le type et le payload sont corroborés par les implémentations hOn et SmartAir2
installées dans ESPHome 2026.11.2 et les conventions de
[HaierProtocol](https://github.com/paveldn/HaierProtocol/blob/d3334a1be24da142dd7fb68c6d2abfd628bfaded/doc/protocol_reference.rst).
**Leur signification et leurs effets sur ce réfrigérateur restent inconnus.**
Une demande de version de référence n'est pas une garantie d'absence d'effet
sur un appareil dont le protocole n'est pas identifié.

L'opt-in `--allow-unvalidated-fridge-probe` est obligatoire. Le script reste
hors du CLI de collecte et hors du firmware ESPHome ; il n'expose aucun argument
HEX arbitraire. Il ouvre un nouveau fichier exclusivement, écoute 2 s, abandonne
l'émission si un trafic spontané apparaît, puis effectue au plus **un appel
d'écriture** et écoute 15 s. Aucun retry, ACK automatique, étape suivante du
handshake ou changement de consigne. Une écriture partielle ou en échec ne fait
jamais l'objet d'une répétition.

Le journal distingue intention d'envoi, octets acceptés par le pilote, réception
brute, éventuel écho et réponse candidate de type 62. Il ne prouve pas les octets
physiquement transmis sur CN9. Un timeout d'écriture indique une longueur
soumise inconnue, pas zéro. Une réponse de version ne validerait pas à elle
seule tout le protocole du réfrigérateur.

Le 4 décembre 2026, sur COM3 à 9600 8N1 : **aucun octet reçu** pendant dix minutes
d'écoute avant/après la remise en marche, puis aucune réponse observée à chacune
des deux variantes, soumises une fois (13 puis 16 octets acceptés par le pilote).
RX FTDI sur W-TX, TX FTDI sur W-RX et masse commune ont été confirmés par le
propriétaire ; TX est resté raccordé durant la capture logicielle en réception.
L'isolation, les amplitudes instantanées et le fonctionnement électrique RX/TX
n'ont pas été vérifiés par un instrument indépendant.

Cette absence de réponse ne démontre ni une interface désactivée ni une
incompatibilité définitive avec ces transports. Les fichiers locaux sont
conservés sous `captures/` et le bilan sous `build/ftdi-session-report.md`.
