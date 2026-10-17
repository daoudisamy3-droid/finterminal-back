# L'intraday HORAIRE de `/ticker/{symbol}/ohlcv` — décision

`CLAUDE.md` n'est pas versionné : **ce fichier est l'exemplaire de référence de
la décision.** Mesures : `docs/phase0/ohlcv-intraday-hourly.md`. Sonde :
`scripts/measure_ohlcv_hourly.py`, **huit sous-mesures nommées** —
`intervalles`, `pas`, `octets`, `quatreh`, `bougie`, `seau4h`, `cache`,
`bords`. **Aucun chiffre de ce document n'est écrit sans la sous-mesure qui le
produit**, et chacun se rejoue :

```
python -m scripts.measure_ohlcv_hourly <sous-mesure> --out <f> [--json <f>]
```

Le point de départ, vérifié **sur les routes servies** le 2026-10-17 :
`/ticker/MPWR/ohlcv?timeframe=1hour` et `/ticker/AAPL/ohlcv?timeframe=4hour`
rendent tous deux `{"symbol":…,"family":"ohlcv","source":"none","data":[]}`.
**FMP est muet sur les deux granularités intraday, aujourd'hui, en
production** — et il l'est par contrat de plan souscrit, pas par panne
passagère. Le lot livre une **jambe yfinance** via `_route_chain` et un bloc
**`partial_candles`** sur les deux intervalles.

**Mesuré un SAMEDI, places fermées**, et c'est la limite centrale de ce
document : aucune barre horaire n'était en cours. Tout verdict sur la bougie EN
COURS est pris sur **horloge injectée** (`bougie`, `seau4h`). C'est le piège
payé le 2026-10-14 — « une garde ne se vérifie pas le jour où elle ne peut pas
mordre » — et §7 liste ce qui reste à tirer un jour de bourse.

---

## Trois chiffres du cadrage que la mesure corrige

Ils sont en tête parce que le dépôt compte cela comme la partie la plus utile
d'un document.

| ce que le cadrage affirme | ce que la mesure dit | sous-mesure |
|---|---|---|
| le critère naïf de vérité rend « **649 faux négatifs sur 5 028 couples**, retard max **5 340 min** » | ces trois chiffres sont **exactement UNE ligne** du tableau — New York, `1h`. Sur le panel entier : **3 593 faux négatifs sur 19 260 couples**, retard maximum **8 220 min** (Tokyo, `2026-09-18T15:00+09:00` → `2026-09-24T09:00+09:00`). L'artefact est donc **plus large** que ce que le cadrage lui prête, et son pire cas n'est pas « un week-end » mais un week-end **plus trois jours fériés japonais** | `pas` M7.c |
| « **2 mutations sur 4** rendent zéro faux négatif, donc un test qui n'épingle que les faux négatifs laisse passer la moitié des mutations » | vrai **sur le seau d'une heure** (`bougie` M4.d). Sur le seau de **4 h**, **1 seule sur 4** : la mutation « date UTC au lieu de l'instant » devient rouge **en faux négatifs** (36), et uniquement sur Sydney. La leçon tient, **sa proportion dépend du seau**, et la dépendance au PANEL revient à 4 h | `seau4h` M8.c |
| p95 de l'écart dernière barre horaire / clôture quotidienne ajustée : **0,3552 %** | **0,3551 %**. Écart d'indice de centile, aucune conséquence — mais c'est le chiffre servi ici | `bords` M6.e |

Et un point du cadrage **confirmé au mot près**, qui méritait de l'être parce
qu'il décide de (ii) : avec `period=1mo`, `partial_candles(bars, "1h", …)` rend
`first`, `last`, `first_unavailable_reason` **et** `last_unavailable_reason`
tous les quatre à `null` (`bords` M6.c). Deux nuls sans raison.

---

## 1. Les trois arbitrages rendus

### (i) `_route_chain`, ni `ROUTING_POLICY` ni branche écrite à la main

**Décidé : la jambe intraday passe par `_route_chain`, ordre `yfinance` puis
`FMP`, et aucune entrée n'est ajoutée à `ROUTING_POLICY`.**

Le fait qui tranche n'est pas la véracité de `source` : c'est le **CONTRAT
D'ERREUR**. `_route` lève 404 ou 503 à l'échec total (`app/routes/ticker.py`,
lignes 186-230 **sur la base `main@06e82bc`** — les numéros de ligne sont
périssables, les symboles ne le sont pas) ; `_route_chain` (ligne 234) porte dans sa
docstring « **Ne lève jamais : data vide + 200 si KO** » et rend, quand toutes
les sources ont échoué :

```python
{"source": "none", "data": [], "symbol": symbol, "family": family}
```

C'est **mot pour mot le contrat servi aujourd'hui** par la branche intraday
écrite à la main, vérifié dans le code (`empty=None` ⇒ `data: []`) et sur les
routes servies. Passer par `_route` changerait un 200 en 404/503 pour tous les
appelants existants ; passer par `_route_chain` ne change **rien** de visible
tant qu'aucune source ne répond, et ajoute une source quand l'une répond. Seul
l'ordre des clés du dict diffère de la branche actuelle, ce qui n'est pas un
contrat en JSON.

`try_sources_chain` ne nomme une source **qu'au succès constaté**, donc
`source` ne peut pas mentir — **à une condition, lue dans le code** :
`app/routing.py:374` fait `if result is not None`, donc une liste **vide est
traitée comme un succès**. Une jambe qui rendrait `[]` ferait couronner
`yfinance` sur une réponse creuse : c'est exactement le défaut que
`tests/test_source_never_lies.py` verrouille, et **ses deux cas d'origine sont
cités dans sa propre docstring** (lignes 13-14) :

```
/ticker/AAPL/ohlcv?timeframe=1hour  {"source":"fmp","data":[]}
/ticker/ZZZZ/ohlcv?timeframe=4hour  {"source":"fmp","data":[]}
```

**Donc chaque jambe lève `DataIncompleteError` sur une liste vide.** Le
précédent est dans la même route, quinze lignes plus haut : `_td_series`
(branche `1day`) le fait déjà, et sa docstring dit pourquoi — « un `None` ne
ferait pas avancer `try_sources` […] on traduit donc l'absence en
`DataIncompleteError`, l'espèce que la chaîne comprend ».

L'ordre **yfinance puis FMP** est celui du plan déjà déclaré pour la famille :
`_US_ROUTING["ohlcv"] = ["yfinance", "fmp", "twelvedata"]` (`app/routing.py:107`),
`_INTL_ROUTING["ohlcv"] = ["yfinance", "twelvedata"]` (ligne 204). Et il est
soutenu par la mesure : yfinance sert `1h` **et** `4h` sans aucune
modification de `YFinanceService.get_history` (`intervalles` M1.a, `quatreh`
M3.a), quand FMP rend `data: []`.

**Aucune entrée n'est ajoutée à `ROUTING_POLICY`**, et la raison est un
précédent écrit noir sur blanc dans le dépôt. `app/config_routing.py`, commentaire
de la famille `news` : « `yfinance.get_news` existe mais n'est pas câblé dans
cette route, et l'écrire ici sans l'y brancher reproduirait exactement le
défaut qu'on referme : **une politique que la route ne suit pas**
(`AUDIT_DATA.md` §4.6) ». Le même audit compte trois familles dans ce cas
(`AUDIT_DATA.md` ligne 265, puis §4.6 ligne 759 : « `ROUTING_POLICY` décrit
trois chaînes que les routes ne suivent pas »), dont deux refermées depuis.

**Précision contre le cadrage, et elle compte pour quiconque relira ce
dossier** : `try_sources_chain` ne lit **jamais** `ROUTING_POLICY`. Il reçoit
une liste `(nom, fetch)` déjà construite ; c'est la **route** qui lit le
dictionnaire (`app/routes/ticker.py:312` pour `quote`, 755 pour les
croissances). Une entrée intraday ajoutée là ne serait donc pas « non lue par
le routeur » : elle serait **non lue par personne**, ce qui est le défaut exact
d'`AUDIT_DATA.md`. La chaîne intraday est construite dans la route, à côté de
sa seule consommatrice.

### (ii) `1hour` gagne le bloc — mais un FAUX VERT se ferme d'abord

**Décidé : `1hour` porte un bloc `partial_candles`, et le refus actuel de
`partial_candles` sur l'horaire est corrigé AVANT, parce que ce n'en est pas
un.**

Trois comportements mesurés pour une même fonction, et ce n'est pas le plus
bruyant qui est le plus grave (`bords` M6.c) :

| entrée | sortie |
|---|---|
| ligne à clé `Date` (forme quotidienne) | **`ValueError: intervalle sans seau : 1h`** |
| vraie ligne intraday (clé `Datetime`), `period=max` | **aucune levée** : `bucket: null`, texte de la règle CALENDAIRE, `unit: "date ISO 8601"`, `first_unavailable_reason` = « profondeur absolue » |
| vraie ligne intraday, **`period=1mo` — le cas courant** | **aucune levée** : `first` et `last` à `null` **avec leurs DEUX raisons à `null`** |

**Ce tableau décrit la BASE `main@06e82bc`, et il faut le dater** : rejouée sur
un arbre où le code de ce lot est appliqué, la même sous-mesure rend un bloc
**corrigé** — `bucket: "seau de 60 minutes, ancré sur l'ouverture de la séance"`,
`unit: "instant ISO 8601, décalage recopié de la ligne"`,
`first_unavailable_reason: "intraday_sans_seau_a_tronquer"`, et la règle servie
cite la prémisse de `pas` M7.a. Vérifié le 2026-10-17 sur les deux états du
module. **Une sortie de sonde qui dépend du code en place doit dire DE QUEL code
elle parle**, sinon la relecture conclut que le document ment.

Le bloc servi sous un intervalle horaire annoncerait donc la **règle
hebdomadaire/mensuelle** — une phrase qui parle de « la bougie de la semaine »
un samedi — avec `unit: "date ISO 8601"` sur une série qui porte des
**instants**, et deux `null` sans raison alors que `last_unavailable_reason`
existe précisément pour que deux `null` ne soient pas indiscernables.

Cause lue dans le code : `_row_day`, `_row_offset` et `_offset_suffix` ne
cherchent que `Date`/`date`, quand l'intraday sert `Datetime` sur les neuf
intervalles mesurés (`intervalles` M1.a). **Le refus dépendait donc du NOM DE
LA COLONNE : c'est un accident, pas une garde** — et l'accident était armé pour
ce lot précis. Ajouter une jambe horaire sans toucher ce module servirait un
**faux vert**, pas une erreur, et un bloc qui dit « rien de partiel » se lit
comme une garantie là où une absence de bloc se voit. C'est le même
raisonnement qui, le 14/10, a fait **conserver** le `ValueError` pour `1d` :
ici il est levé parce qu'une règle existe (§2), pas parce qu'il gênait.

Ce que le bloc coûte : **610 octets, constant sur les 18 lignes mesurées**
(`octets` M2.b), contre **659** pour celui livré par #166 sur le quotidien.

### (iii) `4hour` : jambe yfinance, et AUCUNE agrégation

**Décidé : `4hour` est servi en passant `4h` à `YFinanceService.get_history`.
`ohlcv_intervals` n'est pas touché pour agréger.**

Les faits, dans l'ordre où ils tranchent :

- **`4h` est servi**, 10 barres sur 5 jours, 2 par séance (`quatreh` M3.a).
  **`240m` est MUET** : 0 ligne, **aucune levée**. Et le muet parle, mais pas
  par où on l'écoute — Yahoo répond `Invalid input - interval=240m is not
  supported. Valid intervals: [1m, 2m, 5m, 15m, 30m, 60m, 90m, 1h, 4h, 1d, 5d,
  1wk, 1mo, 3mo]`, que **yfinance journalise au lieu de lever** (capturé sur le
  logger, `quatreh` M3.a). `4h` est dans la liste, `240m` et `3h` n'y sont pas :
  **le vocabulaire est celui de la source.**
- le `4h` servi est **l'agrégation EXACTE de son propre `1h`** : **0 écart OHLC
  sur 40 champs comparés, 10/10 volumes identiques** (`quatreh` M3.c). Il est
  ancré sur l'**ouverture de séance** (09:30 et 13:30 à New York, M3.b).
- agréger demanderait **quatre modifications** de `ohlcv_intervals` (M3.d) :
  `BUCKET_RULES` (où `4h` n'est pas, et `aggregate_records(…, "4h")` lève),
  `bucket_start`/`bucket_end` qui rendent des `date` et **ne savent pas
  exprimer un seau intra-journée**, le regroupement qui se fait par DATE donc
  fondrait les deux seaux d'un jour, et la lecture de `Datetime`. **Pour un
  résultat mesuré identique : aucune raison mesurée de la préférer.**
- les trois ancrages possibles — ouverture de séance, grille locale, grille
  UTC — rendent tous **2 seaux** et une répartition 4/3, mais **pas les mêmes
  seaux** (M3.e). Aucun n'est canonique ; **la source a choisi**, et son choix
  est celui qu'aurait fait l'agrégation.

**L'écart contre un 4 h COTÉ est NON MESURABLE aujourd'hui** : le seul 4 h coté
du dépôt est FMP, muet sur les deux granularités (`quatreh` M3.f). **Aucun
chiffre de substitution n'est servi.** C'est un résultat, pas un échec.

Deux réserves portées dans la décision : une barre de 4 h sur une séance de
6 h 30 est **tronquée à 2 h 30** et rien ne le dit dans la ligne (M3.b) ; et si
le vocabulaire de la source change un jour, `4h` est la **seule** orthographe
qui marche.

---

## 2. La règle de la bougie en cours, et son argument STRUCTUREL

**Règle retenue, identique sur les deux intervalles :**

```
en cours  ⟺  maintenant < début_du_seau + durée_du_seau
```

Le début **et son décalage** sont lus **sur la ligne servie**, recopiés de la
source et jamais déduits (`intervalles` M1.d : `-05:00` sur MPWR, `+09:00` sur
`6525.T`, `+11:00` sur `BHP.AX`). **Aucune table d'heures de clôture**, aucun
appel réseau, aucun nom de place — exactement comme la règle de séance de #166,
dont elle réemploie la propriété : `_offset_suffix` recopie le décalage depuis
l'origine.

### L'argument n'est pas statistique, il est STRUCTUREL

C'est la sous-mesure `pas` qui le porte, et elle ne mesure pas la règle : elle
mesure la **PRÉMISSE** qui la rend sûre.

| intervalle | seau | pas intra-séance | pas MODAL | pas MAX | **pas > seau** | barres/séance |
|---|---:|---:|---:|---:|---:|---|
| `1h` | 60 min | **2 394** sur 359 séances | 60 min | **60 min** | **0** | 7 (NY, Tokyo, Sydney) · 9 (Londres, Francfort) |
| `4h` | 240 min | **479** sur 359 séances | 240 min | **240 min** | **0** | 2 (NY, Tokyo, Sydney) · 3 (Londres, Francfort) |

Panel MPWR, AAPL, `6525.T`, `BHP.AX`, `RIO.L`, `AIXA.DE`, `period=60d`, barres
groupées par **date locale de la place** (`pas` M7.a). Ces chiffres reproduisent
ceux du cadrage à l'unité près.

Le pas intra-séance **ne dépasse jamais la durée du seau**. Donc la dernière
barre d'une séance commence forcément **moins d'une durée de seau avant la
cloche** — sinon la grille aurait émis une barre de plus DANS la séance.
**Le faux négatif est STRUCTURELLEMENT impossible, et l'excès est borné par la
durée du seau** : 60 min en `1h`, 240 min en `4h`, contre **8 à 9 h par séance**
pour la règle de séance de `1day` (`docs/ohlcv-bougie-quotidienne.md`).

**Une séance écourtée raccourcit la dernière barre, donc elle produit un EXCÈS,
jamais un faux négatif — c'est l'inverse du risque qu'on pouvait craindre, et
il faut le dire.** Mesuré sur le seau de 4 h avec une dernière barre ramenée à
150 min, le cas réel de New York (13:30 → cloche de 16:00) : **0 faux négatif,
54 excès** sur les trois places (`seau4h` M8.b). Le seul cas qui produise un
faux négatif est une dernière barre **plus longue** qu'un seau (360 min :
3 faux négatifs) — et il contredirait la prémisse de `pas` M7.a.

### LE RENVERSEMENT, et c'est la mesure qui l'a dit

Le 2026-10-14, la **même famille de règle** appliquée à un seau d'**UN JOUR**
déclarait la barre complète **à chaque instant de la séance** : 0 instant nommé
sur 48. D'où son refus ce jour-là, et le choix d'une règle de SÉANCE pour
`1day`.

Sur un seau d'**UNE HEURE** elle fonctionne, et la raison est structurelle :
**la fin du seau tombe DANS la journée**, et la série porte l'instant, pas
seulement la date. **La conclusion de #166 ne se transportait pas, et c'est la
mesure qui l'a dit** — pas une intuition. Par symétrie, rien n'autorisait à
transporter celle de 1 h vers 4 h : d'où `seau4h`, qui rejoue la MÊME fonction
avec une durée paramétrée (`_regles_duree`), parce qu'une règle réécrite pour un
second cas n'est plus la même règle et que son second compte ne vaudrait rien.

### Les MUTATIONS, et la leçon est sur le COMPTEUR

Seau d'**une heure**, 435 instants injectés, 1 785 couples, trois places
(`bougie` M4.d) :

| règle | faux négatifs | excès |
|---|---:|---:|
| **RETENUE** `maintenant < début + 1 h` | **0** | **0** |
| mutation `<=` au lieu de `<` | 0 | 21 |
| mutation date UTC au lieu de l'instant | 0 | 1 424 |
| mutation décalage de la ligne IGNORÉ | 84 | 1 021 |
| mutation `now.hour` naïf | 96 | 1 021 |

Seau de **4 h**, 363 instants, 438 couples, mêmes places (`seau4h` M8.c) :

| règle | FN NY | excès NY | FN Tokyo | excès Tokyo | FN Sydney | excès Sydney | FN total | excès total |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **RETENUE** `maintenant < début + 4 h` | 0 | 0 | 0 | 0 | 0 | 0 | **0** | **0** |
| `<=` au lieu de `<` | 0 | 2 | 0 | 2 | 0 | 2 | **0** | **6** |
| date UTC au lieu de l'instant | 0 | 50 | 0 | 50 | **36** | 1 | **36** | **101** |
| décalage de la ligne IGNORÉ | **96** | 0 | 0 | 50 | 0 | 50 | **96** | **100** |
| `now.hour` naïf | **96** | 0 | 0 | 50 | **12** | 50 | **108** | **100** |

**Sur le seau d'une heure, 2 mutations sur 4 rendent ZÉRO faux négatif — donc
un test qui n'épingle que les faux négatifs, comme celui de #166, laisse passer
la moitié des mutations.** La leçon du 14/10 était « le **PANEL** peut rendre un
test aveugle » ; celle-ci est « **le COMPTEUR aussi** », et elle est plus
générale : un panel se corrige en ajoutant une place, un compteur manquant ne se
voit nulle part. **Le test du lot épingle les DEUX chiffres, sur les deux
intervalles.**

Et la mesure corrige le cadrage sur un point : à **4 h**, ce n'est plus 2
mutations sur 4 mais **1 seule** (`<=`) qui reste muette en faux négatifs. La
mutation « date UTC » y devient rouge **en faux négatifs, et sur Sydney
seulement** (36) — la place dont la séance traverse minuit UTC. **La dépendance
au panel que le seau d'une heure avait fait disparaître revient à 4 h**, donc
les deux leçons du 14/10 et du 17/10 s'appliquent ensemble, pas l'une à la
place de l'autre.

### Le piège de méthode, chiffré, et la TAUTOLOGIE qu'il révèle

Prendre « la barre bouge encore tant que la barre SUIVANTE n'existe pas » comme
vérité de terrain est **invalide par-dessus la nuit et le week-end**. Mesuré sur
la série à plat (`pas` M7.c) : **3 593 faux négatifs sur 19 260 couples**, part
de 12,9 % en `1h` et de ~38,9 % en `4h`, retard maximum **8 220 min** — un
week-end plus trois jours fériés japonais. **Ces faux négatifs sont tous un
artefact du critère, pas un défaut de la règle** : après la cloche, la barre
suivante n'existe pas pendant des heures et la barre est finale depuis
longtemps. D'où le groupement **par séance** et la borne **variable** de la
dernière barre dans `bougie` M4.b et `seau4h` M8.b.

Corollaire plus gênant, et il porte sur ce que les « 0 faux négatif » prouvent :
sur une barre **intra-séance**, le pas vaut 60 min et la règle lit 60 min, donc
l'accord est vrai **par construction**. **Un « 0 faux négatif » mesuré sur les
barres intra-séance est une TAUTOLOGIE.** La seule barre où la règle peut se
tromper est **la dernière de chaque séance** — exactement celle qu'un appelant
lit en `data[-1]`, et la seule dont la vraie fin n'est pas dans la série. Part
des barres réellement à risque (`pas` M7.d) : **14,29 % en `1h`, 50,00 % en
`4h`**.

---

## 3. Le cache : le SEAU entre dans la clé, et le TTL vaut le seau

**Exposition du chemin yfinance tel quel**, clés **construites en appelant les
fonctions du dépôt** et non récitées (`cache` M5.b) : TTL **86 400 s**
(`1h` n'est pas dans `BUCKET_RULES`, donc il tombe sous `ohlcv_daily`) et clé
datée de la **SÉANCE** — `history_v2_730d_1h_session_2026-10-13`.

Conséquences chiffrées :

- **une seule rotation de clé sur 36 heures** d'horloge balayée par pas de 2 h,
  à 16:00 New York (M5.b) ;
- une série fetchée à 10:00 est donc servie **jusqu'à 16:00 le même jour** ; une
  série fetchée à 16:01 l'est **pendant 24 h** ;
- **jusqu'à 6 barres manquantes** sur une séance de 7, et la dernière barre
  servie diverge de **+1,17 % à +2,26 %** de la vraie clôture (MPWR, séance du
  2026-10-16, `cache` M5.c). **Borne INFÉRIEURE** : la comparaison porte sur des
  clôtures de barres FINALES ; le mouvement intra-barre de la barre figée n'est
  pas mesurable un samedi.

**Décidé : le SEAU entre dans la clé** (`…_bucket_<AAAA-MM-JJTHH>`), TTL
**3 600 s** pour `1h` et **14 400 s** pour `4h`.

**Pourquoi pas un TTL court seul**, et c'est le raisonnement du 11/10 qui tient
ici (M5.d) : TTL 300 s avec la clé à la SÉANCE rend encore **6 barres périmées**
au pire cas, pour **288 fetchs/jour**. La clé reste plus **GROSSIÈRE** que la
granularité du défaut, donc la relecture refige sous la même clé. Mettre le seau
dans la clé rend la clé **aussi fine que le défaut** : la barre de 10:00 ne peut
plus être servie sous la clé de 11:00, quel que soit le TTL.

**LE COÛT, ET IL NE SE MAQUILLE PAS DERRIÈRE #163 :** **+6 fetchs par séance et
par symbole consulté** (7 au lieu de 1, M5.d), quand #163 coûtait **+0,8
fetch/jour**. **L'ordre de grandeur n'est pas le même.** Ce qui le rend
acceptable est que `/ohlcv` est une route **à la demande** : aucun cron ne
l'appelle, la watchlist ne l'emprunte pas. Le coût suit les consultations ; ce
n'est pas un coût de fond. Sur les 11 symboles servis du dépôt, le pire cas
théorique est +66 fetchs/jour **si les 11 sont consultés à chaque heure de
séance**, ce qui n'est pas un profil d'usage mesuré.

La distinction de #163 tient et s'applique : **`last_closed_session_date` en
BORDURE détruit de la donnée, en CLÉ elle ne fait que planifier un re-fetch** —
et c'est le seau qui joue ici ce rôle. Aucune donnée n'est perdue.

**Un détail qui n'en est pas un, lu dans le code livré et pas dans la sonde :**
la clé porte l'**HEURE** (`…_bucket_2026-10-16T13`) sur les deux intervalles,
donc pour `4h` elle est **plus fine que le seau** et tourne **4 fois par
seau** — autrement dit le TTL de 14 400 s **ne mord jamais**, c'est la clé qui
expire l'entrée. Conséquence assumée : `4hour` se recharge à l'heure comme
`1hour`, soit le même +6 fetchs/séance, et **jamais dans le sens dangereux** (on
rafraîchit trop, on ne sert pas vieux). Une clé à la granularité du seau de 4 h
économiserait ces fetchs ; elle n'a pas été mesurée et n'est pas décidée ici.

**Invariant servi : aucune barre FINALE n'est jamais servie périmée.** La barre
EN COURS peut l'être jusqu'à 59 min dans son seau (jusqu'à 239 min en `4h`), **et
le bloc la dit en cours** — c'est la raison d'être du bloc, pas une excuse.

Pour mémoire, le chemin FMP actuel est dormant mais son exposition est réelle
dans le code (M5.a) : namespace `intraday_{interval}`, clé `fmp:INTRADAY_1HOUR:MPWR`
— **ni date ni heure** — TTL 300 s. À la frontière d'une heure, l'entrée survit
jusqu'à 300 s dans le seau suivant, et c'est l'avant-dernière barre qui est
servie comme dernière. Il n'est pas corrigé par ce lot : il ne sert rien.

### Ce que ce lot NE ferme PAS : la DONNÉE reste périmée, seule sa DÉCLARATION est corrigée

**À lire avant de croire le lot complet.** Le correctif porte sur le *verdict* —
plus aucune barre n'est déclarée finale en portant un chiffre non final. Il ne
porte pas sur la *fraîcheur* : sur une place dont les seaux ne se ferment pas sur
la grille de rotation de la clé, la donnée servie peut avoir **jusqu'à 30 minutes
de retard** sur New York, et le payload dit alors « en cours » plutôt que de
servir un chiffre faux. L'excès de déclaration est borné par la durée du seau
**plus** la période de rotation : au pire **90 min en `1h` et 270 min en `4h` sur
New York**, contre 60 et 240 sur une place qui ouvre à l'heure pleine.

**L'option évidente a été mesurée et ÉCARTÉE, et c'est l'arbitrage qui compte :**
faire tourner la clé à la **demi-heure** ramène l'exposition à **zéro** sur New
York — et fait passer la série de **7 à 14 fetchs par séance** et par symbole,
pour une donnée dont le consommateur sait déjà, par le payload, qu'elle peut être
en cours. Doubler le trafic sortant vers la source pour supprimer un excès de
prudence déjà nommé n'a pas été jugé rentable.

**Et une grille plus fine ne fermerait pas le défaut de toute façon** : elle
resterait une grille, et elle ne peut pas coïncider avec une heure d'ouverture
qu'on ne connaît pas **avant** de consulter le cache — une place ouvrant à `:15`
la raterait encore. Fermer réellement l'écart demanderait de faire entrer
l'ouverture de la place dans la clé, donc une seconde lecture (le fuseau, déjà
caché 7 jours) **avant** le cache de la série : chantier à part, non mesuré, et
qui ne se décide pas sans chiffrer ce qu'il coûte au premier appel par symbole.

C'est écrit ici parce que `CLAUDE.md` n'est pas versionné et qu'un docstring se
lit en ouvrant le module : **un résidu connu doit être dans le document de
décision**, sinon il n'existe que pour qui a déjà lu le code.

---

## 4. Les bornes, en octets, et un fait contre-intuitif

Plafond de transport MCP : `PAYLOAD_LIMIT_BYTES = 204 800` (`app/mcp_server.py`).
Les octets sont ceux du corps `JSONResponse`, **et l'encodeur a été validé
contre la route réelle avant d'être appliqué** — 48 135 octets servis contre
48 135 encodés localement sur MPWR `1y`, 24 962 contre 24 962 sur AIXA.DE `6mo`
(`octets` M2.a). La sonde de #151 avait payé 7,2 % pour avoir encodé à la main.

- **octets par bougie : 149,6 (`6525.T`) à 193,8 (AAPL)** (M2.b) — les lignes ne
  pèsent pas toutes pareil, donc la borne n'est pas déduite d'une moyenne ;
- **bloc `partial_candles` : 610 octets**, constant (M2.b) ; celui de #166 en
  fait 659, l'écart tenant au texte de la règle ;
- **borne commune du panel : 5 MOIS**, pire cas **188 099 octets** (AIXA.DE,
  **91,8 %** du plafond). **`6mo` est la première profondeur qui échoue**
  (220 243 octets, AIXA.DE encore) (M2.d) ;
- par symbole, la borne est plus large : **6 mois** sur MPWR, AAPL, RIO.L et
  BHP.AX, **9 mois sur `6525.T`** (187 196 octets) ;
- à profondeur maximale, `730d` sur AIXA.DE pèse **1 248 290 octets = 6,10× le
  plafond** (M2.b).

**L'horaire est la granularité la PLUS COURTE du catalogue** : 5 mois, contre
3 ans en `1day`, 18 ans en `1week` et toute la profondeur publiée en `1month`
(`docs/ohlcv-weekly-monthly.md`).

**ET LE FAIT CONTRE-INTUITIF : `max` n'est PAS le maximum en horaire**
(`intervalles` M1.b). `max` et `2y` rendent **3 487 barres / 729 jours** ;
**`730d` en rend 5 082 / 1 064 jours** ; `731d` rend 0 ligne avec
`"1h data not available … The requested range must be within the last 730
days."`. **La garde de Yahoo porte sur la REQUÊTE, pas sur ce qu'elle
retourne** : une requête acceptée ramène plus que sa fenêtre. Et les intervalles
plus fins que l'heure plafonnent à **60 jours** — le refus à 61 jours nomme
d'ailleurs `15m` alors que la requête portait sur `30m` (M1.c) : Yahoo les traite
comme une seule classe.

---

## 5. Ce que la source sert mal — nommé, et NON transformé

### `auto_adjust` est SANS EFFET en horaire

RIO.L, cotée en **GBp**, `730d` : **6 538 barres**, dont **6 portent un
détachement non nul**, et `auto_adjust=True` / `False` rendent la MÊME série —
**0 clôture différente, écart maximal 0,000000 %** (`bords` M6.a).

Le témoin qui rend cette phrase lisible : **sur la MÊME fenêtre en QUOTIDIEN,
`auto_adjust` déplace 683 clôtures sur 729** (écart maximal 0,1743 %, `bords`
M6.e). Même source, même fenêtre, même titre, **un seul des deux intervalles
bouge**.

Deux conséquences décidées :

1. **aucun défaut GBp ×100 à corriger en horaire** : la source n'ajuste rien à
   cet intervalle. `1h` et `4h` restent hors de `REBUILT_INTERVALS` **avec cette
   raison écrite**, pas par omission. Le correctif du dépôt resterait applicable
   (`Dividends` est sur la ligne horaire) : c'est un arbitrage non rendu, pas un
   empêchement technique ;
2. **`auto_adjust` est dans le namespace de cache pour rien en horaire** : les
   deux clés porteraient un contenu identique. **Nommé, non retiré** — le retirer
   toucherait le namespace partagé avec le quotidien, où il protège réellement
   deux séries de sens opposé.

### La dernière barre horaire n'est PAS la clôture de séance

RIO.L, 729 séances comparées (`bords` M6.e) :

| horaire brut comparé à | médiane | p95 | max |
|---|---:|---:|---:|
| la clôture quotidienne **BRUTE** | **0,1030 %** | 0,3111 % | 1,1817 % |
| la clôture quotidienne **AJUSTÉE** (ce que `/ohlcv` sert) | **0,1320 %** | 0,3551 % | 1,1612 % |

**Deux causes s'empilent** — la barre de clôture (enchère) que la série horaire
ne porte pas, ET l'ajustement du quotidien servi — **et sur cette ligne c'est la
première qui domine** : l'ajustement n'ajoute que ~0,03 point de médiane.

**Réserve obligatoire** : l'effet d'ajustement est artificiellement petit sur
RIO.L **à cause du défaut GBp ×100 que le dépôt documente déjà**
(`docs/pence-total-return.md`). **Cette répartition entre les deux causes n'est
donc pas transportable sur une ligne non sous-unitaire** et devra être remesurée
ailleurs.

Pour mémoire, l'écart entre l'horaire et le `1day` **servi** est d'un autre
ordre sur les lignes ajustées : médiane 0,73 % (MPWR), 1,13 % (`6525.T`),
**4,22 % (BHP.AX)**, jusqu'à 8,93 % (`bougie` M4.a). **L'horaire est un PRIX, le
`1day` servi est un RENDEMENT TOTAL reconstruit** ; les servir sous le même
`family: "ohlcv"` et le même nom de champ `Close` sans le dire reproduirait la
classe de défaut que `docs/pence-total-return.md` a fermée.

### Volume nul au bord gauche de chaque séance, hors US

Première barre de séance à `Volume: 0`, compté sur toute la profondeur servie
(`bords` M6.d) :

| symbole | place | séances | 1re barre à V=0 | part |
|---|---|---:|---:|---:|
| AIXA.DE | Francfort | 730 | **680** | **93,2 %** |
| BHP.AX | Sydney | 729 | **665** | **91,2 %** |
| `6525.T` | Tokyo | 484 | **397** | **82,0 %** |
| RIO.L | Londres | 730 | **456** | **62,5 %** |
| MPWR / AAPL | New York | 730 | **0** | **0,0 %** |

Et **la même barre change de volume selon la profondeur demandée** :
`BHP.AX 2026-09-16T15:00+10:00` vaut **0** en tête de fenêtre `1mo` et
**477 782** au milieu de `730d` (M6.d, et c'est ce qui explique les +5 octets du
contrôle de découpe de M2.d).

**Décision : on NE transforme PAS.** La ligne sort de la source inchangée,
parce qu'on ne sait pas distinguer un vrai zéro d'un inconnu, et que réécrire en
`null` serait **sa propre décision avec sa propre mesure**. Le fait est **nommé
dans les deux textes servis**, et **aucun champ n'est inventé**. Il reste un
point **OUVERT avec son taux** : un consommateur qui pondère par le volume (VWAP
horaire, profil de volume) perd la barre d'ouverture, souvent l'une des plus
chargées.

### La pause déjeuner de Tokyo n'apparaît pas

**0 trou > 60 min** sur `6525.T`, sur toute la profondeur servie (`quatreh`
M3.e) : les barres vont de 60 en 60 min de 09:00 à 15:00. Un seau de 4 h ancré
sur l'ouverture y contient donc une barre qui couvre une période sans cotation.
C'est aussi ce compte-là qui **autorise** la définition de vérité de `bougie`
M4.b : s'il existait des trous intra-séance, la barre suivante ne marquerait pas
la fin du seau courant.

---

## 6. AUCUN bump de version de forme, et la raison

Vérifié par lecture du source (`inspect.getsource`, pas un grep de fichier) sur
`_route` **et** sur `get_ohlcv` (`bords` M6.b) : ni `cache.get`, ni `cache.set`,
ni `build_key`, ni `SHAPE_VERSION`. Et il n'existe **aucune** constante
`*_SHAPE_VERSION` pour cette famille dans `app/`.

**`/ohlcv` n'écrit dans AUCUN cache de payload.** Ce qui est caché, c'est la
**SÉRIE**, dans les services (`YFinanceService._get_or_fetch`), et son
invalidation est **structurelle** : la clé change (§3). Le bloc `partial_candles`
est reconstruit à chaque appel depuis la série, donc aucune entrée de cache ne
porte l'ancienne forme.

**La doctrine du bump protège un CACHE ; il n'y en a pas ici.** C'est écrit pour
que personne ne « répare » l'absence de bump — l'ajouter créerait une constante
qui n'entre dans aucune clé, c'est-à-dire exactement la version *documentaire*
que le dépôt distingue déjà des versions *protectrices*.

---

## 7. Ce qui n'est PAS mesuré — nommé, sans être comblé

| non mesuré | pourquoi, et ce que ça décide |
|---|---|
| **à quel instant la source FIGE la barre en cours** | **c'est le trou le plus grave** : si ce délai dépassait la durée du seau, l'argument de §2 s'effondrerait et la règle rendrait des faux négatifs sur **toutes** les barres, pas seulement sur les séances écourtées. **Sans borne supérieure mesurée**, exactement comme pour le quotidien : la sonde `fige` de `scripts/measure_ohlcv_daily_partial_candle.py` **n'a jamais été tirée dans sa fenêtre** (15:50 → 16:40 New York, un jour de bourse) |
| **l'amplitude intra-seau d'une barre horaire en cours** | la borne de l'erreur qu'un consommateur avale en lisant `data[-1]`. Non mesurable un samedi, places fermées |
| **la durée réelle de la dernière barre d'une séance écourtée** | demande une séance écourtée **EN COURS**. Les trois bornes de `seau4h` M8.b l'encadrent (150 / 240 / 360 min), elles ne la mesurent pas. Séances non modales comptées : 7/730 à New York, 14/484 à Tokyo, 11/729 à Sydney (`bougie` M4.c) |
| **l'écart contre un 4 h COTÉ** | FMP est muet sur les deux granularités intraday, vérifié sur les routes servies (`quatreh` M3.f). **NON MESURABLE aujourd'hui, et aucun chiffre de substitution n'est servi** |
| **le comportement du cache Redis réel** | pas de `REDIS_URL` en local. Les clés sont **CONSTRUITES** en appelant les fonctions du dépôt et l'exposition est chiffrée **par l'horloge** (`cache` M5) — **jamais observée** |
| **un changement d'heure en direct** | la série en porte deux (`-05:00` → `-04:00`, `+00:00` → `+01:00`, `intervalles` M1.d), mais aucun n'a été observé **pendant** qu'il se produisait |
| **qu'une barre horaire en cours bouge entre deux lectures** | l'analogue horaire de la sonde de figeage du 14/10 : samedi, places fermées (`bougie` M4.g n° 1) |
| **la latence d'une jambe horaire** | aucun appel n'a été chronométré. La sonde mesure des octets et des règles, pas des temps |

**Deux de ces trous se referment le même jour de bourse**, et c'est la seule
chose à planifier : tirer la sonde de figeage entre 15:50 et 16:40 à New York
donne à la fois l'instant de figeage et l'amplitude intra-seau. Le troisième
demande une séance **écourtée** : prochaines occurrences connues du panel,
Thanksgiving et la veille de Noël.
