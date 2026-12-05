> Note historique du reverse engineering. Pour utiliser le composant, suivre le [README actuel](../../README.md). Les chemins de travail anciens sont conserves comme contexte.

# CN10 T-TX / T-RX — premières captures

Le propriétaire a confirmé CH0 sur T-TX, CH1 sur T-RX, GND sur la masse de la
carte, sans sortie FTDI/ESP sur CN10. Les captures sont effectuées avec le même
analyseur physique piloté par Logic 2. Les données CN3 restent conservées et
aucun mapping n'est appliqué automatiquement à ce nouveau connecteur.

| Essai | Fréquence demandée | Durée CSV | Observation |
|---|---:|---:|---|
| Première écoute | 12 Méch/s | 10,073429 s | Aucun front, les deux voies à 0 |
| Écoute prolongée | 12 Méch/s | 60,123136 s | Un front 0→1 sur les deux voies à 170,667 µs, puis 1 constant |
| Contre-mesure | 2 Méch/s | 5,099520 s | Aucun front, les deux voies à 1 |

Le front unique au début de la deuxième acquisition peut être un transitoire
de démarrage de mesure, sans preuve suffisante pour lui attribuer cette cause.
Il ne permet aucun décodage de trame. Aucun format UART ou par impulsions n'est
identifié. Les niveaux logiques indiqués ne sont pas des mesures de tension.

Le propriétaire a indiqué 5 V, puis précisé ne pas pouvoir vérifier les tensions
T-TX/GND et T-RX/GND à ce moment. La distinction entre alimentation du connecteur
et signaux reste donc à clarifier. L'isolation et les amplitudes instantanées
ne sont pas qualifiées par ces captures.

Ce résultat ne prouve pas une interface désactivée. Les essais n'incluent pas
un démarrage identifié du réfrigérateur ; une activité au boot ou sous une autre
condition reste possible. Des signaux analogiques sous le seuil du Logic ne
sont pas exclus. Une vérification ultérieure du trajet des sondes, de la masse
et des tensions par signal est nécessaire avant une conclusion sur l'interface.

Fichiers locaux :

- `captures/logic-cn10-20261204T204706Z/`
- `captures/logic-cn10-long-20261204T204903Z/`
- La contre-mesure est référencée dans `build/cn10-check-active.json`.
- `build/cn10-observations.json` : compteurs, instants de fronts et SHA256.
- `build/cn10-report.md` : bilan des trois essais.

Chaque répertoire conserve le natif `.sal`, le CSV original et le manifeste
étiqueté CN10. Aucune commande ni trame d'initialisation n'a été envoyée.
