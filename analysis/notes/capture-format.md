> Note historique du reverse engineering. Pour utiliser le composant, suivre le [README actuel](../../README.md). Les chemins de travail anciens sont conserves comme contexte.

# Transport TCP et format de capture v1

L'entrée USB–UART emploie le même JSONL avec `source=usb_serial`, `uart=null`,
`inverted=null` et `timestamp_source=host_read_monotonic`. Ses horodatages et
compteurs ont des limites distinctes du firmware ESP32 : voir [ftdi.md](ftdi.md).
En particulier, `driver_uart_errors=null` ne signifie pas zéro erreur UART.

Serveur TCP sur port 6638 par défaut, un client actif. Flux JSONL, une
ligne par enregistrement, encodée UTF-8, sans commandes entrantes. Le collecteur ne transmet
aucun octet vers l'ESP et le firmware n'a aucun parser de commandes TCP.
L'API native ESPHome chiffrée sert aux réglages et marqueurs. Le flux TCP brut
n'est pas chiffré/authentifié : le réserver au réseau local de diagnostic.

Les types sont `hello`, `config`, `raw`, `marker`, `error`, `scan`, `stats`,
`tx` et `emulation`. Les deux derniers sont réservés au mode expérimental ;
`tx` contient les octets effectivement soumis au FIFO et n'est jamais analysé
comme une réception de l'appareil.
Tous ont `v:1` et un `session` aléatoire par démarrage. Hors hello, ils portent
`seq` et `t_us`. `seq` est alloué atomiquement à l'acquisition ; deux tâches
peuvent poster des numéros voisins dans un ordre différent. Ne pas trier les
octets d'une voie par l'heure de réception du PC. Les compteurs atomiques et le
numéro séquentiel utilisent 32 bits : conserver les sessions plus courtes que
leur période de débordement (4 milliards d'octets/enregistrements). Le temps
monotonique est 64 bits.

```json
{"v":1,"session":"12345","seq":42,"t_us":12345678,"kind":"raw","channel":0,"generation":2,"capture_dropped":0,"baud":9600,"bits":8,"parity":0,"stop":1,"inverted":1,"timeout":1,"hex":"a5fc1cff03"}
```

Cet exemple montre un bloc, pas une trame complète. `channel` 0=A, 1=B, 2=C,
255=marqueur global. Le profil à trois voies associe A/B/C à UART1/2/0 ;
`uart` et `tap` documentent le périphérique et le fil observé. L'étiquette du
fil ne prouve pas sa direction électrique. `parity` 0=None, 1=Even, 2=Odd. Le bloc contient au plus
128 octets dans le firmware. `t_us` date le traitement de l'événement ; les
portions d'un événement long sont espacées par une estimation du temps UART.
`timeout` vaut 1 sur la dernière portion d'un événement timeout IDF. Le seuil
matériel est quantifié en symboles UART et borné à 64 symboles ; il peut donc
différer de `gap_us`, surtout aux débits extrêmes. Le calcul des débuts de blocs
est estimé ; les délais de FIFO et timeout ne sont pas des temps de vol mesurés.
`rx_idle_us` est l'estimation de l'attente de silence du driver sur cet événement,
compensée par l'analyse pour éviter une fausse coupure entre un bloc FIFO et le
dernier bloc timeout d'un même burst. `t_us` brut n'est jamais réécrit. Cette
compensation ne supprime pas la gigue d'interruptions/tâches. Si le seuil matériel
est inférieur au `gap_us` demandé, le timeout seul ne force pas une fin de trame.

`generation` change après chaque reconfiguration, même vers le même réglage.
Les octets présents dans le ring au changement sont flushés et leur nombre est
compté dans `reconfig_discard` (borne inférieure : le contenu FIFO en transition
n'est pas exactement mesurable). Ce n'est pas une perte normale masquée. Tout
réglage HA interrompt un scan sur cette voie ; le réglage manuel demandé devient
actif. Stopper/terminer un scan restaure le réglage qui le précédait.

`capture_dropped` accompagne chaque record de voie et augmente si la file capture
est pleine. Les records `error` indiquent `parity`, `framing`, `break`,
`fifo_overflow`, `ring_full`, `event_read_mismatch`, `event_queue_near_full` ou
`configuration_failed`. Les erreurs matérielles ne donnent pas toujours le
nombre exact d'octets affectés. Le high-water mark de file événements est une
observation après dequeue ; il ne constitue pas une preuve d'absence de perte
d'événement entre deux observations.

Les records `stats`, chaque seconde et par canal, incluent `bytes`, `errors`,
`dropped`, `overflows`, `reconfig_discard`, `event_high`, `capture_high`,
`control_dropped`, `history_dropped`, ainsi que `free_heap`, `largest_heap`,
`minimum_heap` pour le heap interne 8 bits (octets). `hello` annonce les pertes cumulées connues
à la connexion. Les ruptures `seq` indiquent des records manquants dans la fenêtre
observée ; elles ne prouvent rien avant le premier ou après le dernier record.
L'analyse coupe les trames aux changements de génération, erreurs, pertes
capture et trous de séquence globaux (approche conservatrice sur toutes les voies).

L'archive initiale conserve les 32 premiers records par voie, configurations et
erreurs comprises. Chaque connexion reçoit un instantané de cette archive avant
l'historique normal, avec `boot_replay: true`. Le champ seq original est conservé.
Des doublons et records anciens après un record récent sont donc possibles ;
l'outil PC déduplique et restaure l'ordre seq. Les annotations hors ligne restent
datées sur t_us. hello expose `boot_armed_us`, `boot_capacity_per_channel`,
`boot_records`, `boot_not_retained`, `capture_ready` et les voies configurées,
y compris silencieuses. Voir [CN9](cn9-wifi.md) pour la procédure de démarrage.

L'historique garde 256 records, puis élimine les plus anciens. Un envoi partiel
reste en attente avec son offset. À déconnexion, le record en attente est compté
perdu ; TCP n'acquitte pas la persistance sur disque du PC. Les records déjà
acceptés par la pile réseau peuvent être perdus en cas de panne sans être
récupérables. Le collecteur sauvegarde uniquement des lignes complètes, ajoute
`host_received_utc`, flush après chaque lecture et reconnecte par défaut. Flush
assure le passage au système d'exploitation, pas la durabilité contre panne de
courant (pas de fsync par ligne). Conserver le JSONL original pour toute analyse.

## Détection et rapports

La version 0.8.0 ajoute `pulse_edges` : `start_us`, `t_us`, `offsets_us` (1 à 32
entiers relatifs en microsecondes), `levels` (chaîne de niveaux échantillonnés),
`first_edge_index` (compteur ISR par voie), `generation` (cycle d'activation de
la capture brute), `capture_dropped`, compteurs de pertes brutes, session,
séquence, canal et repère. Ce sont les fronts avant filtrage, sans hypothèse de
longueur ni d'en-tête. La génération n'est pas celle des `pulse_frame`.
`stats` précise l'état demandé/appliqué de la capture et les pertes, même sans
nouvelle trame. Les marqueurs natifs sont datés par l'ESP. Voir le
[mode d'analyse des inconnues](cn3-unknown-frames.md).

Le composant de réception par impulsions `haier_cn3` ajoute `pulse_frame`
(version 1) : 20 octets HEX, `channel`, `tap`, `seq`, `generation`, `start_us`,
`t_us` (fin à la synchronisation suivante), `structure_ok`, `checksum_ok`,
`glitch_corrected`, `capture_dropped`, `frame_queue_dropped`, `history_dropped`
et `boot_replay`. Le `profile` explicite `hcr3818enpt-cn3` autorise l'analyse PC
à appliquer le mapping validé, en recalculant SUM8 ; le transport seul ne
sélectionne pas un modèle. Les champs figurent dans `pulse_fields` du JSON.
Les flags invalides et fragments ne deviennent pas des états Home Assistant.
L'extracteur conserve les frontières CN3 dans tous les modes, sans calcul de
temps UART. Ce flux exporte les blocs décodés, pas les timings bruts de chaque
impulsion. Voir [cn3-firmware.md](cn3-firmware.md).

Les fenêtres `scan` portent les paramètres effectifs, `bytes`, `errors`, `unique`,
`repeated`, `headers`, `frames`, `score`. `repeated` compte les répétitions de
bursts terminés par silence à l'aide de signatures bornées ; ce n'est pas une
preuve cryptographique. Le score privilégie diversité, répétitions de bursts et
faible taux d'erreurs plutôt que le volume reçu ; A5 n'apporte aucun bonus.
Le score est une heuristique de classement, pas une probabilité. Silence,
diversité <3 octets ou un seul octet occupant >98 % des données reçoivent -100. La présence
d'octets A5 ne valide pas le format de référence. Deux configurations peuvent
décoder les mêmes octets (notamment 1/2 stops) ; un scan passif ne lève pas
toutes les ambiguïtés. Les réglages réellement probables nécessitent des
captures longues, des essais répétés et éventuellement un analyseur logique.

Le rapport JSON détaille tous les groupes et compteurs. Le Markdown montre
jusqu'à huit exemples par groupe et les trente meilleures fenêtres. Il conserve
les effectifs totaux. Les offsets des champs commencent à zéro. Un masque
`changing_bits=4` signifie que le bit 2 a varié, sans lui attribuer une fonction.
Les marqueurs venant de l'API sont datés à leur arrivée sur l'ESP ; les marqueurs
`mark` ajoutés hors ligne sont explicitement annotés `origin=offline_annotation`.

La recherche de checksums teste XOR, SUM8, sommes négative/complémentée,
CRC8-ATM, MAXIM, SAE-J1850, CRC16-MODBUS, CCITT-FALSE et XMODEM, les deux ordres
pour les CRC16. Par défaut : début couvert 0..8, checksum avant 0..4 octets de
trailer, au moins 3 trames **distinctes**, 2 payloads différents et 95 % de
concordance. Les plages peuvent être élargies en CLI. Un résultat n'exclut ni
une coïncidence, ni un autre CRC/init/xorout, ni un checksum à une autre position.
Les fragments interrompus ne soutiennent pas la recherche de champs/checksums.
