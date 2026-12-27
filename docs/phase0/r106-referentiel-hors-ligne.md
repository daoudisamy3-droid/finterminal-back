# R106 — le référentiel d'instruments hors ligne, depuis FinanceDatabase

Lot **P15-3**, section R12. La mesure de la source est **déjà faite** par R105
(`docs/parallele/veille/P15-FinanceDatabase.md`) : MIT, 19/20, données
rafraîchies le 2026-12-13, cron hebdomadaire vérifié sur trois dimanches,
**305 969 lignes** sur sept classes, **ISIN sur 79,6 % des actions**, les six
symboles du portefeuille trouvés avec le bon ISIN.

**Ce lot-ci ne remesure pas la source. Il la BRANCHE.**

## Ce que le dépôt lit déjà, et ce qu'il ne lit pas

`scripts/refresh_universe.py` lit **`database/equities/` en CSV**, par
`raw.githubusercontent.com`, et le paquet pip n'est pas une dépendance — cette
partie-là est déjà juste. Ce qu'il ne lit pas : **les six autres classes**, et
**l'ISIN**.

## Critères, posés le 2026-12-27 AVANT toute lecture des fichiers

### C1 — les `compression/*.bz2` se lisent avec la bibliothèque STANDARD seule

**Prédiction réfutable : `bz2` + `csv` suffisent, zéro paquet ajouté.** C'est la
consigne de la ligne de file, et elle est réfutable : un encodage non-UTF-8, un
dialecte CSV exotique, ou un format qui ne serait pas du CSV compressé la
casseraient. **Le paquet pip reste interdit** — 32 paquets, Polars, et un
conflit `yfinance>=1.6` contre notre épingle `yfinance<0.3`.

### C2 — le poids compressé décide de l'architecture, et je ne le suppose pas

**Prédiction réfutable : le total compressé des sept classes tient sous 50 Mo**,
donc le référentiel peut être téléchargé en une fois par un script de
rafraîchissement, comme l'univers. Réfutable par la mesure : au-delà, il faut
soit filtrer à la source, soit renoncer aux classes les plus lourdes.

**Et la règle que ce lot ne doit pas enfreindre : rien n'est versionné dans le
dépôt.** Le dépôt ne porte pas de données ; il porte des scripts qui vont les
chercher. Un fichier de 300 000 lignes commité serait périmé au premier dimanche.

### C3 — l'ISIN n'existe PAS dans les sept classes

**Prédiction réfutable : l'ISIN est présent sur les actions (79,6 % mesurés par
R105) et ABSENT de la plupart des six autres classes** — un indice n'a pas
d'ISIN, une devise non plus. Réfutable en comptant la colonne dans chaque
fichier. **Ce compte décide de ce que le référentiel peut promettre.**

### C4 — les DEUX corrections de la ligne de file se vérifient avant d'être écrites

1. **`quote_type` est déjà servi.** La page du Parallèle affirme que la
   recherche « n'affiche aucune classe d'actifs ». Prédiction : **inexact.**
   Réfutable en lisant la route et son payload.
2. **Ni contrats à terme ni obligations.** Prédiction : FinanceDatabase n'a pas
   ces deux classes, donc **deux des six classes de R12 restent ouvertes après
   ce lot**, et il faut l'écrire plutôt que de laisser croire que R12 est close.

## La règle de méthode, écrite avant de mesurer

**UN RÉFÉRENTIEL HORS LIGNE PROMET CE QU'IL CONTIENT, PAS CE QU'IL COUVRE.**

305 969 lignes est un nombre flatteur ; il ne dit pas si le titre qu'on cherche
y est, ni si son ISIN y est. Donc :

- **l'ISIN absent sort en `null` avec sa raison nommée**, jamais en chaîne vide —
  c'est la doctrine `null ≠ 0` du dépôt, appliquée à un identifiant ;
- **les classes absentes sont NOMMÉES** dans la réponse, pas tues ;
- **aucun ISIN n'est calculé, deviné ni complété** depuis une autre source : un
  ISIN faux ressemble trait pour trait à un ISIN juste, et sa clé de contrôle ne
  dit que la cohérence, jamais l'identité.

Et les limites, posées d'avance : **aucune installation dans l'environnement du
back**, **aucun `ALTER TABLE` sur une table peuplée sans le go de Daoudi**, et
**la source est interrogée une fois, pas martelée** — on ne mesure pas un
fournisseur en le bombardant.

---

## Résultats, mesurés le 2026-12-27

### C1 — confirmé : `bz2` et `csv` suffisent, zéro paquet

Les **sept** fichiers se décompressent et se lisent en UTF-8 avec la seule
bibliothèque standard. Le paquet pip reste interdit, et les jumeaux `.parquet`
sont écartés : plus petits sur les actions (13,7 Mo contre 19,6) mais ils
coûteraient un paquet de lecture, et l'écart de poids ne paie pas une dépendance.

**Et une précaution inutile, trouvée inutile par la mesure.** J'avais relevé
`csv.field_size_limit` d'avance « au cas où ». Mesuré : le champ le plus long du
lot fait **606 caractères** contre une limite par défaut de **131 072**. La ligne
a été retirée, et un test interdit sa réapparition sans mesure — une précaution
inutile cache le jour où elle deviendrait nécessaire.

### C2 — confirmé : 23,0 Mo, et rien n'est versionné

| fichier | compressé |
| --- | ---: |
| `equities.bz2` | 19 561 890 |
| `funds.bz2` | 1 851 774 |
| `etfs.bz2` | 1 408 394 |
| `indices.bz2` | 1 207 395 |
| `cryptos.bz2` | 61 181 |
| `currencies.bz2` | 44 822 |
| `moneymarkets.bz2` | 20 804 |
| **total** | **24 156 260 = 23,0 Mo** |

Sous les 50 Mo annoncés, donc le référentiel se télécharge en une fois. **Aucun
octet de données n'entre dans le dépôt** : le script va les chercher.

### Le `.bz2` n'est PAS une archive figée — vérifié, et c'était décisif

Comparé **symbole par symbole** aux CSV vivants de `database/`, sur les quatre
classes qui tiennent en un fichier : `moneymarkets` 1 225 = 1 225,
`currencies` 2 516 = 2 516, `cryptos` 6 177 = 6 177, `indices` 82 455 = 82 455 —
**zéro écart dans les deux sens**. Le dossier `compression/` suit la base.

Sans ce contrôle, toute l'architecture reposait sur une supposition.

### Les sept classes, et un compte qui a déjà bougé

| classe | lignes au 2026-12-27 | R105 (au 2026-12-13) | écart |
| --- | ---: | ---: | ---: |
| `equities` | 123 555 | 123 489 | **+66** |
| `indices` | 82 455 | 82 436 | **+19** |
| `funds` | 57 761 | 57 761 | 0 |
| `etfs` | 32 534 | 32 431 | **+103** |
| `cryptos` | 6 177 | 6 111 | **+66** |
| `currencies` | 2 516 | 2 516 | 0 |
| `moneymarkets` | 1 225 | 1 225 | 0 |
| **total** | **306 223** | **305 969** | **+254** |

**Ce n'est pas une divergence, c'est le cron du dimanche.** Les `.bz2` étant à
jour au symbole près, l'écart ne peut venir que de la base elle-même. **Un compte
écrit dans un document se périme** — la leçon de R97, retrouvée par une mesure
indépendante, quatorze jours après.

### C3 — confirmé, et affiné : l'ISIN n'existe que dans DEUX classes

| classe | colonne `isin` | colonne `delisted` |
| --- | --- | --- |
| `equities` | **oui** | **oui** |
| `etfs` | **oui** | **oui** |
| `funds`, `indices`, `cryptos`, `currencies`, `moneymarkets` | **non** | **non** |

La prédiction disait « présent sur les actions, absent de la plupart des six
autres ». Elle est juste, et la mesure ajoute **les ETF**, que la note de R105 ne
mentionnait pas.

### La colonne que le protocole n'avait PAS prévue, et qui change le chiffre

`delisted` n'était dans aucun de mes critères. Elle déplace la mesure :

| | toutes lignes | **vivantes** | **radiées** |
| --- | ---: | ---: | ---: |
| actions, couverture ISIN | 79,6 % | **86,1 %** | **55,5 %** |
| actions, lignes | 123 555 | 97 237 | **26 318 (21,3 %)** |
| ETF, couverture ISIN | 77,2 % | **79,2 %** | **42,0 %** |

**Le « 79,6 % » de R105 mélange les radiées**, et les mélanger coûte 6,5 points.
Un référentiel qui sert les radiées sans le dire répond « ce symbole existe »
pour **26 318 symboles qui ne cotent plus**. La colonne est donc portée par la
table, et elle est **nullable** : quatre classes sur six n'en disent rien, et les
déclarer vivantes serait une affirmation que la source ne fait pas.

### C4 — les deux corrections, vérifiées puis écrites

1. **`quote_type` est déjà servi** — `app/services/yahoo_discovery.py:558` et
   `:568`. L'affirmation de la page du Parallèle (« la recherche n'affiche aucune
   classe d'actifs ») est **inexacte**, et la ligne de file avait raison de le
   soupçonner.
2. **Ni contrats à terme, ni obligations.** `database/` porte sept entrées :
   `equities/`, `etfs/`, `funds/`, `indices.csv`, `cryptos.csv`,
   `currencies.csv`, `moneymarkets.csv`. **Deux des six classes de R12 restent
   donc ouvertes après ce lot**, et c'est inscrit dans le code
   (`CLASSES_ABSENTES_DE_LA_SOURCE`) plutôt que tu.

### Le vrai trou : l'ISIN — et pourquoi la route le refusait

La route `/search` ne refusait pas l'ISIN : elle refusait **sa source**.
`yfinance.Ticker.isin` n'interroge pas Yahoo mais `businessinsider.com` et, faute
du ticker exact, prend la **première ligne** des résultats. Mesuré en R30 :

| symbole | `yfinance` | **référentiel, relu le 2026-12-27** |
| --- | --- | --- |
| `ASML.AS` | ISIN **argentin** | **`NL0010273215`** — Pays-Bas |
| `MC.PA` (LVMH) | ISIN **canadien** | **`FR0000121014`** — France |
| `AIXA.DE` | rien | **`DE000A0WMPJ6`** — Allemagne |
| `RIO.L` | rien | **`GB0007188757`** — Royaume-Uni |

**Les quatre sont justes, et les six du portefeuille aussi.** Ce n'est donc pas le
même arbitrage : on ne comble pas un trou par une source douteuse, **on sert une
source dont la justesse a été vérifiée sur les cas qui avaient disqualifié
l'autre.**

Deux nuances mesurées, toutes deux servies dans le payload :

- **l'ISIN est celui de la COTATION, pas de l'émetteur** — `NVO` rend
  `US6701002056`, l'ADR américain, et non le danois de Novo Nordisk. C'est le bon
  ISIN **du symbole demandé** ;
- **un ISIN peut désigner plusieurs symboles, jamais l'inverse** — `RIO` et
  `RIO.L` partagent `GB0007188757`.

### L'architecture, décidée par la mesure et non d'avance

**Les actions ne sont pas dans la table neuve.** `universe` les porte déjà, avec
leur ISIN (74,54 % mesurés le 2026-11-01), depuis la même source. Les redoubler
donnerait **deux sources de vérité pour les mêmes lignes** — ce que ce dépôt
refuse partout ailleurs — et les deux divergeraient au premier rafraîchissement
décalé, sans qu'aucun test ne le dise.

D'où `instrument_reference` = **les six autres classes, 182 668 lignes**, dont
une seule porte un ISIN : les ETF. Vérifié bout en bout par
`--dry-run` : `"rows_total": 182668`, `source_commit` capté,
`"written": false`.

Et `/search` lit **les deux tables**, `universe` d'abord : une action trouvée
dans sa table de référence l'emporte, la garde ne servant que l'homonyme d'une
autre classe.

### La connexion est rendue avant le travail (D252)

`/search` attend Yahoo. `Depends(get_db)` tiendrait la connexion **jusqu'à la
réponse**, sur une réserve de vingt-cinq — le défaut que D252 a mesuré sur treize
routes. L'ISIN est donc lu **après** l'appel Yahoo, dans un `open_session()` qui
rend la main à la sortie du bloc, et borné aux **symboles rendus**, jamais au
référentiel entier.

Une base injoignable ne fait jamais tomber la recherche : chaque ligne porte
`offline_reference_unavailable` et la réponse Yahoo reste servie — **« je n'ai
pas pu regarder » n'est pas « j'ai regardé et il n'y est pas »**, d'où une
quatrième raison et non la réutilisation d'une des trois.

### Contrôles

- **39 tests**, trois fichiers : lecture pure (15), table et script (12), pose de
  l'ISIN (12).
- **20 défis, 20 tombent** — mais **le dix-septième a d'abord SURVÉCU**, et c'est
  le résultat le plus utile de la série : mon test « un ISIN servi n'a jamais de
  raison à côté de lui » **ne passait que des entrées dont la raison était déjà
  nulle**. Supprimer la garde ne changeait donc rien et le test restait vert.
  **Un test qui n'éprouve que le cas facile ne garde rien.** Corrigé par une
  entrée contradictoire à dessein.
- Les deux fichiers de test qui éprouvaient l'ancienne politique ISIN
  (`test_sectors_discovery.py`, `test_islamic_funds.py`) : **118 verts**, rien
  cassé.

### Ce qui reste ouvert, nommé et non déduit

- **Les contrats à terme et les obligations** : la source ne les a pas. R12 n'est
  pas close.
- **La table est vide tant que le script n'est pas lancé.** `create_all` la crée
  au prochain déploiement, et l'ingestion est **manuelle** : rien ne s'écrit sans
  que Daoudi la lance. 182 668 lignes à écrire, à comparer aux 112 611 de
  `universe`.
- **Aucun outil MCP n'a été ajouté** : `/search` gagne un champ, et le compteur
  d'outils ne bouge pas.
