# Jordà, Schularick et Taylor — base macro-historique (JST R6) — RETENU SOUS CONDITION

Mesuré le 2026-12-15.

## Ce qui a été appelé

| URL | code HTTP | octets reçus | content-type | commande exacte |
|---|---|---|---|---|
| `https://www.macrohistory.net/app/download/9834512469/JSTdatasetR6.xlsx` | 200 | **1 098 335** | **`application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`** | `curl -sSL -m 120 -o jst.xlsx -w 'code=%{http_code} octets=%{size_download} type=%{content_type}\n' '<URL>'` |

**Piège mesuré, et il est de la famille Stooq** : le serveur annonce `content-type: …spreadsheetml.sheet` (XLSX) et l'URL finit par `.xlsx`, mais `zipfile.ZipFile()` refuse le fichier (`BadZipFile: File is not a zip file`). Les 16 premiers octets lus à l'`od -c` sont `< s t a t a _ d t a > < h e a d e r >` : **c'est un fichier Stata**, release 118, `timestamp: 3 Jul 2024 15:14`. Trois indices concordants (URL, extension, content-type) disaient XLSX ; seule la lecture des octets dit la vérité.

## Ce que le fichier contient vraiment

Lu avec `pandas.read_stata` :
- **2 718 lignes × 59 colonnes.**
- **Année minimale : 1870. Année maximale : 2020.**
- **18 pays** (et non 17 comme annoncé par l'artefact) : Australie, Belgique, Canada, Danemark, Finlande, France, Allemagne, Irlande, Italie, Japon, Pays-Bas, Norvège, Portugal, Espagne, Suède, Suisse, Royaume-Uni, États-Unis.
- Colonnes : `year, country, iso, ifs, pop, rgdpmad, rgdpbarro, rconsbarro, gdp, iy, cpi, ca, imports, exports, narrowm, money, stir, ltrate, hpnom, unemp, wage, debtgdp, revenue, expenditure, xrusd, tloans, tmort, thh, tbus, bdebt…` — dont **`debtgdp`, `revenue`, `expenditure` et `bdebt`**, soit exactement les cases budgétaires de P25.

**France (`iso = FRA`), 151 lignes, 1870 → 2020** :

| variable | n non nul | première observation | dernière observation |
|---|---|---|---|
| `debtgdp` (dette publique / PIB) | 125 | **1880 = 0,9555** | **2020 = 1,150422** |
| `gdp` | 151 | 1870 = 0,23959 | 2020 = 15 105,771370199998 |
| `tloans` (encours total de crédit) | 114 | 1900 = 0,044 | 2020 = 19 296,51009438 |
| `ltrate` (taux long) | 151 | 1870 = 5,792 | 2020 = −0,1452667 |

**Unité mesurée de `debtgdp` : un ratio, pas un pourcentage.** 0,9555 en 1880 et 1,150422 en 2020 — soit 95,55 % et 115,04 %. À comparer, sur des chiffres mesurés dans cette même campagne : le FMI (`IMF.FAD,HPD`) donne pour la France **1880 = 95,5533767051045** — **concordance à la quatrième décimale**, qui confirme que JST et le FMI partagent la même source historique ; et Eurostat (`gov_10dd_edpt1`) donne **2020 = 114,9** contre 115,04 chez JST, soit **0,14 point d'écart** (bases méthodologiques différentes).

La profondeur « 17 pays depuis 1870 » annoncée par l'artefact est donc **corrigée par la mesure : 18 pays, 1870→2020, et la dette française ne commence qu'en 1880**.

## Conditions d'usage

**NON MESURÉES.** Aucune page de conditions de `macrohistory.net` n'a été appelée.

**Je n'écris aucune licence pour JST.** La convention académique du jeu est une citation de l'article de référence (Jordà, Schularick, Taylor, *Macrofinancial History and the New Business Cycle Facts*) — mais c'est une convention connue, **pas une condition lue**.

## Les trois portes

- **Porte A — Accès : OUVERTE.** Aucune clé, aucune carte, aucun téléphone, aucune détection de robot ; un seul `curl` suffit.
- **Porte B — Utilité : OUVERTE.** `debtgdp`, `revenue`, `expenditure`, `bdebt` sur 150 ans et 18 pays : la seule source du panel qui donne la dette publique avant 1960 sur un panel comparable, et elle concorde avec le FMI.
- **Porte C — NON MESURÉE.**

## La note sur 20

| critère | note | justification mesurée |
|---|---|---|
| Utilité /5 | 3 | Profondeur unique (1870→2020) et cases budgétaires présentes, mais **18 pays seulement** et **dernière année 2020** |
| Licence /3 | **non mesuré** | aucune page de conditions appelée |
| Poids des dépendances /3 | 1 | Fichier **Stata** servi sous un faux `content-type` : impose `pandas` (ou `pyreadstat`) |
| Maintenance /2 | 1 | `timestamp` interne du fichier : **3 juillet 2024** ; dernière année de données 2020 ; publication pluriannuelle (R6) |
| Tests et CI /2 | 0 | Aucun client, aucun paquet officiel |
| Provenance /2 | 2 | Jordà (Fed de San Francisco), Schularick, Taylor — référence académique, et **concordance mesurée avec le FMI sur 1880** |
| Doublon /2 | 2 | Aucun |
| Coût réseau /1 | 1 | 1,1 Mo une fois, puis cache |
| **Total** | **la note ne se totalise pas** | le critère Licence est **non mesuré** ; sous-total des critères mesurés : **10 sur 17** |

## Décision

**RETENU SOUS CONDITION**, en usage historique seulement. Condition préalable : lire et écrire les conditions d'usage de `macrohistory.net`. Conditions techniques : (1) le fichier est du **Stata** malgré son nom et son `content-type` — ne jamais faire confiance à l'extension ici ; (2) `debtgdp` est un **ratio**, à multiplier par 100 avant affichage, sinon le terminal affichera « 1,15 % » là où la France est à 115 % du PIB.

## Ce que cette fiche ne prouve pas

- **Elle ne prouve rien sur la licence.**
- Quatre variables mesurées sur 59, pour un seul pays sur 18.
- Que le fichier soit bien la « release 6 » officielle n'est pas prouvé par une page lue : c'est déduit du nom de l'URL et du `timestamp` interne.
- Je n'ai pas cherché s'il existe une R7 : la page du projet n'a pas été appelée.
