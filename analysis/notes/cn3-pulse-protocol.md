> Note historique du reverse engineering. Pour utiliser le composant, suivre le [README actuel](../../README.md). Les chemins de travail anciens sont conserves comme contexte.

# CN3 : format mesuré et comparaison au projet Fisher & Paykel

**Mise à jour des champs :** les essais physiques ont depuis corroboré deux
champs du profil PC : portes supérieures (octet 10, masque 01) et Auto Set
(octet 8, masque 02). Voir le [rapport de cartographie](cn3-fields.md).
Le bilan de 751 blocs ci-dessous décrit le corpus initial ; les essais
complémentaires et leurs sources sont détaillés dans ce nouveau rapport.

Le décodage des captures du 4 décembre 2026 met en évidence un codage par durée
d'impulsion. Les essais UART n'avaient pas permis de reconstituer ces messages.
Cette conclusion repose sur les transitions enregistrées et sur la cohérence
des blocs/checksums ; elle ne repose pas sur une simple ressemblance entre cartes.

## Format observé

| Partie | Observation |
|---|---|
| Niveau bas | Environ 1 ms entre les hauts |
| Haut court | Environ 1 ms, interprété comme bit 0 |
| Haut long | Environ 3 ms, interprété comme bit 1 |
| Haut de synchronisation | Environ 5 ms, délimite les blocs |
| Données entre synchronisations | 160 bits, ordre MSB, soit 20 octets |
| Symbole supplémentaire | Un 0 après les 160 bits dans les blocs retenus |
| Premier octet | AA ou 5A dans ce corpus, rôle précis inconnu |
| Dernier octet | Somme des 19 précédents modulo 256, SUM8 |

Les tolérances du décodeur sont ±350 µs autour des valeurs nominales. Les
impulsions parasites de 5 µs ou moins peuvent être filtrées ; leur position est
journalisée et les trames corrigées sont marquées. Les originaux restent intacts.
Les trames à checksum incorrect et les fragments sont conservés dans le JSON.
Le CSV ne mesure pas l'amplitude analogique ni l'isolation électrique.

## Corpus et intégrité

| Source | Durée CSV | Blocs structurels | SUM8 concordantes |
|---|---:|---:|---:|
| `raw/digital.csv` | 44,257280 s | 239 | 239 |
| `captures/logic-direct-20261204T192219Z/digital.csv` | 5,099520 s | 25 | 25 |
| `captures/logic-direct-20261204T193848Z/digital.csv` | 90,132480 s | 487 | 487 |

Au total : **751 blocs**, répartis sur deux voies et cinq messages distincts
après l'essai de verrouillage. La forte répétition ne constitue pas 751 payloads
indépendants ; l'effectif distinct doit accompagner toute conclusion d'intégrité.
Les captures directes sont sauvegardées en `.sal` et CSV, issues du périphérique
réel `[identifiant analyseur]` (`is_simulation=false`), avec 2 Méch/s demandés.

Exemples stables, indices d'octets à partir de zéro :

```text
CH0 / D-TX, AA : AA 00 09 06 0C 23 00 00 02 00 00 00 00 00 00 04 80 00 00 6E
CH0 / D-TX, 5A : 5A 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 5A
CH1 / D-RX, AA : AA 00 00 06 0C 23 00 00 03 00 00 00 00 00 00 04 80 00 00 66
CH1 / D-RX, 5A : 5A 00 00 00 01 00 00 00 00 05 13 50 5F 41 42 00 00 00 00 A5
```

Dans la capture de 90 s, l'intervalle médian entre blocs AA est d'environ 370 ms
sur CH0 et 363 ms sur CH1. Les blocs 5A reviennent environ toutes les 5 s. Les
émissions des deux lignes se chevauchent ; aucun appariement requête/réponse
n'est validé. Les étiquettes D-TX/D-RX reprennent le câblage confirmé par le
propriétaire, sans attribuer un rôle maître/esclave au contenu des messages.

## Essai Lock et données fournies par le propriétaire

Le propriétaire rapporte des consignes **congélateur −18 °C, réfrigérateur
+5 °C**, avec **Lock et Auto Set actifs** au départ. Pendant la capture de 90 s,
il a déverrouillé puis reverrouillé le panneau en conservant Auto Set.
Les confirmations utilisateur sont dans `build/logic-lock-events.jsonl` ; leur
heure est celle du message, pas l'instant physique exact de l'appui.

- Sur D-TX, les blocs AA restent identiques, y compris l'octet 2 = 09. Il ne
  constitue pas un mapping validé de Lock ou Auto Set.
- Sur D-RX, l'octet 8 passe de 03 à 02 à environ 72,839 s, puis revient à 03
  à 76,808 s. Seul le bit 0 change dans les données ; le checksum passe de 66
  à 65 puis revient à 66. Dix trames contiennent cette variation.
- Le caractère transitoire évoque un état d'appui, sans établir le sens du bit
  ni un état durable de verrouillage. Un second essai synchronisé est nécessaire.
- Les consignes n'ont pas varié : aucun octet de température ne peut encore
  leur être associé. Toute ressemblance avec un offset du projet de référence
  reste une hypothèse.

Rapports locaux : `build/cn3-pulses-original.md`, `build/cn3-pulses-direct.md`,
`build/cn3-pulses-lock-event.md` et leurs JSON complets.

## Ce qui reste exploitable du projet nickthelomas

Le [projet étudié](reference-analysis.md) reste utile pour la méthode d'écoute
passive, les corrélations expérimentales et la publication d'entités uniquement
après validation. Son décodeur et son mapping ne sont pas interchangeables avec
ceux de ce réfrigérateur :

| Couche | Fisher & Paykel étudié | CN3 HCR3818ENPT observé |
|---|---|---|
| Capture physique | UART 9600 8N1 inversé | Durées bas/hauts 1/1–3–5 ms |
| Ordre des bits décodés | UART LSB | MSB dans le décodage par impulsions |
| Délimitation | A5 + longueur + terminaison 5A | Hauts de synchronisation ; 20 octets + symbole final |
| Intégrité | CRC16 Modbus sur certaines longueurs | SUM8 sur les 19 premiers octets |
| Adresses | FF/FC/04/08 décrites par l'auteur | Aucune adresse identifiée |
| Champs métier | Validés par l'auteur pour son F&P | Non validés sur ce Haier |

Le `5A` observé ici est un premier octet, pas la terminaison du format A5 F&P.
Les licences/attributions conservées sont dans `THIRD_PARTY_NOTICES.md`.

## Rejouer l'analyse et suite firmware

```powershell
haier-capture analyze-pulses raw/digital.csv --output build/cn3-pulses-original.md
haier-capture analyze-pulses raw/digital.csv --glitch-us 0 --output build/cn3-pulses-original-unfiltered.md
```

Le composant ESPHome UART existant ne reconstruit pas ce codage physique.
Le S3 devra disposer d'un chemin de capture des durées, par exemple RMT RX ou
capture de fronts GPIO avec buffers, à qualifier séparément sous Wi-Fi.
Les modes UART restent utiles pour CN9 et d'autres variantes ; ils ne doivent
pas être remplacés globalement. Ce chemin de capture n'est pas encore implémenté
ni flashé. L'adaptation des niveaux vers 3,3 V reste nécessaire après mesure.

Aucune trame n'a été envoyée sur CN3, et aucun mapping d'entité Home Assistant
n'est activé sur la base de cette analyse. Le profil de champs PC est
facultatif, séparé du firmware et limité aux observations corroborées.
