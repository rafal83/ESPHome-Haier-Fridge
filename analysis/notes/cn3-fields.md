> Note historique du reverse engineering. Pour utiliser le composant, suivre le [README actuel](../../README.md). Les chemins de travail anciens sont conserves comme contexte.

# Cartographie CN3 avec Logic — HCR3818ENPT / Hodgen 0061800967

Les champs ci-dessous proviennent des captures réelles des deux fils CN3,
interprétées par le décodeur d'impulsions. Les indices d'octets commencent à zéro.
Le profil PC `hcr3818enpt-cn3` est facultatif et propre à ce modèle/cette carte.
Le S3 et les entités Home Assistant n'ont pas été modifiés.

Les consignes configurées sont désormais décodées elles aussi : octet 3 − 1
pour le réfrigérateur et octet 4 − 30 pour le congélateur. Voir les
[essais dédiés et leurs limites](cn3-temperature-setpoints.md).

## Champs corroborés dans les essais

| Champ du profil | Trame | Octet | Masque | Interprétation |
|---|---|---:|---:|---|
| `fridge_door_open` | AA, 20 octets, SUM8 valide | 10 | 01 | 1 quand une porte supérieure est ouverte ; 0 quand les deux sont fermées |
| `auto_set` | AA, 20 octets, SUM8 valide | 8 | 02 | 1 lorsque Auto Set est actif, 0 lorsqu'il est désactivé |

Ces deux champs sont présents sur CH0/D-TX et CH1/D-RX. Le profil refuse les
autres en-têtes, longueurs, mauvaises sommes et structures invalides. Le nom
de fil ne remplace pas une preuve de rôle maître/esclave ou d'adresse.

### Portes

| Essai | Durée | Trames avec SUM8 correcte | Octet 10 bit 0 |
|---|---:|---:|---|
| Porte supérieure droite, fermée → ouverte → fermée | 72,458240 s | 392 | 0 → 1 → 0 sur les deux voies |
| Porte supérieure gauche, fermée → ouverte → fermée | 93,716480 s | 506 | 0 → 1 → 0 sur les deux voies |
| Porte inférieure droite du congélateur, même séquence | 71,823360 s | 391 | 0 constant sur les deux voies |

Le bit est commun aux deux portes supérieures : il ne permet pas de savoir
laquelle est ouverte. Il pourrait aussi porter un état associé à l'éclairage,
qui n'a pas été isolé de l'ouverture. L'essai négatif du congélateur ne prouve
pas l'absence de sonde de porte ni d'un autre message de cette famille.

Les premières trames porte ouverte apparaissent sur D-TX à 15,383 s (droite)
et 18,174 s (gauche), puis sur D-RX à 16,062 s et 18,586 s. Les retours fermés
apparaissent sur D-TX à 48,157 s et 68,803 s, puis sur D-RX à 49,149 s et
69,694 s. Ce sont des débuts de trames contenant l'état, pas les temps précis
du contact physique ; une trame dure environ 360–370 ms.

Sur D-RX, l'octet 12 vaut brièvement 02 sur la première trame ouverte dans
chaque essai supérieur. Son rôle reste inconnu et n'est pas exposé par le profil.

### Auto Set

Le propriétaire rapporte des consignes −18 °C et +5 °C avant, pendant et après
la désactivation d'Auto Set. Le panneau a dû être déverrouillé pour agir.
La capture contient 980 trames structurelles, toutes avec SUM8 correcte.

Sur D-TX, le bit 1 de l'octet 8 est actif au départ, désactivé à 82,944 s, puis
réactivé à 163,234 s. Sur D-RX, les mêmes changements arrivent à 82,069 s et
162,499 s, avant leur observation sur D-TX. Cela corrobore un état de sélection
d'Auto Set transmis dans les deux sens ; l'algorithme de régulation n'est pas
déduit de ce seul bit.

L'octet 1 passe temporairement de 00 à 02 pendant environ 1,8 s lors des deux
actions. Il est compatible avec une notification de changement, sans que ce rôle
soit démontré. Il n'est pas utilisé pour générer une commande.

## Candidat Lock et champs inconnus

Sur D-RX, le bit 0 de l'octet 8 est normalement à 1. Dans l'essai Auto Set,
il passe à 0 au déverrouillage et revient à 1 environ 30 s plus tard sans nouveau
changement d'Auto Set. Il redescend au déverrouillage suivant, puis la capture
finale le retrouve à 1 avec le verrou affiché selon le propriétaire.
Ce bit est donc **candidat pour le verrouillage du panneau**, mais reste hors
du profil : l'essai Lock précédent n'avait pas donné de période déverrouillée
claire et il faut encore répéter une séquence dédiée.

Au stade de ces essais de portes/modes, les octets 3, 4 et 5 restaient à
06, 0C et 23. Les essais de consigne ultérieurs ont identifié 3 et 4 ; l'octet 5
et les températures mesurées restent inconnus. Aucun offset du F&P n'est importé.
Compresseur, ventilateurs, dégivrage, erreurs et compteurs restent non mappés.

## Utiliser le décodage sur PC

```powershell
haier-capture analyze-pulses captures/logic-door-right-20261204T195337Z/digital.csv --profile hcr3818enpt-cn3 --output build/door-report.md --frames-csv build/door-frames.csv
```

Le Markdown/JSON contient la chronologie des champs. Le CSV optionnel exporte
chaque trame avec ses 20 octets, sa validité et les champs décodés. Les champs
de profil ne sont jamais produits pour les fragments, les trames 5A ou une SUM8
incorrecte. Sans `--profile`, le décodeur reste générique.

Le JSON indique aussi corrections de glitches et violations de timing. Aucun
rapport ne remplace le CSV ou le fichier natif `.sal`, conservés sans modification.
Les heures de confirmations utilisateur sont des annotations à latence inconnue.

## Preuves conservées et état final

Sources nouvelles :

- `captures/logic-door-right-20261204T195337Z/`
- `captures/logic-door-left-20261204T195554Z/`
- `captures/logic-freezer-right-20261204T195824Z/`
- `captures/logic-autoset-20261204T200257Z/`

Chaque répertoire contient le manifeste, `capture.sal` et `digital.csv`.
Les SHA256, effectifs et chronologies sont regroupés dans
`build/cn3-field-experiments.json`. Les fichiers `build/cn3-profile-*.md`,
`.json` et `.frames.csv` sont les rapports/exportations associés.

À la fin, le propriétaire a confirmé : toutes portes fermées, Lock et Auto Set
actifs, consignes −18/+5. La capture de contrôle
`captures/logic-direct-20261204T200911Z/` retrouve les messages de départ et
26 trames à SUM8 correcte. Aucune commande n'a été envoyée sur CN3.

Les 80 tests Python couvrent le décodage, les gardes de profil, les masques,
les transitions d'état, les mauvaises sommes conservées et la protection des
fichiers sources. Le pilotage manuel de Logic a aussi été vérifié sur ces essais.
