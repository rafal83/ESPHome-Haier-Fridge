> Note historique du reverse engineering. Pour utiliser le composant, suivre le [README actuel](../../README.md). Les chemins de travail anciens sont conserves comme contexte.

# Analyse ultérieure des trames inconnues

Le firmware conserve tous les octets des blocs de 20 octets, même de type inconnu
ou de mauvais checksum. La version 0.8.0 ajoute les fronts avant filtrage et
décodage, pour étudier aussi les fragments, les autres longueurs ou un autre
codage. Leurs timestamps proviennent de l'ISR GPIO, avec sa latence et ses limites.

## Collecter

1. Démarrer le collecteur PC avant d'activer la capture brute :

   ```powershell
   .\.venv\Scripts\haier-capture.exe collect haier-cn9-s3.local captures\cn3-investigation.jsonl --duration 3600
   ```

2. Dans Home Assistant, activer **Capture impulsions brutes CN3**. Cet interrupteur
   revient à l'arrêt au redémarrage. Le décodage des entités reste actif.
3. Renseigner **Marqueur capture CN3**, par exemple `thermometre_frigo_4.2C`,
   `porte_ouverte` ou `porte_refermee`. L'action native ESPHome
   `capture_marker(label)` est également disponible.
4. Désactiver l'interrupteur à la fin. La tâche RX transmet ses blocs partiels
   quand elle traite l'arrêt. Attendre une seconde avant d'arrêter le collecteur.
   Les statistiques TCP donnent toutes les cinq secondes les états demandé et
   appliqué de la capture.

Les marqueurs sont datés à leur traitement sur l'ESP, avec une latence par rapport
à l'événement physique. Labels bornés à 128 octets UTF-8, file de 32 marqueurs et
compteur d'écrasements. Ces actions ne transmettent rien au réfrigérateur.

## Comparer les messages

```powershell
.\.venv\Scripts\haier-capture.exe analyze captures\cn3-investigation.jsonl --focus CN3 --prefix 1 --window-seconds 60 --output build\cn3-investigation.md
```

Le rapport regroupe les messages par voie, génération, en-tête et longueur :
constantes, octets variables, masques de bits, candidats compteurs/températures,
checksums et différences avant/après les marqueurs. `--prefix 1` évite de séparer
les trames AA uniquement parce que l'octet suivant a varié. Le JSONL conserve
toutes les occurrences. Les candidats n'activent aucun nouveau mapping HA.

## Examiner les timings et les autres longueurs

```powershell
.\.venv\Scripts\haier-capture.exe export-cn3-edges captures\cn3-investigation.jsonl build\cn3-edge-parts
```

Le répertoire de sortie doit être nouveau. Chaque CSV contient une seule voie
pendant une période continue. L'autre colonne est une voie factice à zéro pour
rester compatible avec le lecteur CSV. Le temps zéro correspond au premier
échantillon ; le niveau avant celui-ci est inconnu. Le manifeste conserve la voie,
la session, les temps absolus en microsecondes, la génération et les coupures.

Les fichiers sont séparés après réactivation, perte ISR connue, indices de fronts
manquants ou retour en arrière du temps. L'exporteur ne joint pas les pertes et
ne filtre ni glitches, ni niveaux répétés, ni timestamps identiques.

Pour examiner une partie avec l'hypothèse actuelle :

```powershell
.\.venv\Scripts\haier-capture.exe analyze-pulses build\cn3-edge-parts\part-0000-ch0.csv --output build\cn3-part-report.md --frames-csv build\cn3-part-frames.csv
```

Sans `--profile`, ce décodage n'attribue aucune signification métier et conserve
fragments et erreurs. La fonction Python `decode_runs(runs, data_bits=144)` teste
par exemple 18 octets au lieu de 20. Pour un autre codage, les CSV restent
disponibles pour un autre décodeur. `haier-capture replay` accepte le JSONL brut.

## Conservation

Les capacités ci-dessous sont celles du profil `standard`, conservé pour le S3.
Le profil `compact`, utilisé par défaut sur les autres exemples, réduit les files
à 256 fronts, 16 trames et 8 blocs bruts, les historiques à 64 trames et 32 blocs
bruts, et l'archive à 8 trames par voie. Voir le
[guide des variantes](cn3-esp32-variants.md). Les règles de capture restent identiques.

Blocs de 32 événements par voie, ou bloc partiel après 100 ms sans nouvel
événement de cette voie. Chaque bloc porte timestamps, niveaux, indices de
fronts, génération et pertes ISR. File brute de 32 blocs ; historique RAM partagé
de 128 blocs, au plus 4096 événements en plus des autres files. Sa durée dépend
du trafic et peut être de quelques secondes sur CN3. Les blocs décodés gardent
leur propre historique de 512 trames et leur archive initiale par voie.

Les statistiques distinguent les pertes de files, d'historiques et de marqueurs.
**CN3 pertes capture brute** additionne les pertes de file et d'historique bruts.
Un client TCP lent ou absent ne bloque pas la réception. Les flux sont servis
en alternance. Désactiver la capture brute fige ce qui reste dans son historique ;
un client peut ensuite le récupérer, sans récupérer ce qui a déjà été écrasé.

Il n'y a pas d'écriture de ces captures en flash : le redémarrage les efface.
L'archivage durable et les captures longues nécessitent le collecteur PC actif.
Le TCP n'acquitte pas la persistance du fichier PC ; conserver le JSONL original
et surveiller les statistiques. Ce mode ne remplace pas un analyseur matériel rapide.
