> Note historique du reverse engineering. Pour utiliser le composant, suivre le [README actuel](../../README.md). Les chemins de travail anciens sont conserves comme contexte.

# Diagnostic CN9 WIFI et initialisation

## Ce qui est établi, ce qui ne l'est pas

**L'absence de trafic UART n'est pas une preuve d'interface désactivée.** Une carte
peut attendre le premier message d'un module, une négociation, une option de
configuration, ou n'émettre qu'au démarrage. Il faut aussi envisager le mauvais
fil, des niveaux/polarités inadaptés, des composants absents ou un signal non UART.
Le diagnostic affiche donc « silence non concluant / interface state unknown ».
Il ne lance jamais une requête pour lever cette incertitude en mode passif.

Aucune trame CN9 n'a été validée sur **HCR3818ENPT / Hodgen 0061800967**.
L'émulation ESPHome reste exclue des profils passifs et sa liste blanche reste
vide. Sur demande explicite du propriétaire de tester des références externes,
un [essai PC distinct](ftdi.md#essai-de-version-expérimental) a soumis une fois
chacune les deux variantes d'une requête de version de référence. Ces essais
non validés pour le réfrigérateur n'établissent aucune compatibilité et ne
modifient pas les conditions d'activation du composant ESPHome.

## Étude des familles Haier

### SmartAir2 et hOn sur les climatiseurs

Les implémentations [ESPHome Haier](https://esphome.io/components/climate/haier/)
et [HaierProtocol](https://github.com/paveldn/HaierProtocol) décrivent des
climatiseurs et un transport partagé. L'application commerciale n'identifie pas
à elle seule le protocole série : la documentation des
[modules](https://github.com/paveldn/haier-esphome/blob/master/docs/haier_modules.rst)
indique notamment que KZW-W002 utilise SmartAir2 mais peut supporter deux variantes
du protocole, tandis que des modules ESP32-for-Haier plus récents visent hOn.
Cela ne démontre ni l'identité de CN9, ni la présence de ces composants sur notre
carte, ni la compatibilité des commandes entre familles d'appareils.

La couche étudiée dans HaierProtocol, révision
[`d3334a1`](https://github.com/paveldn/HaierProtocol/tree/d3334a1be24da142dd7fb68c6d2abfd628bfaded),
est une **hypothèse de reconnaissance** :

| Partie logique avant échappement | Taille / convention étudiée |
|---|---|
| Marqueur | FF FF |
| Longueur | 1 octet, 8 + taille du payload, sans marqueurs/checksum/CRC |
| Flags | Bit 40 : présence du CRC ; autres bits restent non interprétés |
| Réservé | 5 octets, généralement nuls dans les trames générées par cette bibliothèque |
| Type | 1 octet, index logique 9 |
| Payload | 0 à 233 octets pour la limite de cette implémentation |
| Checksum | Somme sur longueur..payload, plus 55 pour chaque FF échappé dans cette plage |
| CRC optionnel | CRC16/ARC, init 0000, poly réfléchi A001, sur longueur..payload, stocké big endian |

Après les deux marqueurs, **chaque FF est suivi de 55**, y compris dans le checksum
et le CRC. Le nombre d'octets sur le fil diffère donc de la longueur logique.
Le parser conserve les octets bruts, décode séparément cette hypothèse, et rend
visibles les échecs de checksum/CRC. Le CRC est distinct du CRC16/MODBUS init FFFF,
little endian de l'hypothèse A5 Fisher & Paykel. Son vecteur `123456789` vaut BB3D.
La documentation HaierProtocol corrige ici une description simplifiée du README :
il faut examiner le [format détaillé](https://github.com/paveldn/HaierProtocol/blob/d3334a1be24da142dd7fb68c6d2abfd628bfaded/doc/protocol_reference.rst)
et le [code de transport](https://github.com/paveldn/HaierProtocol/blob/d3334a1be24da142dd7fb68c6d2abfd628bfaded/src/transport/haier_frame.cpp).

Dans le code ESPHome 2026.11.2 observé :

- hOn démarre une requête de version 61 avec des capacités du module, attend 62,
  puis demande l'identifiant 70/71 avant la première demande d'état. La réponse
  de version sert aussi à déterminer des capacités telles que le mode CRC.
- SmartAir2 commence également par l'échange de version, puis passe à sa demande
  d'état, avec des sous-commandes et une gestion de réponse propres à sa variante.
- Le transport gère réponses, délais, cooldown et tentatives ; ce fonctionnement
  de maître côté module peut expliquer une ligne silencieuse en l'absence de
  module. C'est une explication **possible**, pas une preuve pour CN9.
- Les états, alarmes, réseau et mises à jour ont d'autres types. Une trame de
  type 01 peut lire **ou modifier** des paramètres : ce type ne constitue jamais
  une liste blanche de lecture. Les types OTA, configuration et wake-up ne sont
  pas automatiquement autorisés non plus.

Sources du handshake :
[hOn](https://github.com/esphome/esphome/blob/2026.11.2/esphome/components/haier/hon_climate.cpp),
[SmartAir2](https://github.com/esphome/esphome/blob/2026.11.2/esphome/components/haier/smartair2_climate.cpp),
[types HaierProtocol](https://github.com/paveldn/HaierProtocol/blob/d3334a1be24da142dd7fb68c6d2abfd628bfaded/src/protocol/haier_frame_types.h).

### Autres générations U+ et réfrigérateurs

La [notice constructeur MK-QTWIFI-13](https://resource.haigeek.com/download/resource/selfService/admin/%E6%B5%B7%E5%B0%94MK-QTWIFI-13%E4%BA%A7%E5%93%81%E7%94%A8%E6%88%B7%E6%89%8B%E5%86%8C_20190725174705625.pdf),
pages 8–9, distingue UART-LOG et UART-COM ; elle indique 9600 8N1 et TTL 5 V
pour UART-COM. Ce module de l'écosystème U+ n'identifie pas celui prévu sur CN9.
Ses valeurs sont un point de comparaison documentaire, jamais une mesure de
notre carte, et son brochage ne doit pas être transposé.

Le projet de réfrigérateur
[zee-refrigerator-local](https://github.com/realzeepro/zee-refrigerator-local/blob/main/README.md)
étudie un HRF-538TIFB1U1 connecté via uSS/HRDP **sur le LAN**, avec clé locale et
format de rapport propres à ce modèle. Son handshake réseau n'est pas le
handshake UART entre module et carte. Aucun mapping de ses températures ou modes
n'est repris pour le HCR3818ENPT. Les générations U+/Haismart, hOn et SmartAir2
ne doivent pas être confondues sur la seule présence du mot Haier ou Wi-Fi.

Le format A5 du [projet Fisher & Paykel](reference-analysis.md) reste une piste
distincte pour CN3/CN4 ou CN9. Le rapport tente les deux transports en lecture
seule, conserve les formats inconnus et n'attribue aucune entité métier.

## Trois UART : profils et limites physiques

Pour un ESP32-S3, utiliser les [profils S3 et GPIO4/5/6](esp32-s3.md) ; le tableau
ci-dessous décrit les profils ESP32 classique initialement livrés.

Un UART matériel écoute **un fil RX**. CN9 duplex + CN3 duplex + CN4 représentent
cinq fils ; trois UART ne peuvent pas tous les capturer simultanément.

| Profil fourni | A : UART1, GPIO32 | B : UART2, GPIO33 | C : UART0, GPIO34 |
|---|---|---|---|
| diagnostic.yaml | Premier fil au choix | Deuxième fil | Non utilisé |
| diagnostic-cn9.yaml | CN9 W-TX | CN3 D-TX | CN4 BUS |
| diagnostic-cn9-duplex.yaml | CN9 W-TX | CN9 W-RX | CN3 D-TX témoin |

Les noms sont ceux de la sérigraphie, **pas une direction validée**. Pour un témoin
CN4 avec CN9 duplex, modifier `tap_c` et déplacer la prise hors tension. Pour CN3
dans les deux sens, consacrer deux voies à CN3 et une à CN9. Ne jamais réunir
deux sorties dans une entrée pour augmenter artificiellement le nombre de voies.
CN4 non équipé reste soumis à la qualification matérielle préalable.

UART0 exige `logger.baud_rate: 0`, `CONFIG_ESP_CONSOLE_NONE: y`, sans autre
composant `uart:`. Le validateur refuse les conflits ; le profil CN9 fournit ces
options. Les pins flash/strap et les GPIO1/3 de programmation ne sont pas utilisés
pour les prises du réfrigérateur. Le boot ROM peut toujours parler sur GPIO1
avant notre code : **ne jamais raccorder GPIO1 à la carte**. Le flash USB reste
possible sur banc, sans appareil raccordé.

## Capturer le démarrage du réfrigérateur

La réception démarre à la priorité matérielle ESPHome, avant le Wi-Fi. Le serveur
TCP est créé plus tard depuis la boucle. Une archive conserve les **32 premiers
records par voie**, indépendamment de la publication et de l'historique normal.
Elle n'est pas écrasée par une voie plus active et est rejouée à chaque connexion
TCP avec `boot_replay: true`. Le PC déduplique par session/seq et restaure l'ordre.
Cette archive contient les configurations, erreurs et blocs bruts (éventuellement
TX expérimentaux), pas seulement les trames reconnues.

Elle est bornée et volatile : quota consommé = fin de l'archive pour cette voie,
pas fin de la capture normale. L'historique TCP normal continue de tourner et
ses pertes restent comptées. L'archive ne protège pas contre un débordement FIFO,
un mauvais format UART ou une coupure d'alimentation de l'ESP32. Les compteurs
`boot_not_retained` désignent les records ultérieurs hors archive, pas forcément
des octets perdus par la capture normale.

Procédure après validation des niveaux et de l'isolation :

1. Alimenter **l'ESP32 indépendamment** du réfrigérateur, qui est encore éteint.
2. Attendre `Capture Ready before fridge power on = on`. Les UART doivent être
   déjà configurés à un débit/polarité fixes ; ne pas scanner pendant cet essai.
3. Armer `Capture Arm startup archive`, puis démarrer le collecteur si possible.
4. Mettre le réfrigérateur sous tension et ajouter le marqueur `fridge_power_on`
   via le champ libre ou l'action API. Ce marqueur humain/HA comporte une latence.
5. Capturer plusieurs minutes. Si le PC/Wi-Fi se connecte en retard, les premiers
   records conservés sont exportés avant l'historique normal.
6. Répéter une autre mise sous tension seulement dans des conditions compatibles
   avec les consignes constructeur, avec l'autre polarité ou un format étayé.

Si l'ESP est allumé en même temps que le réfrigérateur, il peut manquer une trame
émise avant son initialisation. Aucun firmware ESPHome ne peut récupérer ces
octets rétroactivement. Le zéro trafic n'autorise aucun « probe » automatique.

```powershell
esphome compile examples/diagnostic-cn9.yaml
haier-capture collect haier-cn9-diag.local captures/cold-start.jsonl --duration 300
haier-capture analyze captures/cold-start.jsonl --mode haier_wifi --startup-marker fridge_power_on --startup-seconds 120 --output captures/cn9.md
```

Le rapport contient toutes les hypothèses FF-FF, leur intégrité, les types, les
fenêtres précoces et les paires 61/62, 70/71, etc. sur les deux fils CN9 avec
réglages identiques et réponse sous 2 s. Ces paires ne prouvent ni causalité, ni
direction, ni handshake valide. Sans marqueur, l'ancrage est explicitement
`first_observed_RX_NOT_power_on`. Le silence de chaque voie déclarée dans hello
reste visible même si aucun bloc raw n'existe. Le mode générique et l'analyse
A5 restent accessibles pour ne pas enfermer la recherche dans un format connu.

Pour explorer le rapport sans matériel : `haier-capture demo captures/cn9-demo.jsonl
--cn9`, puis la même commande analyze. Cet échange et ses réponses sont
**fictifs**, marqués synthetic, et ne constituent aucune validation pour l'émulation.

## Émulation expérimentale : mécanisme livré, liste blanche vide

Par défaut `emulation.enabled: false`, `steps: []`. Le code d'émission est exclu
du binaire passif par `HAIER_DIAG_EXPERIMENTAL_TX`. L'action HA ne peut ni
introduire des octets arbitraires ni activer du code absent. Aucun handshake AC
n'est préinstallé. Aucune émission sur appareil n'a été réalisée.

Pour une future liste de trames validées, le schéma `emulation` exige :

- `enabled: true`, un canal identifié CN9 et un GPIO TX libre adapté ; confirmation
  déclarative de l'interface électrique validée et du module d'origine déconnecté ;
- paramètres UART explicites identiques à ceux réellement appliqués lors de
  l'armement, et inversion TX définie séparément ;
- pour chaque étape, `trigger_hex` exact (vide uniquement pour la première étape
  initiée par le module), `tx_hex` exact de 1 à 96 octets et délai ≥20 ms ;
- identité HCR3818ENPT / 0061800967, `validated`, `non_actuating` et
  `direction_verified` vrais, `capture_sha256`, `reviewed_by` et `evidence`.

Ces déclarations **ne valident pas automatiquement** la sémantique ou la sécurité
d'une trame : elles doivent documenter une vraie revue de captures identifiées,
dans les deux sens, sur la même carte. Un checksum correct, un type « query »
sur climatiseur, ou une copie d'un dépôt ne suffit pas. Aucune étape n'est fournie
car cette preuve manque encore.

L'activation à la compilation ne lance rien automatiquement. L'action API
`experimental_emulation(enabled: true)` arme une séquence une fois, seulement
après démarrage complet des UART et correspondance des paramètres. Les actions
suivantes exigent la réponse RX exacte prévue, sans masque, substitutions ou
génération de champs. Aucun polling ni retry.
Un déclencheur RX exige une limite de burst fournie par le timeout matériel UART.
Le logiciel ne devine jamais cette limite à partir d'une FIFO partiellement
remplie ; si le driver ne fournit pas de limite exploitable, la séquence expire
sans émission plutôt que de reconnaître un simple préfixe.
Limites : 8 étapes, durée ≤30 s, 30 s minimum entre armements. Le port est
exclusivement possédé par la tâche RX.
L'écriture FIFO est non bloquante et les octets réellement soumis sont exportés
comme `kind: tx`, jamais assimilés à du trafic reçu du réfrigérateur.

Arrêt, expiration, fin de séquence, erreur UART, reconfiguration ou scan annulent
la séquence. Le GPIO TX est déconnecté après vidage de la trame en cours. Aucun
changement de format n'est appliqué au milieu d'une émission. Avant OTA ou arrêt,
désarmer et attendre la notification `emulation_disarmed_tx_detached` ; une coupure
matérielle peut évidemment tronquer une trame. Ne pas mettre deux maîtres en
parallèle. Les commandes de réglage, activation, reset, upgrade, déverrouillage
et contournement de protection restent hors périmètre de cette liste blanche.

Pour activer ce mode un jour, une nouvelle revue doit fournir de véritables
captures et renseigner cette configuration ; il ne suffit pas de changer un
booléen sur l'exemple passif. Les tests de séquence sont exclusivement synthétiques
et ne constituent pas une validation des trames sur le réfrigérateur.
