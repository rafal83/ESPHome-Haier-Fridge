# Référence Fisher & Paykel / Haier

L'analyse documentaire, les hypothèses de comparaison et les champs du profil
Fisher & Paykel sont fondés sur :

- Projet : https://github.com/nickthelomas/esphome-fisher-paykel-fridge
- Révision étudiée : `0bd8abc2b6b4ff6dcead77b0cfeea65b5327e6f8`
- Fichiers étudiés : `README.md`, `fridge-bridge.yaml`, `docs/board-layout.md`, `LICENSE`.
- Licence MIT ; attribution conservée ci-dessous pour les connaissances et
  éventuelles portions dérivées. Le firmware de diagnostic est une nouvelle
  implémentation ; le YAML complet de référence n'est pas redistribué.

```text
MIT License

Copyright (c) 2026 Spanner & Byte

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

Les dépendances ESPHome et ESP-IDF conservent leurs licences respectives.
Les photographies locales ne sont pas incluses dans l'octroi de licence du code.

## Transport Wi-Fi Haier

Le comparateur passif FF-FF, les deux candidats de requête de version
expérimentale sur PC et la documentation se fondent sur les conventions
de paveldn/HaierProtocol, révision d3334a1be24da142dd7fb68c6d2abfd628bfaded.
Sources : doc/protocol_reference.rst, src/transport/haier_frame.cpp,
src/protocol/haier_frame_types.h. Nouvelle implémentation sans lien de dépendance
ni import de son émetteur. Attribution et licence conservées :

```text
MIT License

Copyright (c) 2022 Pavlo Dudnytskyi

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
