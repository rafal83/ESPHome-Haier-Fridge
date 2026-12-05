# Capturer pour analyser plus tard

Le décodage HA n'empêche pas de conserver les messages inconnus. Le firmware
exporte tous les blocs de 20 octets, même de type inconnu ou de mauvais checksum.
Le mode brut ajoute les fronts avant filtrage : il permet aussi de réexaminer
fragments, autres longueurs et autres codages.

## Enregistrer sur PC

Installer l'outil facultatif depuis la racine du dépôt :

```sh
python -m pip install .
haier-capture collect haier-cn3-c3.local .local/captures/session.jsonl
```

Adapter le nom du nœud. La connexion TCP locale utilise le port 6638, en clair,
et ne transmet aucune commande au réfrigérateur. L'API HA reste chiffrée.

1. Démarrer le collecteur PC.
2. Activer **Capture impulsions brutes CN3** dans Home Assistant si les timings
   bruts sont nécessaires.
3. Renseigner **Marqueur capture CN3** lors d'un événement : changement de
   consigne, porte ouverte, température lue sur un thermomètre externe, etc.
4. Arrêter la capture brute, attendre une seconde, puis arrêter le collecteur.

Le marqueur est daté à son traitement sur l'ESP, avec une latence par rapport
à l'événement physique. Les statistiques distinguent l'état demandé et l'état
appliqué de la capture. L'interrupteur revient à l'arrêt au redémarrage.

## Lire le rapport

```sh
haier-capture analyze .local/captures/session.jsonl --focus CN3 --prefix 1 --window-seconds 60 --output .local/report.md
```

Le rapport Markdown et son JSON associé présentent les groupes de messages,
répétitions, octets constants/variables, bitfields, candidats de température ou
de compteur, checksums et différences avant/après les marqueurs. Ces candidats
ne créent pas automatiquement de nouvelles entités HA.

## Réexaminer les fronts

```sh
haier-capture export-cn3-edges .local/captures/session.jsonl .local/edge-parts
haier-capture analyze-pulses .local/edge-parts/part-0000-ch0.csv --output .local/pulses.md
```

Le répertoire de sortie doit être nouveau. Les CSV sont séparés par voie et
par intervalle continu : aucune jonction n'est inventée après perte, pause de
capture ou retour en arrière du temps. Le manifeste conserve les temps absolus.
L'autre colonne de chaque CSV est une voie factice constante à zéro.

Les niveaux répétés et glitches restent présents dans l'export. Le décodeur PC
peut appliquer ses propres règles ; `decode_runs(runs, data_bits=144)` permet
par exemple de tester 18 octets au lieu de 20. Le JSONL peut aussi être rejoué
avec `haier-capture replay`, sans réfrigérateur.

## Ce qui est conservé

Le S3 ou C3 conserve un historique **borné en RAM**, selon le profil choisi.
Arrêter la capture brute fige ce qui reste dans son historique ; les données
déjà écrasées ne sont pas récupérées. Le redémarrage efface ces captures.
Les acquisitions longues et la sauvegarde durable nécessitent le collecteur PC.

Les pertes des files, historiques et marqueurs sont comptées. Le réseau ne bloque
pas la tâche RX, mais cela ne garantit pas zéro perte dans toutes les conditions.
Les timestamps viennent d'une ISR GPIO et restent soumis à sa latence ; ce mode
ne remplace pas un analyseur matériel rapide.
