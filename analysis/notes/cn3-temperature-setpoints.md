> Note historique du reverse engineering. Pour utiliser le composant, suivre le [README actuel](../../README.md). Les chemins de travail anciens sont conserves comme contexte.

# Consignes de température décodées avec Logic

Profil : **Haier HCR3818ENPT / Hodgen 0061800967**, CN3, codage 1/3/5 ms,
blocs AA de 20 octets, MSB, SUM8. Indices à partir de zéro.
Ces valeurs sont des **consignes configurées dans les messages**, pas des
températures mesurées dans les compartiments. Le comportement effectif de la
régulation Auto Set n'est pas déduit de ces seuls champs.

## Réfrigérateur

Conversion observée : **consigne °C = valeur binaire de l'octet 3 − 1**.

| Consigne affichée et confirmée | Octet 3 HEX | Valeur décimale |
|---|---:|---:|
| +1 °C | 02 | 2 |
| +3 °C | 04 | 4 |
| +5 °C | 06 | 6 |
| +7 °C | 08 | 8 |
| +9 °C | 0A | 10 |

Les cinq états ont été capturés sur CH0/D-TX et CH1/D-RX, avec le congélateur
maintenu à −18 et Auto Set désactivé. Les retours à +5 retrouvent le code 06.
Le code 0A pour +9 confirme une interprétation binaire et non BCD.

Un premier essai avait été étiqueté +6 après une instruction erronée supposant
un pas d'un degré. La clarification des préréglages a invalidé cette annotation.
Le fichier est conservé, mais son label `fridge6` est explicitement exclu des
régressions dans `build/temperature-corrections.jsonl`. Une nouvelle capture à
+7 confirmée indépendamment fournit le point 08. Aucun +6 n'est publié comme
valeur observée et aucun code inconnu n'est extrapolé.

## Congélateur

Conversion observée : **consigne °C = valeur binaire de l'octet 4 − 30**.

| Consigne affichée et confirmée | Octet 4 HEX | Valeur décimale |
|---|---:|---:|
| −22 °C | 08 | 8 |
| −20 °C | 0A | 10 |
| −18 °C | 0C | 12 |
| −16 °C | 0E | 14 |
| −14 °C | 10 | 16 |

Les cinq états ont été capturés sur les deux voies, avec le réfrigérateur
maintenu à +5 et Auto Set désactivé. Le retour à −18 retrouve le code 0C.
Le code 10 pour −14 est 16 en décimal, ce qui confirme aussi le format binaire.

La notice Haier indique qu'un premier appui sélectionne le réglage, que les
appuis suivants font défiler les préréglages et que la mémorisation intervient
après cinq secondes sans action. Les appuis utilisés sont ceux de l'interface
normale ; aucune commande série n'a été générée. Source :
[notice fabricant HCR3818ENPT hébergée par Darty](https://fc.darty.com/notices/4/e/9/8/4e9820773cafd8cf963fb93569c56875fec9a1db.pdf), section réglage des températures.

## Preuves et reproductibilité

Chaque état est enregistré dans un répertoire `captures/temperature-*/` avec
le fichier natif `capture.sal`, les transitions `digital.csv`, le manifeste
du périphérique réel et `operator-state.json`. Les fichiers `decoded.*` sont
les résultats du décodeur en vigueur lors de l'acquisition ; un décodage avec
le profil final est regroupé séparément dans `build/temperature-reports/`.

`build/temperature-snapshots.jsonl` conserve les annotations originales et les
résumés ; `build/temperature-corrections.jsonl` conserve l'invalidation du point
+6 sans réécrire les preuves. Les heures concernent des états stables déjà
confirmés, pas une mesure de la latence de propagation du réglage.

Le script `scripts/fit_temperature_fields.py` recherche les relations affines
sur toutes les annotations valides : il retrouve exclusivement l'octet 3 pour
la consigne réfrigérateur, et 4 pour celle du congélateur, sur les deux voies.
Il exige trois consignes distinctes, exclut le checksum, les champs variables
dans un état, les groupes avec mauvaise somme et les labels corrigés. Les
changements de l'autre compartiment servent de contrôle croisé.

```powershell
python scripts/fit_temperature_fields.py
haier-capture analyze-pulses captures/temperature-fridge7-verified-.../digital.csv --profile hcr3818enpt-cn3 --output build/temperatures.md --frames-csv build/temperatures.frames.csv
```

Le chemin de capture de cet exemple doit être remplacé par le répertoire réel.
Le profil ne publie des consignes que pour les cinq codes observés de chaque
compartiment, dans une trame AA structurelle à SUM8 correcte. Un code inconnu
reste non attribué ; porte et Auto Set peuvent néanmoins être décodés dans
cette même trame si son intégrité est valide.

Les tests incluent les dix préréglages, leur indépendance, les codes inconnus,
les mauvaises sommes et le rejet d'annotations erronées. Aucune conversion
de température du projet Fisher & Paykel n'est utilisée.

## Limites et état final

Le mapping des **températures réellement mesurées** reste inconnu. Les autres
octets n'ont pas été nommés températures sans comparaison à une mesure
indépendante. Le profil décrit les consignes configurées ; les cibles
effectivement appliquées par Auto Set, hors du cas initial +5/−18, restent à
vérifier séparément.

Le propriétaire a confirmé le retour à +5/−18, Auto Set et Lock actifs, toutes
portes fermées. Une capture finale vérifie le retour des messages aux valeurs
initiales. Le S3 est inchangé ; toute l'analyse a été réalisée sur PC avec Logic.
