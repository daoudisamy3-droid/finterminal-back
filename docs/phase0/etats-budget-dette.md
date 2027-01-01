# R149 / P25-0 — budgets, dette, réserves et ressources des États : quelles sources gratuites répondent, et sur combien de pays

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
la décision. Spécification : S23 (`docs/parallele/specs.md`), lot P25.

**Critères écrits AVANT toute lecture réseau.** Le premier commit de la branche
`lot/r149-etats-budget-dette` les fige ; ce qui suit « Résultat » est écrit
après, et tout écart entre l'annonce et le fait est déclaré là plutôt que
corrigé ici.

## Ce qui est déjà tranché, et ce que ce lot n'a pas à refaire

- **L'accès et le contrat de champ des producteurs** sont mesurés :
  `docs/parallele/sources-pays.md` (douze sources notées) et
  `docs/phase0/contrat-sources-pays.md` (R113 : FMI en XML SDMX 2.1 seulement,
  JSON en 500 ; Banque mondiale en JSON trivial ; un `200` vide au FMI). Ce lot
  réutilise ces contrats, il ne les remesure pas.
- **Ce que le MCP sert déjà** ne couvre AUCUNE famille de P25 : relu le
  2027-01-01, `macro_world_bank_country` refuse `GC.DOD.TOTL.GD.ZS` en 422
  (« 109 pays sur 217, 13 seulement pour 2025, ni FRA ni JPN ni SAU ; relève
  du FMI WEO (lot P25) ») ; `macro_bis_credit` ne sert que le crédit au
  secteur **privé** ; `macro_us_treasury_fiscal` ne sert que les États-Unis.
  Ces trois outils restent le témoin, pas la source du lot.

## Le panel, fixé par une règle

**Les 40 premières économies** : les 40 pays (agrégats exclus, par le champ
`region.id` de la liste des pays de la Banque mondiale) au PIB en dollars
courants (`NY.GDP.MKTP.CD`) le plus élevé sur la dernière année où au moins
150 pays sont remplis. Le panel est écrit dans le gel ; il n'est pas choisi à
la main.

## Les familles, et la grandeur lue pour chacune

| famille | grandeurs lues | source candidate |
|---|---|---|
| F1 budget et dette (FMI) | recettes, dépenses, solde total, solde primaire, dette brute, dette nette, en % du PIB | FMI WEO (`api.imf.org`) |
| F2 dépenses par fonction | dépenses des administrations par fonction (COFOG) | FMI GFS, sinon non mesuré |
| F3 dette historique | dette brute en % du PIB, plus ancien point | FMI, base historique de la dette publique |
| F4 dette détaillée | dette de l'administration centrale, dette extérieure, charge d'intérêts | Banque mondiale (WDI, IDS) ; BRI si un flux de dette publique est servi en fichier complet |
| F5 réserves et or | réserves totales, réserves hors or (donc l'or en valeur par différence), mois d'importations couverts, or en volume | Banque mondiale ; FMI (réserves internationales) pour le volume d'or |
| F6 ressources et eau | rentes des ressources en % du PIB, eau douce renouvelable par habitant, stress hydrique, terres arables ; réserves prouvées de pétrole, gaz, charbon | Banque mondiale ; pour les réserves prouvées, une source publiée en fichier libre si elle existe, sinon nommée |

## Critères, et ce qui compte comme échec

- **C1 — joignable gratuitement, sans compte ni carte.** Une source qui exige
  une clé, un jeton ou un compte est **nommée** avec ce qu'elle exige, et
  comptée « non joignable sans compte » ; aucun compte n'est créé.
- **C2 — jugé sur des VALEURS, jamais sur un `200`** (leçon R113 : un `200` à
  3 273 octets sans observation). On compte les observations non nulles ; une
  ligne `value: null` de la Banque mondiale ne compte pas.
- **C3 — couverture récente** : par grandeur, le nombre de pays du panel qui
  ont une valeur observée pour une année **de 2023 à 2026**. Les années au-delà
  de 2026 (prévisions du WEO) ne comptent pas. Si la source ne distingue pas
  l'estimation de l'observation sur ces années, c'est écrit.
- **C4 — profondeur** : par grandeur, la plus ancienne année servie sur le
  panel, et l'année de début médiane.
- **C5 — format** : le type servi et la forme (XML SDMX, JSON, fichier).
- **Classement par grandeur, fixé d'avance** : **utilisable** à 30 pays sur 40
  ou plus ; **partielle** de 15 à 29 ; **insuffisante** sous 15 ;
  **non joignable** si C1 ou C2 échoue.
- **C6 — une grandeur publiée par deux producteurs** (dette brute FMI contre
  dette de l'administration centrale Banque mondiale) : l'écart est relevé sur
  les pays communs, pas tranché (S23 : « jamais deux conventions mélangées »).

## Ce que ce lot ne fait PAS, et les règles qui s'imposent à lui

- **Rien dans `app/`**, aucune donnée servie, aucun cron.
- **Aucune aspiration en masse** : le FMI l'interdit. **Une requête par
  grandeur**, le panel entier dans la clé (`USA+CHN+…`), jamais une requête
  par pays. Un fichier complet se télécharge avec un **plafond de 50 Mo** écrit
  d'avance ; au-delà, la lecture s'arrête et c'est dit.
- **Aucune clé, aucun service payant, aucun contournement** d'un refus.
- **Aucune note de pays, aucun verdict** de solvabilité : des couvertures et
  des dates.
- La découpe en R149-1, R149-2… s'écrit à partir du résultat, pas avant.

## Résultat

**Lu le 2027-01-01 vers 11:30 UTC, depuis le pilote local.** Gel :
`etats-budget-dette.json`, rejouable par
`python -m scripts.measure_p25_sources_etats` (environ deux minutes, 25
requêtes dont 5 au FMI, 18 à la Banque mondiale et deux fichiers complets).

**Panel** (règle, pas un choix) : PIB 2025 de la Banque mondiale, 217 pays
réels : États-Unis, Chine, Allemagne, Japon, Royaume-Uni, Inde, France,
Russie, Italie, Canada, Brésil, Espagne, Corée, Mexique, Australie, Turquie,
Indonésie, Pays-Bas, Arabie saoudite, Suisse, Pologne, Belgique, Argentine,
Irlande, Suède, Israël, Émirats, Singapour, Autriche, Thaïlande, Norvège,
Vietnam, Philippines, Malaisie, Danemark, Colombie, Bangladesh, Afrique du
Sud, Iran, Roumanie. **Taïwan n'y est pas** : la Banque mondiale ne le publie
pas, donc la règle ne peut pas le voir.

**Contrôles à valeur connue (C2)** : dette France 1980 au WEO **21,300088**
(attendu 21,300088, R113) ; PIB France 1960 à la Banque mondiale
**61 959 085 885,34** (attendu idem). Les deux producteurs répondent ce jour.

**C1 : toutes les sources lues sont gratuites et sans compte**, sauf une :
l'API de l'EIA (clé par e-mail, non créée). Aucun refus réseau sur ce poste.

### La couverture, grandeur par grandeur (C3, C4)

| famille | grandeur | source | pays récents /40 | classement | plus ancien | dernière (médiane) |
|---|---|---|---:|---|---|---|
| F1 | recettes, % PIB | FMI WEO | 40 | utilisable | 1980 | 2026 |
| F1 | dépenses, % PIB | FMI WEO | 40 | utilisable | 1980 | 2026 |
| F1 | solde total, % PIB | FMI WEO | 40 | utilisable | 1980 | 2026 |
| F1 | solde primaire, % PIB | FMI WEO | 39 (Singapour absent) | utilisable | 1980 | 2026 |
| F1 | dette brute, % PIB | FMI WEO | 40 | utilisable | 1980 | 2026 |
| F1 | dette nette, % PIB | FMI WEO | 29 | partielle | 1980 | 2026 |
| F2 | dépenses par fonction (10 fonctions) | FMI GFS COFOG | 27 | partielle | 1972 | 2024 |
| F3 | dette brute historique | FMI HPD | **0** | insuffisante | **1800** | **2015** |
| F3 | dette des administrations | FMI GDD | 33 | utilisable | 1950 | 2024 |
| F3 | dette de l'administration centrale | FMI GDD | 34 | utilisable | 1950 | 2024 |
| F4 | dette de l'administration centrale | BM WDI | 15 | partielle | 1970 | 2024 |
| F4 | charge d'intérêts, % des dépenses | BM WDI | 25 | partielle | 1972 | 2023 |
| F4 | dette extérieure (revenu faible et moyen) | BM IDS | 14 | insuffisante | 1970 | 2025 |
| F4 | dette brute des administrations | BM QPSD | 29 | partielle | 1995 | 2026 |
| F4 | détenue par des non-résidents | BM QPSD | 22 | partielle | 1995 | 2026 |
| F4 | en devises étrangères | BM QPSD | 20 | partielle | 1995 | 2026 |
| F4 | à court terme | BM QPSD | 28 | partielle | 1995 | 2026 |
| F4 | dette extérieure des administrations, USD | BM QEDS | 37 | utilisable | 1998 | 2026 |
| F4 | crédit aux administrations, valeur nominale | BRI | 33 | utilisable | 1947 | 2026 |
| F5 | or, volume | FMI IL | 37 | utilisable | 1950 | 2025 |
| F5 | or, valeur de marché | FMI IL | 37 | utilisable | 1950 | 2025 |
| F5 | réserves totales or compris | FMI IL | 39 | utilisable | 1950 | 2025 |
| F5 | réserves totales, hors or, mois d'importations | BM WDI | 39 chacune | utilisable | 1960 | 2025 |
| F6 | rentes des ressources, dont pétrole | BM WDI | **0** | insuffisante | 1970 | **2021** |
| F6 | eau renouvelable par habitant, stress hydrique | BM WDI | **0** | insuffisante | 1961 | **2022** |
| F6 | terres arables | BM WDI | 40 | utilisable | 1961 | 2024 |
| F6 | réserves de charbon | EIA | 40 **reconduites** | voir plus bas | 2008 | 2025 |
| F6 | réserves prouvées de pétrole et de gaz | — | **non joignable sans compte** | — | — | — |

Les pays manquants sont nommés par grandeur dans le gel (`pays_sans_valeur`,
`pays_valeur_ancienne`). Exemples : la dette nette du WEO manque pour la
Chine, l'Inde, la Russie, l'Argentine, les Émirats, Singapour, la Thaïlande,
le Vietnam, les Philippines, la Malaisie et le Bangladesh ; COFOG manque pour
l'Inde, le Mexique, l'Arabie saoudite, l'Argentine, le Vietnam, les
Philippines, la Malaisie, la Colombie et le Bangladesh, et s'arrête en 2010
pour la Corée, 2009 pour l'Iran.

### Ce que la mesure a trouvé, et qui ne se voyait pas

1. **Le WEO ne distingue pas l'observé de la prévision.** Ses séries portent
   sept attributs (`COUNTRY`, `INDICATOR`, `FREQUENCY`, `COUNTRY_UPDATE_DATE`,
   `OVERLAP`, `DECIMALS_DISPLAYED`, `SCALE`), aucun ne dit où commence
   l'estimation ; les 40 pays ont des années jusqu'en 2031. « Dernière année
   2026 » est donc une **estimation du FMI**, pas un chiffre publié par
   l'État. C'est écrit, pas résolu : un écran devra le dire.
   **Corrigé à R149-1 (2027-01-01)** : la frontière existe, mais sur le
   GROUPE (pays, grandeur) et non sur la série, que seule cette sonde lisait
   — `LATEST_ACTUAL_ANNUAL_DATA`, servi pour 228 couples sur 228
   (`etats-frontiere-estimation.md`).
2. **Un code pays vide dans la source 22 de la Banque mondiale** (dette
   extérieure trimestrielle) : `countryiso3code` est une chaîne vide sur
   chaque ligne, le code est dans `country.id`. Lue comme les autres sources,
   elle sortait à **0 pays sur 40**, alors qu'elle en couvre **37**. Corrigé
   dans la sonde, épinglé par un test.
3. **L'or du FMI est servi en onces malgré `SCALE=6`** : lire l'échelle comme
   des millions donnait 8 milliards de tonnes aux États-Unis. En onces :
   **8 133,5 t** (États-Unis), 3 350,3 t (Allemagne), 2 437,0 t (France),
   2 306,3 t (Chine), 323,1 t (Arabie saoudite) fin 2025.
4. **La concordance tonnes-valeur de S23 est construite, pas vérifiée** : le
   prix implicite (valeur / volume) vaut **3 189,33 DTS l'once pour les 34
   pays** qui servent les deux en 2025. Le FMI calcule la valeur à un seul
   cours ; le test de S23 devra comparer ce cours à un cours de l'or servi
   ailleurs, sinon il ne teste rien.
5. **Les réserves de charbon de l'EIA sont reconduites, pas mesurées** : les
   40 pays ont la même valeur trois ans de suite, et la médiane de la
   dernière valeur distincte est **2014** (2008 pour la Suisse, le Canada, le
   Brésil, l'Arabie saoudite). Le « 40/40 utilisable » de la règle est donc
   faux en substance : à afficher avec l'année où la valeur a cessé de bouger.
6. **Le fichier complet de l'EIA ne porte que le charbon** : une seule famille
   de séries de réserves (230 entités), ni pétrole ni gaz. Les réserves
   prouvées de pétrole et de gaz ne sont pas dans une source gratuite et sans
   compte mesurée ici.
7. **La base historique du FMI s'arrête en 2015** (1800 → 2015 pour les 40) :
   elle donne la profondeur, jamais le présent. Le raccord avec le WEO ou le
   GDD est un changement de source à dater sur le graphique.
8. **Les rentes des ressources s'arrêtent en 2021, l'eau en 2022**, pour les
   40 pays à la fois : c'est la Banque mondiale qui n'a pas mis à jour, pas
   un trou par pays.

### C6 : la même dette, quatre producteurs (écarts relevés, pas tranchés)

Dette brute en % du PIB, année 2023, pays communs :

| comparaison | pays communs | écart médian | écart maximal |
|---|---:|---:|---|
| WEO contre GDD (FMI, même convention) | 33 | 0,70 pt | 19,89 pt (Japon) |
| WEO contre BRI (crédit aux administrations, nominal) | 33 | 0,25 pt | 15,85 pt (Suisse) |
| WEO contre QPSD (Banque mondiale) | 28 | **7,37 pt** | **51,78 pt (Royaume-Uni)** |

Le QPSD n'est pas la même grandeur que le WEO (couverture d'instruments et
valorisation différentes) : **jamais sur le même graphique** (S23). Et S23
« la somme des dépenses par fonction recompose le total » : le flux COFOG ne
sert pas de total ; contre les dépenses du WEO (2022, 27 pays), l'écart
médian est **0,35 pt**, le plus grand **8,97 pt (Afrique du Sud)**.

### La découpe proposée

- **R149-1** — budget et dette du WEO (F1) et dette historique (GDD), une
  route et un outil en lecture, un travail semestriel avec son seuil d'âge et
  le surveillant (règle 3) ; « estimation du FMI » dite sur chaque année non
  publiée par l'État.
- **R149-2** — réserves et or (FMI IL et Banque mondiale), tonnes, valeur et
  part de l'or, mois d'importations ; le cours implicite confronté à un cours
  de l'or servi.
- **R149-3** — dépenses par fonction (COFOG, 27 pays), avec l'écart au total
  affiché.
- **R149-4** — dette détaillée : non-résidents, devises, court terme (QPSD),
  dette extérieure (QEDS), crédit aux administrations (BRI), chaque
  convention sur son propre graphique.
- **R149-5** — ressources : terres arables, rentes et eau avec leur âge,
  charbon avec l'année où il a cessé de bouger ; pétrole et gaz : chercher
  une source gratuite publiée (OPEP, rapport annuel en fichier) ou la clé
  EIA, qui demande un compte que seul Daoudi peut créer.

### Les écarts à ce qui était annoncé, déclarés et non corrigés plus haut

1. **Deux fichiers complets lus, pas un** : la BRI (683 Ko) et l'EIA
   (16,7 Mo, 99,6 Mo décompressés), tous deux sous le plafond de 50 Mo.
2. **Le PIB du panel est lu pour tous les pays** (une requête, 3,7 Mo) : il
   faut tous les pays pour classer les 40 premiers.
3. **`curl` et la sonde n'ont pas reçu la même réponse de l'EIA** : `curl`
   (en-tête `FinTerminal/1.0`) a reçu un `403` d'Akamai, la sonde (httpx, même
   en-tête) un `200` d'IIS quelques minutes plus tard. Aucun contournement :
   la sonde a lu ce que le serveur lui a servi ; la cause du `403` n'est pas
   mesurée.
4. **Les deux premières lectures de la sonde étaient fausses** (source 22 à
   0 pays, or en milliards de tonnes) : corrigées avant ce résultat, et
   c'est pourquoi elles sont écrites ici.

### Rejouer

```bash
python -m scripts.measure_p25_sources_etats
```
