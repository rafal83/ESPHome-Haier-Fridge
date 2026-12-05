# Reverse engineering : résultats et outils

Cette section rassemble les résultats utiles sans mélanger les essais anciens
aux instructions d'installation du composant.

## Ce qui est établi

Sur **HCR3818ENPT / Hodgen 0061800967**, CN3 transporte des impulsions : bas de
1 ms, hauts de 1/3 ms pour les bits et de 5 ms pour la synchronisation.
Les messages étudiés contiennent 20 octets, MSB d'abord, puis un symbole zéro.
Le dernier octet correspond à SUM8 des 19 précédents.

| Trame AA, indices à partir de zéro | Interprétation validée |
|---|---|
| Octet 3 | Consigne frigo = brut − 1, pour les codes observés 2/4/6/8/10 |
| Octet 4 | Consigne congélateur = brut − 30, pour les codes 8/10/12/14/16 |
| Octet 8, masque `0x02` | Auto Set sélectionné |
| Octet 10, masque `0x01` | État agrégé des portes supérieures |

La corrélation portes/éclairage n'a pas été séparée. Les trames 5A restent sans
mapping métier. Les températures mesurées, compresseur, ventilateurs, dégivrage,
erreurs et compteurs ne sont pas identifiés.

## Pistes encore ouvertes

- L'octet 5 vaut 35 et l'octet 15 vaut 4 dans le corpus examiné. Ils pourraient
  sembler compatibles avec une température, mais sont constants : aucune
  interprétation comme température intérieure n'est validée.
- Le bit 0 de l'octet 8 sur D-RX est candidat pour Lock, encore hors mapping.
- Le silence observé sur CN9 ne prouve pas sa désactivation ni l'absence d'une
  initialisation par un module. Les protocoles de climatiseurs ne sont pas
  transposés au réfrigérateur.
- CN10 n'a pas fourni d'échange exploitable dans les captures examinées.

## Projet de référence

[nickthelomas/esphome-fisher-paykel-fridge](https://github.com/nickthelomas/esphome-fisher-paykel-fridge)
reste utile pour la méthode. Son UART inversé, format A5 et CRC16 ne correspondent
pas au codage physique observé ici. Aucun mapping de ce projet n'est importé
comme preuve. Voir [l'étude détaillée](notes/reference-analysis.md) et les
[notices de licence](../THIRD_PARTY_NOTICES.md).

## Aller plus loin

- [Capturer avec le firmware et analyser sur PC](../docs/capture.md)
- [`examples/`](examples/) : anciens diagnostics UART CN9/CN3/CN4, séparés du composant CN3
- [`scripts/`](scripts/) : pilotage Logic, rejeu du parser C++ et études de consignes
- [`notes/`](notes/) : historique détaillé, conservé pour la traçabilité

Les anciens scripts expérimentaux ne sont pas nécessaires au composant principal.
Le probe CN9 est un outil actif distinct avec consentement explicite ; ne pas
l'utiliser pour deviner un protocole sur un connecteur inconnu.
Les captures et preuves originales du poste de travail restent dans `.local/`,
hors publication. Les chemins cités dans les notes historiques reflètent parfois
l'ancienne organisation du dossier.
