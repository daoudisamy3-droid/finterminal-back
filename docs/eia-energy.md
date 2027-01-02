# Énergie EIA — pétrole et gaz, pour les lignes adossées aux matières

> `CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
> la décision. Mesures : `docs/phase0/eia-energy.md`.

Le portefeuille est adossé aux matières premières à **75,8 %** — EOG
(pétrole et gaz), RIO (métaux). `PORTFOLIO_COMMODITY_MAPPING` relie déjà EOG à
`CL=F`, `BZ=F` et `NG=F`, et la macro étendue sert le positionnement CFTC sur
ces trois contrats. Ce qui manquait, c'est la donnée **physique** : combien il y
a de brut et de gaz en stock, et par rapport à quelle normale saisonnière.

Deux routes, deux outils MCP, un service, et **aucune clé requise pour
l'essentiel**.

```
GET /api/v1/macro/energy/petroleum      Weekly Petroleum Status Report
GET /api/v1/macro/energy/gas-storage    Weekly Natural Gas Storage Report
```

---

## 1. La décision structurante : deux surfaces, une seule clé, et l'asymétrie

**`ir.eia.gov` répond sans aucune clé.** Mesuré le 2026-09-17 : douze des
quatorze tableaux CSV du rapport pétrole et le CSV du rapport gaz rendent 200
en 0,33 à 0,40 s, sans en-tête d'authentification. C'est le chemin par défaut,
et il porte presque tout.

**`api.eia.gov/v2` exige une clé**, et n'apporte qu'une chose : l'**historique**.

L'asymétrie qui a décidé de l'architecture :

| | écart à la moyenne 5 ans |
|---|---|
| **Gaz** | **publié par l'EIA dans son propre fichier** — colonne « 5-Year (2021-25) Average », en niveau et en pourcentage. Aucune clé, aucun calcul, aucune fenêtre à reconstruire. |
| **Pétrole** | **absent** — vérifié sur les douze tableaux servis : ils comparent à la semaine précédente, à l'an dernier et à l'année d'avant, jamais à une moyenne pluriannuelle. Il faut donc un historique, donc l'API v2, donc une clé. |

C'est **la seule** fonctionnalité du chantier qui dépende d'une clé, et elle
est isolée dans un bloc à elle.

### Ce que la clé absente change, exactement

```json
"seasonal": {
  "status": "unavailable",
  "unavailable_reason": "eia_key_missing",
  "detail": "L'écart à la moyenne 5 ans du rapport PÉTROLE exige l'historique
             de l'API v2 de l'EIA, donc la variable EIA_API_KEY (clé gratuite :
             https://www.eia.gov/opendata/register.php). Le rapport GAZ publie
             sa propre moyenne 5 ans et reste servi sans clé sur
             /api/v1/macro/energy/gas-storage.",
  "series": {}
}
```

**La raison nomme la variable à poser, pas « source indisponible ».** Une
configuration manquante n'est pas une panne : le lecteur de l'API doit pouvoir
la corriger sans ouvrir le dépôt. Même esprit que `fx.approximation` du bloc
risque ou `no_proxy_filed` de la gouvernance — le payload dit ce qu'il sait et
pourquoi il ne sait pas le reste.

Les trois autres blocs (`stocks`, `supply`, `refining`) et **toute** la route
gaz sont servis normalement. Warning au boot, jamais un crash : règle de
dégradation gracieuse du dépôt.

---

## 2. `/macro/energy/*` et pas `/markets/energy/*`

`/markets/*` sert des **instantanés de prix** : TTL de 300 s, chaîne de
sources avec repli, forme normalisée vers FMP. Ce que sert l'EIA n'est pas un
prix, c'est une **statistique publique avec un calendrier de publication** —
exactement la nature de ce que servent FRED, la BCE et la CFTC, qui vivent
tous les trois sous `/macro`.

**Le positionnement CFTC avait déjà tranché le cas** : il porte sur des
contrats à terme de matières premières et il est sous
`/macro/cftc/positioning`, pas sous `/markets`.

Ranger des stocks de brut hebdomadaires à côté d'une cotation de `CL=F` ferait
en prime cohabiter, sous un même préfixe, un chiffre arrêté au vendredi
d'avant et un prix de la seconde — deux fraîcheurs qu'aucun TTL commun ne peut
servir.

---

## 3. Les données retenues, et pourquoi chacune

Liste **explicite** de dix métriques, comme les contrats du COT. Chaque
libellé a été relevé dans le rapport réel ; une faute de frappe sortirait en
`row_not_found` et un test la rattrape.

### Bloc `stocks` (millions de barils)

| clé | pourquoi un investisseur long terme la lit |
|---|---|
| `crude_commercial` | Le niveau des stocks **par rapport à sa normale saisonnière** explique la structure de la courbe à terme (report / déport), donc le prix que touche un producteur sur plusieurs trimestres. C'est la variable, pas le prix spot. |
| `crude_cushing` | **Le point de livraison du WTI.** C'est là que se forme la base du contrat : un Cushing bas produit des tensions que le total américain ne montre pas. Servi à part pour cette raison. |
| `gasoline`, `distillate` | L'aval. Des stocks de produits bas soutiennent les marges de raffinage, donc la demande de brut ; des stocks hauts la plafonnent. |
| `crude_spr` | La réserve stratégique est une **décision politique**, pas un flux de marché. Servie parce qu'elle explique les écarts du total (−29,8 % sur un an), et **séparée du commercial** pour qu'on ne les additionne jamais par inadvertance en croyant lire un « niveau ». |
| `total_ex_spr` | Le total, hors SPR, pour la même raison. |

### Bloc `supply` (milliers de barils/jour)

`domestic_production`, `crude_net_imports`, `net_imports_total`. La seule
mesure **hebdomadaire publique** de la production américaine de brut. C'est
l'offre : le terme que le prix ne dit pas.

### Bloc `refining`

`refinery_utilization` (pourcent). Il dit si un mouvement de stocks de brut
vient de la demande des raffineurs ou d'autre chose. **Sans lui, une baisse de
stocks de brut et une hausse d'utilisation se lisent comme deux informations
quand c'est la même.**

### Route gaz — huit lignes

Les cinq régions, le découpage cavités salines / hors salines du Centre-Sud, et
le total Lower 48. Chacune avec stocks, semaine précédente, variation nette,
flux implicite, an −1, **moyenne 5 ans**, écart en Bcf et écart en pourcent.

**`five_year_window` est servi**, et ce n'est pas décoratif : la fenêtre est
**glissante** (« 2021-25 » aujourd'hui, « 2022-26 » l'an prochain). Un écart à
une moyenne dont on ne connaît pas les années est un écart à rien.

---

## 4. Ce qui est ÉCARTÉ, et la raison de chacun

### Le *Short-Term Energy Outlook* — écarté

**Ce sont des prévisions de modèle**, et le dépôt vient d'écarter `GDPNOW`
pour exactement cette raison.

Le choix offert était de les servir « clairement étiquetées comme prévision
EIA ». Il a été refusé, et pas par principe : la doctrine de `/governance` a
déjà mesuré que **le lecteur retient le chiffre, pas l'astérisque** — c'est
pourquoi on y met `null` sur une rémunération qu'on sait probablement fausse
*même flanquée d'un avertissement*. Mettre une prévision à côté de stocks
mesurés, dans le même payload, met deux natures de chiffre sous une même
enveloppe `{source, data}`.

Un test verrouille l'absence du vocabulaire de prévision (`forecast`, `steo`,
`projection`, `prévision`, `outlook`) dans les deux payloads. Le jour où les
prévisions entrent, c'est par une **route à elles**, jamais dans un bloc de
celles-ci.

### La production par bassin (Permian) — écartée, pour l'instant

Elle vivait dans le *Drilling Productivity Report*. Rien de ce que sert
`ir.eia.gov` ne la porte, et son chemin v2 **ne peut pas être vérifié sans
clé** : `api.eia.gov` rend 403 `API_KEY_MISSING` sur tout chemin, valide ou
non, *avant* de le résoudre.

**Une route dont on ne peut pas mesurer le nom n'est pas une route, c'est une
hypothèse.** Le chantier en porte déjà deux (§6) ; en ajouter une troisième
pour une donnée qu'on ne sait pas non plus dater serait construire sur du vide.
Point ouvert nommé.

### `psw09.xls` — écarté, sur mesure

Le classeur complet du rapport, avec tout l'historique. Trois raisons :

1. **41,9 s pour 8,91 Mo.** Le timeout du front est de 20 s : un endpoint qui
   l'appelle à froid ne répond jamais, donc son cache ne se peuple jamais.
   C'est l'ornière de la PR #24.
2. **Une dépendance en plus.** C'est du BIFF8 (`Composite Document File V2`) ;
   `openpyxl`, déjà au dépôt, ne lit que l'OOXML, et `xlrd` est absent du venv
   comme de `requirements.txt`.
3. Les trois CSV réellement lus donnent la même semaine en **0,35 s et
   17,3 Ko**.

### Ce qui est dans le rapport et qu'on ne sert pas

Du bruit de trading, nommé pour qu'on ne le « rajoute » pas :

- les *products supplied* hebdomadaires — une demande **estimée**, qui se
  révise fortement ;
- les stocks par PADD autres que Cushing ;
- la ligne d'**ajustement** du bilan (`+577` puis `−888` kb/j d'une semaine à
  l'autre) : un résidu comptable, pas une grandeur physique.

---

## 5. Les cinq pièges mesurés, chacun verrouillé par un test

### 5.1 Les CSV ne sont pas en UTF-8, et le défaut est fatal

`table1.csv` et `table2.csv` portent l'octet `0x96` (tiret demi-cadratin
windows-1252) ; `decode("utf-8")` lève dessus, et **le tableau entier est
perdu pour un caractère de ponctuation**.

**Le piège dans le piège : `table4.csv` est du pur ASCII.** Un parseur écrit et
testé sur le premier tableau qu'on ouvre « marche », et le défaut n'apparaît
que sur les deux autres. `CSV_ENCODING = "cp1252"`, choisi parce que c'est ce
que la source **annonce** (`psw09.xls` se déclare `Code page: 1252`).

Corollaire : **on ne lit jamais `resp.text`.** L'EIA sert `text/plain` *sans
charset*, donc httpx retombe sur utf-8 et remplace l'octet par U+FFFD — un
tableau lisible mais **altéré**, ce qui est pire qu'une exception.

### 5.2 Le facteur 1 000 entre l'API et le rapport

La fiche EIA de `WCESTUS1` dit « **Thousand** Barrels » ; le tableau 4 du
**même rapport** sert `423.429`, soit des **millions**. Un écart à la moyenne
5 ans calculé sans conversion serait faux d'un facteur 1 000 — et **423 429
barils d'écart a l'air d'un chiffre**.

`PetroleumMetric.v2_scale` porte la conversion, et le test ancre le dernier
point de la fixture documentaire (423 429 milliers) sur la valeur réelle du
rapport figé (423,429 millions).

### 5.3 Trois géométries de colonnes, un seul invariant

Les colonnes datées sont en positions **(1,2,5)** sur `table1`, **(2,3,5)** sur
`table2`, **(1,2,4)** sur `table4`. Un index en dur serait faux sur deux des
trois.

L'invariant retenu : **les trois premières colonnes DATÉES d'un en-tête sont,
dans cet ordre, la semaine courante, la précédente et celle d'il y a un an.**

Avec une garde nécessaire : plusieurs en-têtes **répètent la date courante**
plus loin pour ouvrir un bloc de moyennes sur 4 semaines. Sans l'exigence
d'ordre strictement décroissant, une moyenne de 4 semaines serait servie sous
l'étiquette « il y a un an ».

### 5.4 Un pourcentage sur une base négative est une lecture inversée

Les importations nettes valent **−3 740** kb/j (les États-Unis exportent net).
Passer de −3 797 à −3 740, c'est exporter *moins* ; le quotient sort à
**−1,5 %**, qui se lit comme une baisse.

Le quotient est mathématiquement défini et économiquement trompeur — **la même
forme de faux que le ROE sur fonds propres négatifs**, où deux signes se
compensent. L'EIA met elle-même un tiret dans cette colonne sur ses lignes de
variation de stocks. On sert donc la variation **absolue** (+19, qui est
juste) et `null` sur le pourcentage, avec
`change_1w_pct_unavailable_reason: "negative_base"`.

Et ce tiret n'est **pas** un zéro : `parse_number("–")` rend `None`, doctrine
`null ≠ 0`. `parse_number("0")` rend bien `0.0` — l'EIA publie de vrais zéros.

### 5.5 Les variations sont CALCULÉES, jamais recopiées

La colonne `Percent Change` **ne mesure pas la même chose d'un tableau à
l'autre** : sur `table1` (bloc stocks) la première porte l'écart à la *semaine
précédente*, sur `table4` elle porte l'écart à *l'an dernier*. Un pourcentage
recopié serait juste dans un tableau et faux dans l'autre, sans qu'aucun test
de forme ne le voie.

**Recoupement là où la colonne est sans ambiguïté** : écart maximal **0,05
point** — exactement la demi-unité du dernier chiffre publié par l'EIA (elle
arrondit à 0,1, nous à 0,01). Le cas limite est `crude_commercial` :
−0,640 / 424,069 = −0,1509 %, servi −0,15 chez nous et −0,2 chez l'EIA. La
tolérance du test est donc **0,051**, et pas « environ ».

**Le recoupement est un TEST, pas une garde d'exécution**, et c'est délibéré.
`/governance` recoupe en production parce que la source a été mesurée
*incohérente* (4 émetteurs sur 20). Ici elle est mesurée *cohérente* : la
garantie se place au niveau où elle a du sens, et si un jour l'EIA change sa
convention, c'est le test qui tombe.

---

## 6. Ce qui n'a pas pu être vérifié, et comment le chantier en tient compte

`api.eia.gov` rend 403 `API_KEY_MISSING` sur tout chemin, **avant** de le
résoudre. Donc :

- les noms de route `petroleum/stoc/wstk` et `petroleum/sum/sndw` viennent de
  la **documentation**, pas d'une mesure. `eia_energy.V2_ROUTE_VERIFIED` vaut
  `False`, un test l'épingle, et le payload le **sert**
  (`seasonal.route_names_verified`) ;
- l'enveloppe `response.data[]` et les noms de paramètres (`facets[series][]`,
  `data[0]`, `sort[0][column]`…) viennent de la documentation. Un test les
  épingle pour qu'un « nettoyage » ne les réécrive pas en `series_id`.

**Ce qui EST vérifié sans clé**, et c'est ce qui rend l'hypothèse tenable :
les **sept identifiants de série**, un par un, sur la fiche publique
`dnav/pet/hist/LeafHandler.ashx?s=<id>&f=W`, dont le titre nomme la série
**et son unité** — contrôles négatifs compris (`WCESTUS1X` et `ZZZZNOTREAL`
rendent une page d'erreur, donc la méthode distingue).

**La géométrie du bloc absorbe l'hypothèse.** `seasonal` est indexé **par
série** : si un nom de route est faux, seules les séries de cette route
sortent `series_unreachable`. Une route sur deux fausse ne fait pas tomber
le bloc, et jamais le reste du payload.

**Deux natures de fixture, et le nom du fichier les sépare** :

- `tests/fixtures/eia/reports.json` — les **octets réels** de `ir.eia.gov`,
  figés par `python -m scripts.extract_eia_fixtures` ;
- `tests/fixtures/eia/api_v2_weekly_stocks_FROM_DOCS.json` — **construite
  depuis la documentation**, avec un champ `_provenance` qui l'écrit en
  majuscules et un test qui vérifie que ce champ y est.

Le jour où une clé existe, c'est **ce fichier-là** qu'il faut remplacer par une
mesure — pas en écrire un second à côté.

---

## 7. Fraîcheur : un calendrier qui s'auto-vérifie, un qui ne le fait pas

**Gaz.** Le fichier écrit sa propre date, littéralement :

```
"Released: September 17, 2026 at 10:30 a.m. (eastern time) for the Week Ending September 11, 2026"
"Next Release: September 24, 2026"
```

Trois faits, aucun déduit : le **jeudi**, **10:30 ET**, et la publication
suivante exactement 7 jours plus tard. C'est la source de fraîcheur la plus
solide du chantier — ni un en-tête HTTP, ni une règle de calendrier
reconstituée comme celle du short interest FINRA, mais la date que l'émetteur
écrit. `released_date`, `released_time_et` et `next_release_date` sont servis.

**Pétrole.** Le WPSR n'écrit pas sa date. Son `Last-Modified` vaut **mercredi
2026-09-16 13:36:17 GMT** sur les trois tableaux, ce qui confirme le **jour**
annoncé.

**L'heure, elle, ne confirme rien : 13:36 GMT = 09:36 ET, soit 54 minutes AVANT
la publication annoncée de 10:30 ET.** Les fichiers sont écrits avant d'être
publiés. D'où la règle : **l'en-tête est relayé tel quel et jamais converti**
en « 10:30 ET », qui serait une heure que personne n'a mesurée. Le même écart
existe côté gaz (13:41 GMT pour 10:30 ET), et il ne se voit là que parce que le
fichier porte les deux.

Les deux rapports portent sur la semaine close le **vendredi** : la donnée a
**5 à 6 jours à sa parution, jusqu'à 12 ou 13 juste avant la suivante**.
`period_end`, `published_at` et `data_age_days` sont tous trois servis.

**La prochaine date du pétrole (R169, 2027-01-02).** Le WPSR n'en écrit aucune :
`next_release` la **déduit**, et le dit (`origin: "rule"`). Mercredi 10:30 ET,
sauf les semaines que la page « Weekly Petroleum Status Report Schedule » de
l'EIA liste en exception (jeudi 12:00 ET, semaines à férié), liste transcrite
dans `docs/sources/eia-wpsr-calendrier-2026-12-19.md`. On sert la **liste** et
pas une règle de fériés, alors que celle-ci la retrouve 12 fois sur 12 (R166,
`docs/phase0/p22-eia-agenda.md`) : au gaz, la même sorte de règle rate 3
exceptions sur 12, toutes décidées hors du calendrier légal (deuil national,
veille de Noël fermée). La règle reste dans un test, comme garde de
transcription. Deux limites servies dans `schedule` : la page vivante rend 403
depuis le poste, la liste vient de la **copie d'archive du 2026-12-19** ; et
au-delà de sa dernière exception (`covers_until`, 2028-01-20), `date` sort
`null` (`schedule_not_transcribed`) au lieu d'être prolongée. À relire chaque
automne. L'instant se lit à New York (`now_utc` de la route, figeable) : une
sortie à l'heure pile est passée.

---

## 8. TTL et cache

| payload | namespace | constante | TTL |
|---|---|---|---|
| rapport pétrole | `eia:wpsr:v1` | `WPSR_CACHE_VERSION` | `eia_petroleum` **6 h** |
| rapport gaz | `eia:ngsr:v1` | `NGSR_CACHE_VERSION` | `eia_gas_storage` **6 h** |
| historique v2 | `eia:seasonal:v1:<série>:<début>` | `SEASONAL_CACHE_VERSION` | `eia_seasonal` **6 h** |

**6 h et pas 7 jours**, pour la raison de `short_interest` et de `cftc_cot` :
le TTL se cale sur la fréquence de **changement**, et le prix de l'écart se
paie exactement au pire moment. Un TTL hebdomadaire écrit le mardi servirait
la semaine périmée pendant tout le mercredi de publication — c'est-à-dire
précisément le jour où elle vient de changer. À 6 h, le retard maximal
au-delà d'une publication est de 6 h, pour 3 requêtes de 0,35 s.

**Trois constantes et non une** : trois payloads de formes différentes ne
partagent pas une version, sinon bumper l'une prétend que les autres ont
changé. Même règle que les trois `*_SHAPE_VERSION` du module risque.

L'identifiant de série **et** la date de début entrent dans la clé du bloc
saisonnier : le jour où la fenêtre glisse d'une année, la clé est neuve **par
construction** — même parade que l'identifiant SDMX dans les clés BCE.

---

## 9. Rattachement au portefeuille, et aucun signal

`portfolio_links` expose le lien **déjà déclaré** dans
`PORTFOLIO_COMMODITY_MAPPING`, exactement comme `cot_positioning` expose
`yahoo_symbol` :

```json
"portfolio_links": [
  {"portfolio_ticker": "EOG",
   "commodities": [{"yahoo_symbol": "CL=F", "label": "WTI"},
                   {"yahoo_symbol": "BZ=F", "label": "Brent"}]}
]
```

**Aucune seconde table à tenir à jour** : le lien *est* le mapping, lu à la
volée. Un test vérifie que chaque symbole servi est bien déclaré là-bas, et que
RIO — adossée aux métaux — **ne sort pas** sur la route pétrole.

**Aucun signal, jamais.** Le champ `no_signal` le dit dans les deux payloads.
Un niveau de stocks n'est pas un avis sur EOG : transformer un écart à la
normale saisonnière en verdict sur un titre demanderait d'abord de calibrer un
seuil transversal, comme la breadth 13F l'a fait avec sa médiane trimestrielle.
C'est un chantier séparé, et rien n'oblige à le faire.

Le COT est un quatrième vocabulaire, distinct d'`ACCUMULATION`, de
`BREADTH_UP` et du short interest. **Les stocks EIA n'en sont pas un
cinquième : ils n'ont aucun vocabulaire, parce qu'ils ne rendent aucun
verdict.**

---

## 10. Outils MCP

Deux de plus. Le compteur passe de **57 à 59** (1 + 29 + 29), épinglé dans
quatre fichiers de test — `test_mcp_socle.py`, `test_mcp_ticker_tools.py`,
`test_mcp_data_tools.py` et `test_portfolio_dca.py`. *Ce chiffre est vrai au
moment où ce document est écrit et faux dès qu'une autre branche merge : le
relire par `grep -c "@server.tool()"`, jamais de mémoire.*

| outil | route |
|---|---|
| `energy_petroleum_status` | `/api/v1/macro/energy/petroleum` |
| `energy_gas_storage` | `/api/v1/macro/energy/gas-storage` |

Descriptions écrites à la main, et un test les traite comme des **garanties** :
elles portent `EIA_API_KEY` et `eia_key_missing` (l'avertissement qu'un agent
ne peut pas déduire), Cushing et ce qu'il est, « mercredi 10:30 ET », « Ne
jamais additionner » pour les composantes Salt/Nonsalt, la fenêtre 5 ans
« GLISSANTE », et « AUCUN SIGNAL ».

---

## 11. Points ouverts

1. **Clé posée et remesurée le 2026-11-28** (`docs/phase0/eia-saisonnier.md`) :
   noms de route, facette et dates vérifiés par recoupement avec l'historique
   public, 7 séries sur 7. Le §6 n'est plus une hypothèse. Reste non mesuré :
   l'en-tête `X-Api-Key` avec une clé valide (la clé n'est pas sur le poste).
2. **Production par bassin (Permian).** Écartée faute de chemin vérifiable.
   À rouvrir avec une clé, en identifiant d'abord ce qui a remplacé le
   *Drilling Productivity Report*.
3. **La fenêtre saisonnière du pétrole n'a pas de référence indépendante.**
   Côté gaz, notre écart reproduit celui de l'EIA à 0,05 point près — un vrai
   recoupement. Côté pétrole, rien ne publie la moyenne : notre fenêtre
   (+/− 7 jours, 5 années, 4 minimum) est un choix documenté, pas un chiffre
   recoupé. Avec une clé, le bon contrôle serait de rejouer la méthode sur les
   séries **gaz** de l'API v2 et de comparer au 5 ans que le CSV publie.
4. **Aucune révision n'est suivie.** L'EIA révise le passé dans le rapport
   suivant, pas dans celui-ci. On sert donc toujours la dernière semaine
   publiée et jamais un historique de nos propres lectures — même arbitrage
   que le `revisionFlag` FINRA, qui a fait renoncer à l'ingestion.
5. **Aucune donnée EU.** Le stockage de gaz européen (AGSI+ de GIE) serait le
   pendant naturel pour un portefeuille en euros, et il a son propre
   enregistrement. Hors périmètre.
6. **D302 (2026-12-31) : la semaine du rapport pétrole vient de la v2, le CSV
   en repli.** `wpsr/table{1,2,4}.csv` rendent 403 depuis le 2026-12-20 (page
   de blocage ; le gaz passe sur le même hôte) ; aucun contournement. La
   semaine, la précédente (7 jours) et celle d'il y a un an (364 jours, l'écart
   que le rapport met lui-même entre ses colonnes) se relisent à date exacte
   dans les historiques que la moyenne 5 ans charge déjà : aucun appel de plus.
   Payload : `origin` (`eia_api_v2` | `wpsr_csv`) ; sur la v2, `published_at`
   vaut `null` (`api_v2_serves_no_release_time`) parce que la v2 ne sert pas
   d'heure de parution et qu'on ne la reconstruit pas, `tables_read` est vide
   et chaque série porte `eia_series_id`. **Restent hors v2** `crude_spr`,
   `total_ex_spr` et `net_imports_total` (`no_v2_series`) : leurs identifiants
   sont à vérifier avec la clé (D302-2), jamais à reconstituer par addition.
   Un rapport muet se dit `eia_refused` (401/403) ou `eia_unreachable` (tout le
   reste), et l'EIA figure dans `sources` de `/health`.
