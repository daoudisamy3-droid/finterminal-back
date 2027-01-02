# R153 (P22-4) — FAOSTAT, l'offre physique : ce que coûte un panel

Script rejouable : `python -m scripts.measure_p22_faostat` (`--fetch` télécharge
l'archive une fois dans `mesures/faostat/`, gitignoré ; `--freeze` écrit
`docs/phase0/p22-faostat-panel.json`). Tests : `tests/test_measure_p22_faostat.py`.

## Le fichier, relu le 2027-01-02

| | R108 (2026-11) | aujourd'hui |
|---|---|---|
| archive | 33 921 825 octets | **34 547 548** (publiée le 2026-12-31) |
| fichier décompressé | 545 005 770 | **555 015 761** |
| lignes | 4 209 110 | **4 288 090** |
| dernière année | 2024 | **2025** (65 années, 1961-2025) |
| SHA-256 de l'archive | — | `063a73195644a9dcbe4cfe72e9a9d66306eb0dc016bcb8628169622e589fa0d1` |

L'URL : `https://bulks-faostat.fao.org/production/Production_Crops_Livestock_E_All_Data_(Normalized).zip`.
Le jeu grossit de 80 000 lignes en deux mois et **avance d'une année** : la « limite
de deux ans de retard » de R108 n'est plus vraie, la dernière année est 2025.

## La règle du panel (écrite avant la mesure)

Les huit cultures qui ont un badge dans Matières premières, sous leur nom FAOSTAT
de culture brute : `Rice`, `Wheat`, `Maize (corn)`, `Soya beans`, `Coffee, green`,
`Cocoa beans`, `Sugar cane`, `Oil palm fruit`. Élément `Production`, en tonnes. Les
dix premiers pays producteurs sur la dernière année du fichier, plus `World`
(code 5000), toutes les années. Critères C1 à C4 et verdicts dans l'en-tête du
script.

## Ce que la mesure a trouvé — et qui n'aurait rien cassé

1. **La règle littérale comptait la Chine deux fois.** Le code 351 (`China`) est la
   SOMME de la Chine continentale (41), de Hong Kong (96), de Macao (128) et de
   Taïwan (214), exacte à la tonne près (blé 2025 : 140 072 000 = 140 070 000
   + 2 000 ; riz 2025 : 210 606 884 = somme des quatre). Le top dix du blé, du
   riz, du maïs, du soja et du sucre contenait donc neuf pays distincts, et le
   dixième (Ukraine pour le blé, Pakistan pour le riz, Indonésie pour le maïs…)
   manquait. La règle est corrigée **et la correction écrite dans le script** ;
   C5 la garde (aucune zone du panel n'est un composite, dix pays distincts).
   La première sortie, avec la règle littérale, est gardée hors dépôt.
2. **Une valeur officielle qui n'a pas l'air vraie : le café de la République
   centrafricaine.** 9 990 t en 2017, 89 979 t en 2018, **289 283 t en 2020**
   (drapeau `A`, « officiel »), 309 999 t en 2025 (drapeau `I`, imputé) : dixième
   producteur mondial, devant le Mexique (196 890 t). La source le publie ainsi ;
   on ne le corrige pas et on ne le retire pas. Conséquence pour le lot qui
   servira : **le drapeau de chaque valeur voyage avec elle**, et le classement
   n'est jamais présenté comme un constat au-delà de ce que la source dit.
3. **2025 est une année provisoire.** Sur le panel, 244 valeurs imputées (`I`) en
   2025 contre 162 en 2024, et 115 estimées (`E`) contre 111. Le maïs mondial passe
   de 1,229 à **1,339 milliard de tonnes** (+9 %) d'une année sur l'autre : un
   saut que la source révisera probablement. Même consigne : date et drapeau.
4. **1 425 valeurs vides** sur les huit cultures (drapeau `M`, sans valeur) :
   comptées, jamais servies, jamais remplacées par un zéro.

## Les mesures

| | |
|---|---|
| lecture en flux de l'archive entière | **17,2 s** pour 4 288 090 lignes, sans jamais charger le fichier |
| lignes du panel | **5 533** (de 653 à 715 points par culture) |
| panel entier, JSON compact **avec** drapeaux | **118 936 octets** |
| panel entier, JSON compact sans drapeau | 96 298 octets |
| une culture seule, avec drapeaux | de 13 802 (café) à 16 158 octets (sucre) |
| plafond MCP | 204 800 octets |

Les cinq critères tiennent. **Verdict : « servable en table »** : le panel entier
tient à 58 % du plafond, une culture seule à 8 % ; la lecture de l'archive prend
17 s, loin du seuil de 300 s fixé d'avance.

## Ce que le verdict ne dit pas

- Il ne dit pas que **le jeu entier** se sert : 4,3 millions de lignes restent
  hors de la base, comme prévu (le volume de R119-3 est réservé à l'entrepôt de
  prix). Seules 5 533 lignes entrent, soit 0,13 % du fichier.
- Le panel est celui des huit badges : ajouter une culture est une ligne de la
  règle, pas une nouvelle mesure, tant que le panel reste sous 200 Ko (il en
  tiendrait cinq de plus à volume égal).
- Le classement est celui de 2025, année provisoire : il change quand la source
  révise. Le lot qui sert doit dater le classement et recalculer à chaque
  rafraîchissement.
- Ni jeu stocké, ni route, ni outil MCP ce jour : aucune modification de `app/`.

## Ce qui suit (R154)

La table `faostat_production` (zone, culture, année, tonnes, drapeau), son job
de rafraîchissement (la cadence de la source reste à mesurer : le fichier a changé entre novembre et le 2026-12-31, un passage
hebdomadaire est un départ), son seuil d'âge dans `/health` et son `cron-watchdog` (les
trois ou rien, règle 3 de la doctrine), l'outil MCP en lecture. `CREATE TABLE`
neuve, pas de `ALTER` : `create_all` la crée.

## R154 : la cadence, mesurée le 2027-01-02, et ce qu'elle a tranché

- **Un `HEAD` sur l'archive rend de quoi savoir si elle a changé** :
  `ETag: "94d1f4a71a89953c8b4ecead42eed584-5"`, `Last-Modified: Thu, 31 Dec 2026
  10:26:17 GMT`, `Content-Length: 34547548` (S3 derrière CloudFront).
- **Le catalogue de la FAO** (`https://bulks-faostat.fao.org/production/datasets_E.json`,
  108 513 octets) date le jeu `QCL` : `DateUpdate` 2026-12-31, `FileRows` 4 288 090,
  ce que la lecture confirme. Il ne garde que la dernière date : l'historique des
  publications ne se mesure pas d'un coup. Ce qu'on en sait : novembre 2026 (R108,
  33,9 Mo, 2024 en dernière année), puis le 2026-12-31 (34,5 Mo, 2025).
- **Décision** : ni job propre, ni passage hebdomadaire, mais une **quatrième étape
  du job quotidien `bis`** qui fait un `HEAD` par jour et ne télécharge les 34,5 Mo
  que si l'`ETag` a changé. Le prix d'un jour sans changement est une requête
  sans corps ; une republication est vue le lendemain, pas la semaine suivante.
  Aucun service Railway neuf.
- **Le service rend exactement le panel gelé** : sur l'archive du 2026-12-31,
  `parse_archive` rend les 5 533 lignes de `p22-faostat-panel.json`, zones, années,
  valeurs et drapeaux identiques (`tests/test_faostat_production.py`, sur un
  extrait réel de 147 Ko écrit par `python -m scripts.build_faostat_fixture`) ;
  lecture en flux de l'archive entière en 24 s sur le poste.
