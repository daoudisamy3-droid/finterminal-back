# R91 — servir ce que filings.xbrl.org couvre, et nommer les trous

R80 (`#1083`, `docs/phase0/filings-xbrl.md`) est une **Phase 0 seule : rien dans
`app/`**. Ce lot sert la donnée. Tout ce que R80 a mesuré est repris tel quel et
**n'est pas remesuré** :

- API JSON:API sur `https://filings.xbrl.org/api`, **sans clé**, et la page
  « about » déclare mot pour mot : « At present, there are no restrictions on the
  ways that the data can be used. » ;
- **le dépôt avoue lui-même ne pas être complet** — « the repository is not
  complete », et **l'Allemagne et l'Irlande ne sont pas collectées** ;
- nos trois lignes mesurées : **RIO 200** (5 dépôts, 2021 à 2025), **AIXA 404**
  (Allemagne), **NVO 200** (24 dépôts) ;
- **la couverture d'un pays peut s'arrêter sans préavis** : la Pologne passe de
  297 dépôts en 2022 à **0** en 2025, le Luxembourg de 62 à 3 ;
- le xBRL-JSON de RIO 2025 pèse **5,4 Mo** : un document ne peut pas être servi,
  seulement lié.

## La borne de structure, connue AVANT d'écrire

**`universe` n'a aucune colonne ISIN** — c'est écrit noir sur blanc dans les
raisons d'écartement de la liste d'exclusion (`gleif_isin_lei`). La route **ne
peut donc pas partir d'un ticker** : il faudrait un `ALTER TABLE` sur une table
peuplée, et le dépôt ne sait pas migrer sans Alembic. C'est l'un des cas qui
demandent un go de Daoudi, donc **ce n'est pas ce lot qui le fera**.

La route part de ce qui identifie vraiment un émetteur européen : son **LEI**, ou
son **ISIN** résolu en LEI. C'est une borne nommée, pas un manque toléré en
silence.

## Critères, posés le 2026-12-27 AVANT toute écriture de code

### C1 — la source répond encore, et les trois lignes n'ont pas bougé

Relecture des trois lignes du gel et de la page « about ».

**Prédiction réfutable : rien n'a changé** — RIO 200, AIXA 404, NVO 200, et
l'Allemagne toujours non collectée. Quatorze jours seulement séparent les deux
lectures. Si l'Allemagne apparaît, c'est le lot entier qui change d'intérêt et ce
sera écrit en tête.

### C2 — TROIS trous distincts, et aucun ne se devine

Un émetteur absent de l'index peut l'être pour trois raisons **qu'il faut ne
jamais confondre** :

1. **son pays n'est pas collecté** (`country_not_collected`) — AIXA, et c'est une
   propriété du dépôt, pas de l'émetteur ;
2. **son pays l'était et ne l'est plus** (`country_coverage_stopped`) — la
   Pologne, avec la dernière année où il a déposé ;
3. **son pays est collecté et lui ne l'est pas** (`issuer_not_indexed`) — le seul
   cas où « on ne sait pas » est la bonne réponse.

**Prédiction réfutable : les trois se tranchent sur la donnée seule**, sans rien
supposer — le préfixe de l'ISIN porte le pays, et l'index porte le compte par pays
et par année. Si une quatrième situation apparaît, elle est nommée plutôt que
rangée dans la plus proche.

### C3 — ce qui est servi tient sous le plafond, et le document n'est jamais servi

**Prédiction réfutable : les cinq dépôts de RIO, servis en métadonnées, tiennent
sous 204 800 octets.** Le xBRL-JSON de 5,4 Mo n'est **jamais** servi : il est
**lié**, avec sa taille annoncée quand elle est connue. Servir un extrait d'un
document de 5,4 Mo serait pire que ne rien servir — un extrait ressemble trait
pour trait à un document complet.

### C4 — une liste vide ne sort JAMAIS sans son compte

`rows_in_window` **à côté de** `rows_available`, et la date du dernier dépôt
indexé. **Une liste vide sans compte veut dire « on ne sait pas », pas « il n'y a
rien »** — c'est la phrase du lot, et c'est ce que la source impose, puisqu'elle
déclare elle-même ne pas être complète.

### C5 — ce qui ne doit pas changer

- **Aucun changement de schéma.** Pas d'`ALTER TABLE`, donc pas de colonne ISIN
  sur `universe` : la borne est nommée, pas franchie.
- **Un limiteur par fournisseur.** `filings.xbrl.org` et GLEIF sont **deux**
  fournisseurs, donc deux limiteurs — jamais celui de la SEC, de FINRA, de la
  CFTC ou de Dartmouth. **Aucune limite n'étant chiffrée par l'un ni par l'autre,
  on reste prudent.**
- **En-tête générique, jamais de coordonnées.** R80 relève que le site « demande
  un contact aux usagers réguliers » et laisse la décision ouverte. **Elle est
  tranchée ici : un nom de client générique, et rien de personnel** — ni adresse,
  ni nom. Un contact n'est pas exigé pour lire, et l'adresse de Daoudi
  n'appartient pas à une requête sortante.
- **Dégradation gracieuse** : source muette → 200, `source: "none"`, raison
  nommée. 404 seulement sur un identifiant mal formé.
- **Aucun test ne touche le réseau** : le gel `docs/phase0/filings-xbrl.json`
  porte déjà les trois lignes et les comptes par pays.

## Règle de décision, écrite avant de mesurer

- **Si C3 est réfuté**, la route se borne davantage (une fenêtre d'années) avant
  d'élargir le plafond. **On borne l'appelant, on ne desserre pas le budget.**
- **Si l'Allemagne est apparue**, le lot est livré quand même mais la mesure est
  écrite en tête : un chiffre de R80 devenu faux est plus instructif qu'un lot.
- **Aucun montant n'est servi.** R80 a mesuré la **présence** des concepts, jamais
  leur exactitude, et aucun recoupement n'a été fait. Servir un chiffre d'affaires
  depuis cette source sans l'avoir recoupé serait exactement la conclusion posée
  avant la mesure que ce dépôt traque.

---

# Mesures — relevé le 2026-12-27

Protocole poussé **avant** toute lecture au commit `e3a23fd3`. Livré par `#PR`.

## Verdict

| | prédiction | résultat |
|---|---|---|
| **C1** | la source répond encore, et les trois lignes n'ont pas bougé | **TENUE** |
| **C2** | les trois trous se tranchent sur la donnée seule | **RÉFUTÉE EN PARTIE** |
| **C3** | ce qui est servi tient sous le plafond | **TENUE** |
| **C4** | une liste vide ne sort jamais sans son compte | **TENUE** |
| **C5** | aucun changement de schéma, deux limiteurs, en-tête générique | **TENUE** |

## C1 — la page est identique À L'OCTET PRÈS

| | R80, 2026-12-13 | ce lot, 2026-12-27 |
|---|---|---|
| `/docs/about`, SHA-256 | `8e90d567…3006` | **`8e90d567…3006`** |
| « no restrictions on the ways that the data can be used » | oui | oui |
| « the repository is not complete » | oui | oui |
| Allemagne et Irlande non collectées | oui | **oui** |
| RIO — dépôts | 5, 2021 à 2025 | **5, 2021 à 2025** |
| NVO — dépôts | 24 | **24** |

Quatorze jours, pas un octet de différence. La prédiction tenait.

## C2 — RÉFUTÉE DEUX FOIS, et les deux fois par la donnée du portefeuille

### 2a. La même absence se lit 404 OU 200 selon le point d'entrée

Mesuré sur AIXTRON SE (`5299004UJ4D51M25LD67`) :

| point d'entrée | statut | octets | corps |
|---|---:|---:|---|
| `GET /api/entities/{lei}` | **404** | 145 | `"Object not found"` |
| `GET /api/filings?filter[entity.identifier]=…` | **200** | 175 | **`"data": []`** |

R80 avait lu le premier et noté « AIXA 404 » ; ce lot lit le second et obtient un
**200 qui ressemble à un succès**. Les deux ont raison sur leur point d'entrée,
et **ni l'un ni l'autre ne dit pourquoi**. C'est la source elle-même qui
démontre qu'un compte sans son état de couverture ne veut rien dire.

### 2b. Le préfixe de l'ISIN NE donne PAS le pays du déposant

Le protocole prédisait que les trous se trancheraient sur la donnée seule, « le
préfixe de l'ISIN portant le pays ». **Faux, et sur notre propre ligne** :

| ligne | ISIN | juridiction GLEIF | pays des dépôts |
|---|---|---|---|
| RIO | **`US7672041008`** | **`GB`** | `GB` ×5 |
| AIXA | `DE000A0WMPJ6` | `DE` | — |

Rio Tinto plc est détenue via un ADR américain. Déduire le pays du préfixe
l'aurait classée américaine, donc « pays absent de l'index », donc **un trou
inventé là où il y a cinq dépôts**. La juridiction vient de GLEIF, qui la publie
(`entity.jurisdiction`), et jamais d'une déduction.

### 2c. Il y a QUATRE trous, pas trois — et le quatrième est nommé

Le protocole en prévoyait trois et exigeait de nommer une quatrième situation
plutôt que de la ranger dans la plus proche. Elle est apparue :

| état | pays | mesure |
|---|---|---|
| `collected` | 19 | AT BE DK ES FI FR GB GR HU IS IT LT MT NL NO PT SE SI SK |
| `country_coverage_stopped` | 7 | CY CZ EE HR LV **PL** RO |
| **`country_coverage_collapsing`** | **2** | **LU** (62 → 3), **UA** (2 624 → 5) |
| `country_not_collected` | 2 | **DE, IE** — déclarés par la source |

L'Ukraine dépose **encore** en 2025 : la déclarer arrêtée serait faux. Et la
ranger avec le Royaume-Uni (548 dépôts) le serait tout autant.

### 2d. LE PIÈGE QUI AURAIT CLASSÉ LES VINGT-HUIT PAYS COMME ARRÊTÉS

Le délai médian entre la clôture d'exercice et l'indexation va de **119 à
137 jours**. Donc **2026 est à zéro ou presque POUR TOUS LES PAYS** :

| pays | 2024 | 2025 | **2026** |
|---|---:|---:|---:|
| GB | 582 | 548 | **167** |
| SE | 349 | 348 | **17** |
| FR | 219 | 181 | **24** |
| LU | 56 | 3 | **0** |

Lire « 2026 = 0 » comme un arrêt de couverture aurait classé **vingt-huit pays
sur vingt-huit** comme arrêtés, Royaume-Uni compris. La dernière année n'est
donc **jamais** jugée, et le payload dit pourquoi
(`last_year_not_judged_reason: "within_median_indexing_delay"`).

## LA BORNE DE STRUCTURE N'EXISTAIT PAS — et je l'avais CITÉE au lieu de la MESURER

Le protocole annonçait que la route ne pourrait pas partir d'un ticker, faute de
colonne ISIN sur `universe`, et renvoyait à la note du dépôt qui l'écrit :

> « `universe` n'a aucune colonne où poser l'ISIN qu'il résoudrait. »

**La colonne existe.** Elle a été ajoutée le 2026-11-01
(`docs/phase0/universe-isin.md`), et la mesure qui l'a posée dit en toutes
lettres que la Phase 0 précédente avait **la moitié de sa phrase fausse** :
l'ISIN n'a jamais demandé un appel par titre, il était dans les 88 CSV que
`refresh_universe` télécharge déjà et jetait.

J'ai donc repris une contrainte **citée** dans un document, écrite avant le lot
qui l'a levée, dans un protocole qui se voulait mesuré — et la source de ma
citation était elle-même le document corrigé par ce lot-là. **Une contrainte
citée n'est pas une contrainte mesurée**, et ici elle aurait coûté la route la
plus utile du lot : Daoudi dispose de tickers, pas de LEI.

Conséquence : `GET /ticker/{symbol}/esef-filings` existe, et résout
`ticker → ISIN → LEI → dépôts`. **Couverture de la colonne : 74,54 %** — un quart
des lignes sort en `symbol_has_no_isin`, nommé. Un ISIN qui désigne **plusieurs**
fiches LEI ne rend **aucun** LEI : servir le premier venu donnerait les dépôts
d'une entité pour une autre, et le payload serait bien formé.

## C3 — rien ne heurte le plafond, et le document n'est JAMAIS servi

| payload | octets |
|---|---:|
| RIO, 5 dépôts | 2 441 |
| NVO, 24 dépôts | 9 790 |
| couverture des 30 pays | **12 253** |
| plafond MCP | 204 800 |

Le xBRL-JSON de RIO 2025 pèse **5,4 Mo** (R80) : chaque ligne porte son lien et
`document_served: false`. Un extrait d'un document de 5,4 Mo ressemble trait pour
trait à un document complet. **Aucun montant n'est servi** — R80 a mesuré la
PRÉSENCE des concepts, jamais leur exactitude.

## LA SOURCE A CESSÉ DE RÉPONDRE PENDANT LE LOT, et c'est la route qui l'a dit

Après **sept** lectures espacées de 2 s, en-tête générique, `filings.xbrl.org`
n'achève plus la poignée de main TLS :

```
ConnectTimeout  _ssl.c:1015: The handshake operation timed out
```

**Je n'ai pas insisté** : on ne mesure pas un fournisseur en le martelant, et
rien ne se contourne. Ce que l'incident montre vaut mieux qu'une mesure de plus :

- la route a rendu **200**, `source: "none"`, `unavailable_reason:
  "source_unreachable"` — pas un 500, pas une liste vide trompeuse ;
- **aucun test du lot ne touche le réseau**, par construction (C5), donc rien
  n'a viré au rouge alors qu'aucune ligne de code n'était fausse. Cette décision,
  prise avant de savoir, s'est payée le jour même ;
- la page « about » se réserve d'imposer des plafonds : le limiteur à 1 req/s et
  la rafale de 2 ne sont pas de la prudence théorique.

## C5 — ce qui n'a pas changé

- **Aucun `ALTER TABLE`**, aucune colonne ajoutée : la colonne `isin` existait.
- **Deux fournisseurs, deux limiteurs** — `ESEF_LIMITER` et `GLEIF_LIMITER`, et
  un test vérifie qu'aucun n'est celui de la SEC ni de FINRA. Aucun des deux
  fournisseurs ne chiffre de plafond, d'où 1 req/s et rafale 2.
- **En-tête générique, aucune coordonnée.** R80 relevait que le site demande un
  contact aux usagers réguliers et laissait la décision ouverte : elle est
  tranchée ici. Un contact n'est pas exigé pour lire, et une adresse personnelle
  n'appartient pas à une requête sortante. Un test interdit `@` dans le module.
- **La clé du LEI est vérifiée, pas sa forme.** `XXXXXXXXXXXXXXXXXXXX` fait vingt
  caractères alphanumériques et passait la première garde : `is_valid_lei`
  contrôle la clé mod-97 d'ISO 17442, comme `app/utils/isin.py` contrôle Luhn.
  Un chiffre interverti n'échoue que là.

## L'OUTIL QUI N'EXISTAIT PAS

`ticker_esef_filings` a d'abord été écrit **après le `return` de `register()`** :
du code mort. Le fichier compile, la suite reste verte, et l'outil n'est pas
enregistré. `list_tools()` l'a dit — **145 attendus, 144 rendus** — exactement ce
que `CLAUDE.md` prescrit depuis que quatre compteurs successifs s'y sont trompés.
Un grep de décorateurs l'aurait compté.

| | avant | après |
|---|---:|---:|
| outils MCP | 142 | **145** |
| dont `ticker_` | 54 | **55** |
| doublons | 0 | **0** |

Dix compteurs épinglés dans onze fichiers, et `test_universe_ingestion.py:200`
reste du **bruit** (des lignes d'univers, pas des outils). Deux tests de doctrine
ont mordu au passage, et les deux avaient raison : `narrow_with` non déclaré, et
`years` non enregistré — repris au lieu d'être renommé, parce qu'il compte
partout **le nombre d'exercices récents servis** et qu'un cinquième sens aurait
demandé un cinquième mot.

## Ce que ce lot ne dit pas

- **La part réellement couverte des sociétés cotées d'un pays.** Les effectifs
  par pays sont des comptes, pas des taux : aucun dénominateur n'est lu.
- **L'exactitude des montants.** Aucun recoupement, donc aucun montant servi.
- **La couverture de la colonne `isin` sur NOS lignes.** Les 74,54 % sont la
  mesure du lot de novembre sur l'univers entier ; ce lot ne l'a pas rejouée.
