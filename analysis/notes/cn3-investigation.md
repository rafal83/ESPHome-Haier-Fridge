> Note historique du reverse engineering. Pour utiliser le composant, suivre le [README actuel](../../README.md). Les chemins de travail anciens sont conserves comme contexte.

# Première observation CN3 D-TX — 4 décembre 2026

**Mise à jour :** le décodage des impulsions a depuis identifié une structure
cohérente de 20 octets avec SUM8. Le [rapport actuel](cn3-pulse-protocol.md)
remplace les anciennes hypothèses de débit UART ci-dessous ; ces premières
observations sont conservées pour leur traçabilité.

Le propriétaire a confirmé : RX du FTDI sur D-TX, GND commun, TX du FTDI
débranché, afficheur d'origine toujours raccordé. COM3 correspond à l'adaptateur
USB 0403:6001, numéro [identifiant FTDI]. L'amplitude instantanée du signal et l'isolation
secteur ne sont pas qualifiées par cette capture.

Une capture de 60 s à 9600 8N1, sans modification de l'inversion du FTDI, a donné :

| Observation | Valeur |
|---|---:|
| Octets retournés par le pilote | 16 944 |
| Octets 00 | 16 917 (99,84 %) |
| Valeurs distinctes | 20 |
| Trames A5/longueur/5A reconnues | 0 |
| Octets soumis à l'émission | 0 |
| Pertes dans la file logicielle | 0 |
| Exceptions de lecture | 0 |

Les erreurs UART/FIFO du pilote restent inconnues. Le découpage générique produit
2372 bursts, pas 2372 messages validés. Une longue séquence de zéros peut résulter
d'un mauvais décodage ou d'un niveau bas prolongé/BREAK : elle ne démontre ni des
échanges valides ni leur contenu métier. L'état d'inversion EEPROM du FTDI n'a
pas été lu ; le champ `inverted=null` conserve cette incertitude.

La prochaine hypothèse à vérifier est une inversion RX au niveau du signal,
avant le décodage UART. Le [projet de référence](reference-analysis.md) rapporte
9600 8N1 inversé et repos bas sur son D-TX, mais il s'agit d'une autre carte.
Complémenter les octets déjà mal décodés ne remplace pas cette inversion.
L'observation électrique du repos et des transitions permettrait de distinguer
cette piste d'un problème de connexion ou de niveau.

Captures et rapports locaux conservés :

- `captures/cn3-dtx-com3-20261204T183930Z.jsonl` : original.
- `build/cn3-dtx-summary.json` : compteurs de la capture complète.
- `build/cn3-dtx-gap.md` et `.json` : découpage générique.
- `build/cn3-dtx-reference.md` et `.json` : comparaison A5.

COM3 a été fermé après cette capture. Aucun essai actif ni commande vers
l'afficheur ou la carte principale n'a été exécuté sur CN3.

## Deuxième relevé après inversion RX

Le propriétaire a programmé `Invert RXD` avec FT_PROG et confirmé une
déconnexion/reconnexion USB. La lecture D2XX identifie un FT232R (type 5),
numéro natif `[identifiant FTDI]` (Windows expose `[identifiant FTDI]`). Deux sauvegardes de
128 octets sont conservées dans `build/ft-prog/` : avant, suffixe
`20261204T184735Z`, et après, suffixe `20261204T185017Z`.
Leurs checksums sont valides et le drapeau d'inversion à l'offset 0x0B passe
de 0x00 à 0x02, soit RXD seul parmi les bits d'inversion.

FT_PROG a aussi réécrit les octets 7, 13, 21, 22 et 96, en plus du checksum.
Leur différence est conservée dans `build/ft-prog/config-diff.json` ; leurs
effets ne sont pas interprétés ici. Aucun retour automatique à la configuration
initiale n'a été effectué et aucune écriture EEPROM n'a été faite par les
scripts du projet. Les valeurs d'origine restent disponibles pour restauration.

Le nouveau relevé de 60 s à 9600 8N1 donne **26 369 octets, dont 26 368 zéros**
et un octet F8, sans trame A5 reconnue. Aucun octet n'a été soumis à l'émission,
aucun débordement de file logicielle ni exception de lecture n'est signalé.
Les erreurs UART/FIFO restent inconnues. L'inversion EEPROM ne suffit donc
pas à obtenir un décodage exploitable dans cet essai ; elle ne permet pas de
conclure au protocole du réfrigérateur.

L'original est `captures/cn3-dtx-inverted-com3-20261204T185052Z.jsonl`.
Les rapports sont `build/cn3-dtx-inverted-gap.md`,
`build/cn3-dtx-inverted-reference.md` et leurs JSON ; les compteurs détaillés
sont dans `build/cn3-dtx-inverted-summary.json`.
Le collecteur conserve `inverted=null` puisqu'il ne lit pas lui-même l'EEPROM ;
la vérification matérielle de configuration est documentée séparément.

COM3 est fermé. Le prochain contrôle utile est une observation électrique de
D-TX avec un équipement adapté à l'isolation : niveaux au repos, amplitude et
durées des impulsions. Des octets 00 produits par le FTDI, même nombreux, ne
prouvent pas des transitions ni un trafic UART correct sur ce fil.

## Balayage complémentaire et LED RX

Le propriétaire signale des clignotements par lots de la LED RX du FTDI.
Le balayage passif a ensuite observé 16 réglages distincts : 300 à 115200 bauds
en 8N1 et plusieurs variantes 7/8 bits, parité et stop à 9600. Les premiers
essais duraient 3 s, puis 1200/2400/600/300 ont été observés 15 s chacun.
L'inversion RX EEPROM est restée active ; aucun octet n'a été soumis au TX.

Les faibles débits produisent davantage de valeurs distinctes, mais aucun
protocole n'est validé. Aucune forme A5/longueur/5A n'a été reconnue : ce résultat
ne rejette pas d'autres formats. Les fenêtres courtes et l'activité physique
variable limitent les comparaisons entre réglages.

La LED RX indique un transfert du FTDI vers le PC, pas la validité UART ou
applicative des messages. Elle peut donc clignoter alors que le pilote renvoie
des octets mal décodés. Les impulsions LED sont étirées pour être visibles et
ne constituent pas une mesure de la durée exacte des échanges.

Le bilan et les chemins des captures sont dans `build/cn3-scan-report.md`,
avec les compteurs détaillés dans `build/cn3-scan-summary.json` et
`build/cn3-lowbaud-summary.json`. COM3 est fermé ; le FTDI reste RX inversé.
La prochaine étape est une trace électrique brute de D-TX, avec fréquence
d'échantillonnage connue, pour mesurer les fronts et le repos avant décodage.
