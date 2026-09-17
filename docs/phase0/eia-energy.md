# Phase 0 — Énergie EIA (pétrole, gaz)

Mesures du **2026-09-17**, machine locale, connexion résidentielle française.
Décision : `docs/eia-energy.md`.

> **CE RAPPORT A UNE LIMITE, ET ELLE EST STRUCTURANTE : il n'y a AUCUNE CLÉ
> EIA dans ce dépôt.** Tout ce qui suit a donc été mesuré **sans clé**. Ce que
> cela permet est bien plus large que prévu (§1 à §5) ; ce que cela interdit
> est nommé au §8, séparément, pour qu'on ne prenne jamais une inférence pour
> une mesure.

---

## 1. Ce qui répond sans clé, et à quel prix

`ir.eia.gov` sert les rapports hebdomadaires en CSV. Aucun en-tête
d'authentification envoyé, aucun cookie.

| URL | HTTP | taille | temps | `Last-Modified` |
|---|---|---|---|---|
| `wpsr/table1.csv` | **200** | 6 598 o | 0,34 s | mer. 16/09/2026 13:36:17 GMT |
| `wpsr/table2.csv` | **200** | 8 370 o | 0,34 s | mer. 16/09/2026 13:36:18 GMT |
| `wpsr/table3.csv` | **200** | 4 656 o | 0,35 s | mer. 16/09/2026 13:36:18 GMT |
| `wpsr/table4.csv` | **200** | 2 319 o | 0,34 s | mer. 16/09/2026 13:36:18 GMT |
| `wpsr/table5.csv` | **200** | 3 717 o | 0,33 s | mer. 16/09/2026 |
| `wpsr/table6.csv` | **200** | 5 932 o | 0,32 s | mer. 16/09/2026 |
| `wpsr/table7.csv` | **200** | 3 130 o | 0,40 s | mer. 16/09/2026 |
| `wpsr/table8.csv` | **200** | 1 080 o | 0,40 s | mer. 16/09/2026 |
| `wpsr/table9.csv` | **200** | 46 803 o | 0,35 s | mer. 16/09/2026 |
| `wpsr/table10.csv` | 403 | — | — | — |
| `wpsr/table11.csv` | **200** | 2 788 o | 0,34 s | mer. 16/09/2026 |
| `wpsr/table12.csv` | **200** | 2 576 o | 0,38 s | mer. 16/09/2026 |
| `wpsr/table13.csv` | 403 | — | — | — |
| `wpsr/table14.csv` | **200** | 8 844 o | 0,40 s | mer. 16/09/2026 |
| `ngs/wngsr.csv` | **200** | 1 465 o | 0,33 s | jeu. 17/09/2026 13:41:21 GMT |
| `wpsr/overview.pdf` | 200 | 47 272 o | 0,46 s | — |
| `wpsr/wpsrsummary.pdf` | 200 | 68 990 o | 0,36 s | — |
| `ngs/ngshistory.xls` | 200 | 754 688 o | 0,40 s | — |
| `ngs/wngsr.xls` | 403 | — | — | — |
| `ngs/ngs.csv` | 403 | — | — | — |
| `wpsr/psw09.xlsx` | 403 | — | — | — |
| `wpsr/psw09.pdf` | 403 | — | — | — |

**Douze tableaux CSV sur quatorze répondent** (10 et 13 n'existent pas). Le
403 est la réponse par défaut de l'hôte pour un chemin absent, pas un refus
d'authentification : les douze autres passent avec exactement les mêmes
en-têtes, c'est-à-dire aucun.

### 1.1 `psw09.xls` : écarté, et c'est mesuré

C'est le classeur complet du rapport, avec tout l'historique. Trois raisons de
ne pas le prendre, dans l'ordre de force :

1. **41,9 s de téléchargement pour 8 910 336 octets.** Le timeout du front est
   de 20 s. Un endpoint qui l'appelle à froid ne répond jamais, donc son cache
   ne se peuple jamais — l'ornière exacte de la PR #24.
2. **Il faut une dépendance en plus.** `file psw09.xls` rend `Composite
   Document File V2 Document, … Code page: 1252, … Microsoft Excel`, c'est-à-dire
   du BIFF8. `openpyxl` (déjà au dépôt) ne lit **que** l'OOXML ; `xlrd` est
   **absent** du venv et de `requirements.txt`. Mesuré : `import xlrd` ->
   `ModuleNotFoundError`.
3. **Le chemin n'est pas un fichier statique.** `GET wpsr/psw09.xls` rend un
   **302** vers `ir.eia.gov/secure/wpsr/psw09.xls?Policy=…&Signature=…&Key-Pair-Id=…`,
   une URL CloudFront signée dont la politique porte
   `DateLessThan: 1790169600`. Un client qui ne suit pas les redirections
   récupère un corps vide. *(Conséquence gardée pour les CSV, qui passent par
   le même mécanisme : `follow_redirects=True` dans le client, verrouillé par
   un test.)*

Les CSV donnent la même semaine en **0,35 s et 17,3 Ko** pour les trois
tableaux réellement lus.

---

## 2. L'API v2 sans clé : ce que le 403 dit exactement

```
GET https://api.eia.gov/v2/
403  {"error":{"code":"API_KEY_MISSING",
      "message":"No api_key was supplied.  Please register for one at
                 https://www.eia.gov/opendata/register.php"}}

GET https://api.eia.gov/v2/petroleum/?api_key=NOT_A_REAL_KEY_1234567890
403  {"error":{"code":"API_KEY_INVALID",
      "message":"An invalid api_key was supplied. Get one at https://api.eia.gov:443"}}
```

Deux enseignements, et le second est un piège de doctrine.

**(a) Le nom des routes v2 n'est pas mesurable.** Le 403 tombe *avant* la
résolution du chemin : `/v2/`, `/v2/petroleum/` et un chemin inventé rendent
tous le même corps. Aucun nom de route v2 n'a donc pu être vérifié dans ce
chantier. C'est pourquoi `eia_energy.V2_ROUTE_VERIFIED` vaut `False` et qu'un
test l'épingle.

**(b) La documentation se contredit avec la mesure sur l'en-tête.** La page
technique écrit : *« Note that our API Key must always appear in the URL; it
will not be detected in the HTTP headers. »* Or :

```
GET https://api.eia.gov/v2/petroleum/    en-tête X-Api-Key: NOT_A_REAL_KEY_...
403  API_KEY_INVALID          (et non API_KEY_MISSING)
```

L'en-tête **est** lu : sinon la réponse aurait été `API_KEY_MISSING`, comme sur
l'appel nu. Même famille d'écart doc/réalité que la clé FINRA « obligatoire »
qui n'est pas exigée.

**On s'en tient malgré tout au contrat documenté (clé dans l'URL).** Raison :
on ne peut pas vérifier que l'en-tête marche avec une clé **valide**, et un
`API_KEY_INVALID` prouve seulement que la chaîne a été lue, pas qu'elle serait
acceptée. Conséquence assumée et traitée : la clé étant dans l'URL, **l'URL
n'est jamais journalisée** — les `logger.warning` du client nomment
l'identifiant de série et le code HTTP, jamais l'URL.

### 2.1 Limites documentées de l'API v2

| paramètre | valeur documentée |
|---|---|
| plafond de lignes JSON | **5 000** par requête |
| plafond de lignes XML | 300 |
| pagination | `offset`, `length` |
| tri | `sort[0][column]`, `sort[0][direction]` |
| sélection | `data[0]=value`, `facets[<id>][]=<valeur>` |
| bornes | `start`, `end` |
| enveloppe | `response.{total,dateFormat,frequency,data[]}` |
| débit | **aucun chiffre publié** — « must throttle the number of the requests they make per second and per hour » |

Le plafond de 5 000 est hors d'atteinte ici : 5 ans d'hebdomadaire font
**~261 points**. Il est tout de même demandé explicitement (`length=5000`)
plutôt que laissé au défaut.

Faute de chiffre de débit, `EIA_LIMITER` est calé à **2 req/s, rafale 10** —
la rafale couvre l'appel pétrole complet à froid (3 CSV + 7 séries v2) sans
attente, exactement le dimensionnement de `FRED_RATE_BURST` pour les 14 séries
du tableau de bord.

---

## 3. Les identifiants de série SONT vérifiés, sans clé

Le nom des routes n'est pas mesurable ; les identifiants de série le sont.
Méthode : la fiche publique
`eia.gov/dnav/pet/hist/LeafHandler.ashx?n=PET&s=<id>&f=W` rend un `<title>`
qui **nomme la série et son unité**. Un identifiant inventé rend « Natural Gas
and Petroleum Navigator Error Page ».

| identifiant | titre rendu par l'EIA |
|---|---|
| `WCESTUS1` | Weekly U.S. Ending Stocks excluding SPR of Crude Oil (**Thousand Barrels**) |
| `W_EPC0_SAX_YCUOK_MBBL` | Weekly **Cushing, OK** Ending Stocks excluding SPR of Crude Oil (Thousand Barrels) |
| `WGTSTUS1` | Weekly U.S. Ending Stocks of Total Gasoline (Thousand Barrels) |
| `WDISTUS1` | Weekly U.S. Ending Stocks of Distillate Fuel Oil (Thousand Barrels) |
| `WCRFPUS2` | Weekly U.S. Field Production of Crude Oil (**Thousand Barrels per Day**) |
| `WCRNTUS2` | Weekly U.S. Net Imports of Crude Oil (Thousand Barrels per Day) |
| `WPULEUS3` | Weekly U.S. Percent Utilization of Refinery Operable Capacity (**Percent**) |
| `WCESTUS1X` | *Natural Gas and Petroleum Navigator Error Page* ← contrôle négatif |
| `ZZZZNOTREAL` | *Natural Gas and Petroleum Navigator Error Page* ← contrôle négatif |

**Les deux contrôles négatifs sont ce qui rend la méthode valable** : sans eux,
on ne saurait pas si la page répond « oui » à tout.

### 3.1 Le piège du facteur 1 000, et il est plausible

`WCESTUS1` est en **milliers** de barils. Le tableau 4 du **même rapport**
sert `423.429` pour la même grandeur, c'est-à-dire des **millions**.

Un écart à la moyenne 5 ans calculé sans conversion serait donc faux d'un
facteur 1 000 — et **423 429 barils d'écart a l'air d'un chiffre**. C'est
exactement la forme de faux que le dépôt cherche partout : plausible, dans le
bon ordre de grandeur, et rien dans la donnée ne le signale.

Traitement : `PetroleumMetric.v2_scale`, et le test
`test_the_v2_values_are_CONVERTED_into_the_units_of_the_report` ancre le
dernier point de la fixture documentaire (`423429` milliers) sur la valeur
**réelle** du rapport figé (`423.429` millions).

---

## 4. Le rapport pétrole ne publie PAS de moyenne 5 ans. Le rapport gaz, si.

C'est l'asymétrie qui a décidé de toute l'architecture du chantier.

### 4.1 Pétrole : vérifié absent

En-têtes des douze tableaux CSV servis, relevés un par un :

```
t1 : STUB_1, 9/11/26, 9/4/26, Difference, Percent Change, 9/12/25, Difference, Percent Change
t2 : STUB_1, STUB_2, 9/11/26, 9/4/26, Difference, 9/12/25, Percent Change, 9/13/24, Percent Change, 9/11/26, 9/12/25, Percent Change
t3 : idem t2
t4 : STUB_1, 9/11/26, 9/4/26, Difference, 9/12/25, Percent Change, 9/13/24, Percent Change
t5 : STUB_1, STUB_2, 9/11/26, 9/4/26, Difference, 9/12/25, Percent Change, 9/13/24, Percent Change
t6 : STUB_1, 9/11/26, 9/4/26, Difference, 9/12/25, Percent Change, 9/13/24, Percent Change
t7 : STUB_1, 9/11/26, 9/4/26, Difference, 9/12/25, Percent Change, 9/13/24, Percent Change, 9/11/26, 9/12/25, Percent Change
t8 : STUB_1, STUB_2, 2025 Percentage, 9/11/2026, 9/4/2026, Difference, 9/12/2025, Percent Change, 9/13/2024, Percent Change, 9/11/2026, 9/12/2025, Percent Change
t9 : STUB_1, STUB_2, 9/11/26, 9/4/26, 9/12/25, 9/13/24, 9/11/26, 9/12/25
t11, t12 : STUB_1..STUB_4, Jan..Dec
t14 : STUB_1, STUB_2, Jan..Dec
```

`grep -il "5-year|five-year|average"` sur les douze fichiers : **aucun
résultat.** Le rapport compare à la semaine précédente, à l'an dernier et à
l'année d'avant. Rien de plus.

**L'écart à la normale saisonnière côté pétrole exige donc un historique,
donc l'API v2, donc une clé.** C'est la seule fonctionnalité de ce chantier
qui en dépend.

### 4.2 Gaz : publié, et l'EIA fournit même le pourcentage

`ngs/wngsr.csv` porte une section « Historical Comparisons » avec
**« 5-Year (2021-25) Average »**, en niveau ET en pourcentage d'écart.
Relevé du 2026-09-17 (semaine au 2026-09-11), en Bcf :

| région | stocks | sem. -1 | var. nette | il y a 1 an | % | **moy. 5 ans** | **% écart** | écart Bcf |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| East | 795 | 773 | +22 | 778 | +2,2 | 752 | **+5,7** | +43 |
| Midwest | 934 | 908 | +26 | 916 | +2,0 | 899 | +3,9 | +35 |
| Mountain | 241 | 239 | +2 | 260 | −7,3 | 224 | +7,6 | +17 |
| Pacific | 289 | 290 | −1 | 296 | −2,4 | 263 | +9,9 | +26 |
| South Central | 1 039 | 1 044 | −5 | 1 170 | −11,2 | 1 041 | −0,2 | −2 |
|  — Salt | 222 | 227 | −5 | 292 | **−24,0** | 242 | −8,3 | −20 |
|  — Nonsalt | 817 | 817 | 0 | 877 | −6,8 | 798 | +2,4 | +19 |
| **Total Lower 48** | **3 298** | 3 254 | **+44** | 3 420 | −3,6 | **3 180** | **+3,7** | **+118** |

**Recoupement** : notre écart en Bcf rapporté à la moyenne reproduit le
pourcentage de l'EIA à **0,05 point** près sur les huit lignes
(`test_our_deviation_matches_the_percentage_the_EIA_publishes`).

**Contrôle d'additivité** : `Salt + Nonsalt = South Central` (222 + 817 = 1 039)
et la somme des cinq régions vaut le total (795 + 934 + 241 + 289 + 1 039 =
3 298), **exactement**. C'est ce qui prouve que Salt et Nonsalt sont des
composantes et non des régions de plus — un consommateur qui les ajoute au
total compterait deux fois 1 039 Bcf. L'avertissement est dans la description
MCP.

---

## 5. Fraîcheur : les deux calendriers, dont un qui s'auto-vérifie

### 5.1 Gaz — l'EIA écrit sa propre date

Lignes 3 et 4 de `wngsr.csv`, littéralement :

```
"Released: September 17, 2026 at 10:30 a.m. (eastern time) for the Week Ending September 11, 2026"
"Next Release: September 24, 2026"
```

Trois faits, aucun déduit : le **jeudi**, **10:30 ET**, et la publication
suivante exactement **7 jours** plus tard. `2026-09-17` est bien un jeudi.
C'est la source de fraîcheur la plus solide du chantier — ni un en-tête HTTP,
ni une règle de calendrier reconstituée comme celle du short interest FINRA,
mais la date que l'émetteur écrit.

### 5.2 Pétrole — seul le `Last-Modified` le date

Le WPSR n'écrit pas sa date dans ses CSV. Mesuré : `Last-Modified` =
**mercredi 2026-09-16 13:36:17 GMT** sur les trois tableaux lus, à une seconde
près. `2026-09-16` est bien un mercredi, ce qui confirme le jour annoncé.

**L'heure, elle, ne confirme rien : 13:36 GMT = 09:36 ET, soit 54 minutes
AVANT la publication annoncée de 10:30 ET.** Les fichiers sont donc écrits
avant d'être publiés. C'est précisément pourquoi cet en-tête est **relayé tel
quel** dans `published_at` et **jamais converti** en « 10:30 ET » : la
conversion produirait une heure que personne n'a mesurée. Le même écart existe
côté gaz (13:41 GMT = 09:41 ET pour une publication à 10:30 ET), et il se
voit là parce que le fichier porte les deux.

### 5.3 Âge de la donnée

Les deux rapports portent sur la semaine close le **vendredi**. Publiés le
mercredi (pétrole) et le jeudi (gaz) suivants, la donnée a donc **5 à 6 jours
à sa parution, et jusqu'à 12 ou 13 juste avant la suivante**. `period_end`,
`published_at` et `data_age_days` sont tous trois dans le payload.

---

## 6. Deux pièges de parsing, tous deux mesurés

### 6.1 L'encodage n'est pas UTF-8, et le défaut est fatal

| fichier | octets non-ASCII | `decode("utf-8")` |
|---|---|---|
| `table1.csv` | `[0x96]` | **UnicodeDecodeError**, position 3 533 |
| `table2.csv` | `[0x96]` | **UnicodeDecodeError**, position 2 495 |
| `table4.csv` | aucun | OK |

`0x96` est le tiret demi-cadratin de **windows-1252**. Un seul caractère de
ponctuation fait perdre le **tableau entier**.

**Le piège dans le piège : `table4.csv` est du pur ASCII.** Un parseur écrit et
testé sur le seul tableau qu'on a ouvert en premier « marche », et le défaut
n'apparaît que sur les deux autres. D'où
`test_two_of_the_three_wpsr_tables_are_NOT_utf8`, qui nomme lesquels.

cp1252 et non latin-1 : `psw09.xls`, produit par le même pipeline, se déclare
`Code page: 1252`. Les deux décodent `0x96`, en caractères différents (U+2013
contre le contrôle U+0096) — on prend celui que la source annonce.

Conséquence côté client : **on ne lit jamais `resp.text`.** L'EIA sert
`Content-Type: text/plain` *sans charset*, donc httpx retombe sur utf-8 et
remplace l'octet par U+FFFD — un tableau lisible mais altéré, ce qui est pire
qu'une exception. Le client décode `resp.content` lui-même.

### 6.2 Trois géométries de colonnes, un seul invariant

Les positions des colonnes datées diffèrent d'un tableau à l'autre :

| tableau | (courant, précédent, an −1) |
|---|---|
| `table1` | **(1, 2, 5)** |
| `table2` | **(2, 3, 5)** |
| `table4` | **(1, 2, 4)** |

Un index en dur serait faux sur deux des trois. L'invariant retenu : **les
trois premières colonnes DATÉES d'un en-tête sont, dans cet ordre, la semaine
courante, la précédente et celle d'il y a un an.** Vérifié sur les trois
tableaux lus, toutes portant la même semaine (2026-09-11 / 09-04 / 2025-09-12).

**Garde nécessaire** : plusieurs en-têtes **répètent la date courante** plus
loin pour ouvrir un bloc de moyennes sur 4 semaines (`table1` bloc offre :
dates aux positions 2, 3, 5, 7, 8, 10, 11 — la 7 est de nouveau `9/11/26`).
Sans l'exigence d'ordre strictement décroissant, une moyenne de 4 semaines
serait servie sous l'étiquette « il y a un an ».

### 6.3 Les clés de ligne sont ambiguës sur `table2`, et c'est nommé

`table2` répète les cinq lignes `East Coast (PADD 1)` … `West Coast (PADD 5)`
sous **quatre** sections (`Crude Oil Inputs`, `Gross Inputs`, `Operable
Capacity`, `Percent Utilization`). Un couple (section, libellé) ne les
distingue donc pas : **10 clés en doublon mesurées**. Aucune métrique servie
n'en est une ; les doublons sont listés dans `duplicate_keys` (le premier
gagne) plutôt que tranchés en silence.

---

## 7. Les valeurs servies, et le recoupement avec les colonnes de l'EIA

Rapport du 2026-09-16, semaine au 2026-09-11. Les dix métriques déclarées sont
les dix trouvées (`test_every_declared_metric_is_actually_found_in_the_real_report`).

| clé | valeur | unité | sem. −1 | var. 1 sem. | % (nous) | % (EIA) | an −1 |
|---|---:|---|---:|---:|---:|---:|---:|
| `crude_commercial` | 423,429 | Mbbl | 424,069 | −0,640 | −0,15 | −0,2 | 415,361 |
| `crude_cushing` | 21,482 | Mbbl | 21,824 | −0,342 | −1,57 | — | 23,561 |
| `gasoline` | 207,732 | Mbbl | 206,938 | +0,794 | +0,38 | +0,4 | 217,650 |
| `distillate` | 107,859 | Mbbl | 106,274 | +1,585 | +1,49 | +1,5 | 124,684 |
| `crude_spr` | 284,957 | Mbbl | 285,360 | −0,403 | −0,14 | — | 405,728 |
| `total_ex_spr` | 1 251,248 | Mbbl | 1 248,641 | +2,607 | +0,21 | +0,2 | 1 282,421 |
| `domestic_production` | 13 944 | kb/j | 13 947 | −3 | −0,02 | — | 13 482 |
| `crude_net_imports` | 2 227 | kb/j | 3 407 | −1 180 | −34,63 | — | 415 |
| `net_imports_total` | −3 740 | kb/j | −3 759 | +19 | **`null`** | — | −3 797 |
| `refinery_utilization` | 96,8 | % | 97,8 | −1,0 | −1,02 | — | 93,3 |

### 7.1 Pourquoi les variations sont CALCULÉES et non recopiées

La colonne `Percent Change` **ne mesure pas la même chose d'un tableau à
l'autre** : sur `table1` (bloc stocks) la première porte l'écart à la *semaine
précédente* ; sur `table4` elle porte l'écart à *l'an dernier*. Un pourcentage
recopié serait juste dans un tableau et faux dans l'autre, sans qu'aucun test
de forme ne le voie.

**Recoupement quand la colonne est sans ambiguïté** : écart maximal **0,05
point**, atteint sur `crude_commercial` (−0,640 / 424,069 = −0,1509 %, servi
−0,15 chez nous et **−0,2** chez l'EIA). C'est exactement la demi-unité du
dernier chiffre que l'EIA publie — elle arrondit à 0,1, nous à 0,01. D'où une
tolérance de test à **0,051**, et pas « environ ».

### 7.2 Pourquoi `net_imports_total` sort un pourcentage `null`

Les États-Unis exportent net : la grandeur vaut **−3 740** kb/j. Le quotient
est mathématiquement défini et **sa lecture est inversée** — passer de −3 797 à
−3 740, c'est exporter *moins*, et le quotient sort à **−1,5 %**, qui se lit
comme une baisse.

Même famille que les fonds propres négatifs du screener (deux signes qui se
compensent pour produire un ROE positif sur une perte). L'EIA elle-même met un
tiret demi-cadratin dans cette colonne sur ses lignes de variation de stocks.
On sert donc la variation **absolue** (+19, qui est juste) et `null` sur le
pourcentage, avec `change_1w_pct_unavailable_reason: "negative_base"`.

### 7.3 Pourquoi ce tiret n'est pas un zéro

`parse_number("–")` rend `None`, jamais `0.0`. Doctrine `null ≠ 0` du
dépôt, appliquée à un marqueur typographique. `parse_number("0")` rend bien
`0.0` : l'EIA publie de vrais zéros (`Nonsalt`, variation nette 0 Bcf).

---

## 8. CE QUI N'A PAS PU ÊTRE MESURÉ, FAUTE DE CLÉ

Séparé du reste à dessein. **Tout ce qui suit est une hypothèse issue de la
documentation, pas un fait.**

| point | statut | ce qu'il faudrait pour trancher |
|---|---|---|
| Nom de route `petroleum/stoc/wstk` | **non vérifié** | une clé, puis un 200 |
| Nom de route `petroleum/sum/sndw` | **non vérifié** | idem |
| Enveloppe `response.data[]`, colonnes `period` / `value` | **non vérifiée** (documentée) | idem |
| Nom de facette `facets[series][]` | **non vérifié** (documenté) | idem |
| Une série hebdomadaire est-elle datée du vendredi dans l'API ? | **non vérifié** | idem |
| L'en-tête `X-Api-Key` marche-t-il avec une clé valide ? | **non vérifié** (mesure et doc se contredisent, §2b) | idem |
| Débit réel toléré | **non publié** | observation en production |
| Production par bassin (Permian) | **non vérifié**, écartée | une clé + le chemin du remplaçant du *Drilling Productivity Report* |

**Ce que cette liste ne remet PAS en cause**, et c'est l'essentiel du
chantier : les trois blocs mesurés du pétrole (stocks, offre, raffinage), la
totalité de la route gaz, l'écart à la moyenne 5 ans du gaz, la fraîcheur des
deux rapports, l'encodage, la géométrie des tableaux et les sept identifiants
de série. Tout cela est mesuré sans clé.

**Le seul bloc concerné est `seasonal` du pétrole.** Sans clé il sort
`unavailable` / `eia_key_missing` ; avec une clé, si l'un des deux noms de
route est faux, **seules les séries de cette route** sortent
`series_unreachable` — la géométrie du bloc est par série, précisément pour
que cette hypothèse ne puisse pas emporter plus que ce qu'elle couvre.

**La fixture v2 est CONSTRUITE, et son nom le dit** :
`tests/fixtures/eia/api_v2_weekly_stocks_FROM_DOCS.json`, avec un champ
`_provenance` qui l'écrit en majuscules et un test qui vérifie que ce champ y
est. Le jour où une clé existe, c'est ce fichier qu'il faut remplacer par une
mesure — pas en écrire un second.

---

## 9. Taille des payloads et budget

| route | taille servie | plafond MCP |
|---|---:|---|
| `/macro/energy/petroleum` (sans clé) | ~6,5 Ko | 200 Ko |
| `/macro/energy/petroleum` (avec clé) | ~8 Ko | 200 Ko |
| `/macro/energy/gas-storage` | ~3,5 Ko | 200 Ko |

Un test vérifie **< 20 Ko**, pas seulement < 200 Ko : la forme est bornée par
des listes **explicites** (10 métriques, 8 régions) et non par un historique,
donc la marge est structurelle et pas circonstancielle. C'est le contraire de
la macro FRED, où 2 000 observations frôlent le plafond.

Coût réseau d'un appel à froid : **3 requêtes** (pétrole, 17,3 Ko, ~0,4 s en
parallèle) ou **1** (gaz, 1,5 Ko), plus **7** requêtes v2 si une clé est
posée. Caché 6 h : au pire 4 rafales par jour.

---

## 10. Suite de tests

`python -m pytest -m "not network" -q -p no:cacheprovider`

| | avant | après |
|---|---:|---:|
| passed | 1 968 | **2 020** |
| skipped | 151 | 151 |
| failed | 0 | **0** |

**+52 tests**, tous dans `tests/test_eia_energy.py`, tous hors réseau.
