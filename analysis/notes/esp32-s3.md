> Note historique du reverse engineering. Pour utiliser le composant, suivre le [README actuel](../../README.md). Les chemins de travail anciens sont conserves comme contexte.

# Utilisation d'un ESP32-S3

Le composant accepte ESP32 classique et **ESP32-S3**, avec ESP-IDF. Le S3 dispose
également de trois UART matériels ; aucun UART logiciel n'est ajouté. Les profils
WROOM-32 restent disponibles et conservent leurs broches initiales.

L'image de brochage fournie ressemble à une carte de type ESP32-S3-DevKitC-1.
Elle ne permet pas de confirmer le fabricant, la révision du PCB, ni le suffixe
mémoire du module réellement acheté. Le profil utilise donc une disposition
flash conservatrice de **4 Mo**, sans activer de PSRAM. Cette disposition peut
utiliser les premiers 4 Mo d'une flash plus grande, avec un mode de flash adapté
au module. Adapter flash et
PSRAM seulement après lecture du marquage réel (par exemple N8R8 ou N16R8).

## Broches proposées après adaptation électrique

| Voie | UART matériel | GPIO S3 | Profil CN9/CN3/CN4 | Profil CN9 duplex |
|---|---|---|---|---|
| A | UART1 RX | GPIO4 | CN9 W-TX | CN9 W-TX |
| B | UART2 RX | GPIO5 | CN3 D-TX | CN9 W-RX |
| C | UART0 RX | GPIO6 | CN4 BUS | CN3 D-TX témoin |

Les noms sont les repères de la carte Haier, pas une direction électrique
validée. Chaque fil doit passer par l'interface d'adaptation et d'isolation
qualifiée décrite dans [hardware.md](hardware.md). Ne pas relier directement les
signaux du réfrigérateur aux GPIO sur la base de cette table.

La matrice GPIO permet de router les UART sur ces broches, indépendamment des
étiquettes U0RXD/U1RXD du diagramme. Les profils réservent :

- GPIO19/20 pour l'USB natif ; GPIO43/44 pour l'interface de programmation UART0 ;
- GPIO26..37 pour les usages mémoire possibles suivant le module, notamment
  GPIO35..37 sur certaines variantes octales ;
- les broches de strapping GPIO0/3/45/46 et les positions possibles de LED RGB
  GPIO38/48. Aucun périphérique LED n'est configuré.

Les broches GPIO32/33/34 du profil WROOM-32 ne doivent donc pas être recopiées
dans une configuration S3. Le validateur applique une liste distincte par cible.
Ne pas raccorder les broches TX/RX de programmation à la carte Haier.

## Profils prêts à compiler

Pour la campagne CN3 actuelle, utiliser
`haier-cn3-s3-n16r8.yaml` (fichier local conserve) :
GPIO4 = CN3 D-TX, GPIO5 = CN3 D-RX, via une adaptation électrique non inverseuse.
Ce nouveau profil emploie le composant `haier_cn3` de réception par impulsions,
indépendant des UART. Il expose uniquement les champs validés. Voir le
[guide du firmware CN3](cn3-firmware.md). Les profils UART suivants sont conservés.

- `examples/diagnostic-s3.yaml` : deux voies, GPIO4/5.
- `examples/diagnostic-cn9-s3.yaml` : trois voies, CN9/CN3/CN4.
- `examples/diagnostic-cn9-duplex-s3.yaml` : les deux fils CN9 et un témoin CN3.
- `examples/diagnostic-cn9-s3-n16r8.yaml` : profil de l'unité identifiée sur COM4,
  flash 16 Mo quad, **CN9 duplex prioritaire** : A W-TX, B W-RX, C témoin CN3 D-TX.
  PSRAM 8 Mo détectée mais non utilisée par la capture.
- `examples/diagnostic-cn9-s3-n16r8-witnesses.yaml` : variante CN9 W-TX / CN3 D-TX /
  CN4 BUS, correspondant à la répartition du premier flash sur COM4.

```powershell
esphome compile examples/diagnostic-cn9-s3-n16r8.yaml
```

Les profils héritent de la configuration existante : API native, TCP, marqueurs,
réglages à chaud, scan et archive initiale. La console IDF série est désactivée
avec trois voies, et le logger est explicitement sélectionné sur UART0 avec
`baud_rate: 0`, pour éviter que le choix USB automatique d'ESPHome ne remplace
cette configuration. Il n'y a pas de console USB de logs activée dans ces profils ;
les logs passent par l'API. Les broches USB restent libres pour l'usage de la
carte, notamment le flash sur banc selon son interface et son mode bootloader.

Les prises secteur/USB restent soumises aux règles d'isolation : l'USB natif
n'ajoute aucune isolation galvanique. Alimenter et préparer l'ESP avant le
réfrigérateur pour conserver les premiers octets. Trois UART restent trois fils
simultanés, pas trois liaisons duplex complètes.

## Adaptations dans le composant

Le driver reste ESP-IDF avec trois tâches RX. Les tâches utilisent le cœur 1 sur
les cibles à deux cœurs et le cœur 0 dans une configuration FreeRTOS unicœur.
Le timeout matériel est compensé différemment : l'ESP32 classique APB quantifie
le compteur par huit bits, le S3 compte les bits individuellement. Les tests
couvrent les deux calculs ; cette compensation reste une estimation de temps
UART, pas un horodatage électrique des fronts.

L'émulation reste désactivée et sans trame autorisée. Le changement de processeur
ne valide ni CN9, ni un protocole, ni les niveaux et l'isolation du réfrigérateur.

Sources primaires :
[UART ESP32-S3](https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/api-reference/peripherals/uart.html),
[DevKitC-1 et réservations mémoire](https://documentation.espressif.com/esp-dev-kits/en/latest/esp32s3/esp32-s3-devkitc-1/user_guide_v1.1.html),
[UART LL S3 ESP-IDF 5.5.6](https://github.com/espressif/esp-idf/blob/v5.5.6/components/hal/esp32s3/include/hal/uart_ll.h).
