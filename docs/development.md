# Développement

## Tests locaux

```sh
python -m pip install '.[serial]' pytest esphome==2026.11.2
python -m pytest -q -p no:cacheprovider --basetemp=.local/pytest
```

Sous Windows, avec Visual Studio C++ Build Tools ou g++ :

```powershell
.\scripts\test-host.ps1
```

Sous Linux :

```sh
mkdir -p .local/work
g++ -std=c++17 -Wall -Wextra -Werror -I. tests/test_protocol.cpp -o .local/work/parser_tests
.local/work/parser_tests
```

Le parser C++ testé sur PC est le même que celui du firmware. Les tests couvrent
timings, resynchronisation, checksums, glitches, blocs bruts, pertes et export.
Les tests Python utilisent des données synthétiques ; aucune capture privée
n'est nécessaire dans le dépôt.

## Compiler un exemple

```sh
python scripts/prepare_example.py
esphome compile examples/esp32-c3.yaml
```

La CI sépare les tests logiciels des builds ESPHome. Elle compile les cinq
exemples principaux et deux profils représentatifs du diagnostic UART avancé.
Un build réussi ne valide pas les niveaux électriques, les IRQ réelles ni la
tenue du système sous trafic Wi-Fi : ces essais se font sur le matériel.

## Fichiers à publier

Le composant principal est autonome dans `components/haier_cn3/`. Les exemples
n'exigent pas l'installation de l'outil Python de capture. Les clés locales,
captures, binaires et téléchargements ne doivent pas être ajoutés au dépôt.
Ils sont exclus par `.gitignore`, notamment `.local/` et tous les `secrets.yaml`.

Les anciens diagnostics et notes sont documentés dans [analysis/](../analysis/README.md).
Conserver la licence MIT et [les notices tierces](../THIRD_PARTY_NOTICES.md).
