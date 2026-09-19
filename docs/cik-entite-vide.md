# Le CIK déclarant derrière une entité vide — décision

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de la
décision. Les mesures qui la justifient sont dans
`docs/phase0/cik-entite-vide.md` ; la règle exécutable et ses constantes vivent
dans `app/services/cik_resolution.py`.

## Le défaut

`company_tickers.json` fait correspondre un ticker à **UN** CIK. Une société
peut en avoir plusieurs — holding, véhicule de financement, entité successeur —
et la table n'en cite qu'un. Mesuré le 2026-09-19 sur les 10 438 tickers de la
table : **534 se résolvent vers un CIK qui dépose bien en `us-gaap` ou
`ifrs-full` mais dont aucun fait ne vient d'un rapport annuel**, dont 474
passent la regex US et atteignaient donc réellement les endpoints.

`XOM` en est l'exemple : CIK 2115436, 10-Q et POSASR seulement, pendant que
vingt exercices d'ExxonMobil vivent sous le CIK 34088. La PR #115 a remplacé le
payload vide par un 404 nommé — exact, honnête, et pas la meilleure réponse
possible.

## Ce qui rendait la substitution dangereuse

Choisir un CIK différent de celui que la SEC publie dans sa propre table ne
produit pas une erreur : il produit **les comptes d'une autre société**,
plausibles, sous le nom du ticker demandé. C'est la pire classe de défaut du
dépôt — un bilan faux ne se remarque pas, contrairement à un bilan absent.

La PR #115 avait mesuré un rapprochement par proximité de nom et l'avait
refusé. Ce chantier le refuse à nouveau, sur une mesure plus dure : **les deux
CIK de `XOM` portent le MÊME `entityName` dans leurs companyfacts (« Exxon
Mobil Corporation »), et ceux de `NVRI` aussi (« ENVIRI CORPORATION »)** — or
les comptes de `NVRI` se contredisent sur 116 points. Une règle de nom, même
stricte, retient donc le mauvais cas et n'apporte rien sur le bon.

## La règle retenue

Une substitution n'est acceptée que si les **quatre** conditions tiennent.

1. **Le CIK de la table ne rend aucune série annuelle.** C'est la gate de la
   PR #115, inchangée : le critère est le payload, pas une liste.
2. **L'index d'entités du full-text SEC attache le ticker EXACT à un autre
   CIK qui dépose un rapport annuel.** Un appel à
   `efts.sec.gov/LATEST/search-index?entityName=<T>&forms=10-K,20-F,40-F`,
   agrégat `entity_filter`, dont chaque clé a la forme
   `NOM  (TIC1, TIC2)  (CIK 0000034088)`. C'est **un champ écrit par la SEC à
   côté du CIK**, pas une comparaison de libellés. Dédupliqué par CIK : une même
   entité y figure sous plusieurs anciens noms.
3. **Les faits XBRL des deux entités ne se contredisent sur AUCUN de leurs
   points communs**, et s'accordent sur au moins **10 montants supérieurs à un
   million** dans une unité de devise. Un point commun est un
   `(taxonomie, tag, unité, début, fin)` présent des deux côtés, chaque côté
   dédupliqué par `filed` le plus récent — la même déduplication que
   `xbrl_facts`, sans laquelle un retraitement passerait pour une
   contradiction.
4. **Un seul candidat passe (3).** Deux jeux de comptes défendables, c'est une
   ambiguïté et pas un choix : on refuse.

À défaut, le **404 `entity_without_xbrl_facts` de la PR #115 reste la sortie**,
et son message dit désormais que l'autre CIK a été cherché — un refus qui
tairait la recherche donnerait envie de la redemander.

### Ce qui prouve la règle

La condition (3) est la seule qui distingue une reprise d'activité d'une
réattribution de ticker, et elle le fait sur des chiffres publiés, pas sur une
ressemblance. Mesuré sur les 23 candidats que l'index nomme :

| ticker | points communs | identiques | contredits | retenu |
|---|---|---|---|---|
| `CLBK` | 344 | 344 | **0** | **oui** |
| `DMRC` | 155 | 155 | **0** | **oui** |
| `XOM` | 138 | 138 | **0** | **oui** |
| `NVRI` | 457 | 341 | 116 | non |
| `RNA` | 112 | 14 | 98 | non |
| `SHOT` | 35 | 0 | 35 | non |
| `BRKH` (et `BRKHU`, `BRKHW`) | 36 | 0 | 36 | non |
| `AKTS` | 1 | 0 | 1 | non |
| 13 autres, dont `GORO`, `OP`, `HYAC`, `MTAL`, `CLBR`, `ELEV` | **0** | 0 | 0 | non |

`XOM` accorde `Assets` au 31/12/2025 à **448 980 M$** des deux côtés, sur 111
montants concordants. `SHOT` l'annonce à **218 190 044 $** d'un côté et
**31 590 964 $** de l'autre : deux sociétés, un ticker réattribué, et douze des
23 candidats sont dans ce cas. **La séparation n'a demandé aucun seuil
arbitraire : 100 % ou rien.**

### Trois discriminants écartés, chacun sur une mesure

- **Le numéro de dossier Exchange Act** (`001-…`), qu'un successeur est censé
  reprendre : aucun des trois vrais cas ne le partage, et le seul partage
  mesuré est `NVRI` — la règle aurait retenu exactement le mauvais.
- **Le `8-K12B`** (avis de successeur) : `GORO` en dépose un aussi. Le
  formulaire prouve une succession, jamais laquelle.
- **La continuité des dates de dépôt** : le précédent porteur d'un ticker
  continue généralement de déposer. Elle laisse passer `GORO`, `OP`, `HYAC`,
  `BRKH`, `MTAL`, `SHOT` et `AKTS`.

Détail et tableaux : `docs/phase0/cik-entite-vide.md` §4.

### Le cas B est hors règle par construction, et c'est une propriété

Un CIK qui ne dépose dans aucune taxonomie exploitable (453 tickers) n'a aucun
fait à recouper : **la preuve vit dans les faits du CIK de la table**, donc une
entité muette ne peut pas être substituée. Ce n'est pas une limite de
commodité, c'est la même exigence lue à l'envers. `GORO` sort ainsi en
`out_of_coverage` à la gate de taxonomie, sans qu'un index soit interrogé.

## La provenance est SERVIE

Un chiffre qui ne dit pas de quelle entité il provient est inutilisable, et le
lecteur ne doit pas avoir à ouvrir le dépôt pour le savoir. `cik_source` est
donc dans le payload de `/fundamentals/long`, **sur tous les émetteurs** — « pas
de substitution » est une information, pas une absence :

```json
"cik_source": {
  "cik": "0000320193",
  "entity_name": "Apple Inc.",
  "origin": "company_tickers_json",
  "substituted": false
}
```

et, sur `XOM` :

```json
"cik_source": {
  "cik": "0000034088",
  "entity_name": "Exxon Mobil Corporation",
  "origin": "sec_entity_index_and_fact_crosscheck",
  "substituted": true,
  "mapped_cik": "0002115436",
  "mapped_entity_name": "Exxon Mobil Corporation",
  "mapped_forms_present": ["10-Q"],
  "rule": "…",
  "evidence": {
    "ticker_attached_by": "sec_edgar_full_text_search_entity_filter",
    "annual_search_forms": ["10-K", "20-F", "40-F"],
    "candidates_named": 1,
    "facts_compared": 138,
    "facts_agreeing": 138,
    "facts_contradicted": 0,
    "monetary_facts_agreeing": 111,
    "monetary_facts_required": 10
  },
  "decision_doc": "docs/cik-entite-vide.md"
}
```

**Les cinq familles qui lisent ce payload le recopient** — `/quality`,
`/cost-of-capital`, `/dcf`, `/shareholder-returns` et `/valuation-bands`
servaient déjà `cik` et `entity_name` ; sans `cik_source`, aucune ne dirait que
le CIK n'est pas celui de la table. Un test vérifie la recopie dans les cinq.

## Versions de cache bumpées

| payload | constante | de | à | pourquoi |
|---|---|---|---|---|
| `fundamentals_long` | `EDGARService._FUNDAMENTALS_LONG_CACHE_VERSION` | `v7` | **`v8`** | forme (`cik_source`) ET contenu (`XOM` passait d'un 404 à vingt exercices) |
| `quality` | `QUALITY_CACHE_VERSION` | `v1` | **`v2`** | `cik_source` recopié |
| `relative_valuation` | `RELATIVE_VALUATION_CACHE_VERSION` | `v1` | **`v2`** | idem |
| `valuation` / `dcf` | `DCF_SHAPE_VERSION` | `v1` | **`v2`** | idem — la constante entre dans la clé de `valuation.py` |

Sans le bump de `fundamentals_long`, un ticker déjà chaud aurait servi l'ancien
refus pendant les 7 jours du TTL — le cas exact de la PR #18.

**La décision de résolution a sa propre clé et son propre cache**
(`edgar:cik_resolution:{SYMBOL}:{CIK de la table}:V1`, TTL `fundamentals`), et
**le négatif y est caché comme le positif** : sans cela, chacun des 531 refus
repaierait son appel à l'index full-text à chaque requête.

**Le CIK de la table est DANS la clé**, et c'est le point à ne pas simplifier :
la décision est prise contre ce CIK-là, et c'est précisément lui qui bouge dans
ce défaut — `XOM` a changé d'entité en 2025. Une clé par symbole seul servirait
pendant 7 jours une substitution justifiée contre un CIK qui n'est plus celui du
ticker. Même raison que l'identifiant SDMX complet dans les clés BCE :
l'invalidation est portée par la clé, pas par le TTL.

## Budget de débit

Tout passe par `SEC_LIMITER`, index full-text compris (`efts.sec.gov` est un
hôte de la SEC avec ses propres quotas, et le dépôt n'y fait pas exception).

Coût ajouté : **zéro appel sur le chemin nominal** — un test verrouille qu'un
émetteur qui sert ses séries ne déclenche aucune résolution. Sur le chemin
d'échec, 1 appel par ticker et par semaine, plus 1 companyfacts pour les 23
tickers à candidat. Plafond de 3 candidats examinés, jamais atteint.

**Une panne de l'index ne devient jamais un 503** : le service renonce, journale
et laisse le refus nommé. Le défaut de départ est un CIK vide, pas une source
indisponible.

## Aucun outil MCP ajouté

Le compteur épinglé dans les quatre fichiers de test ne bouge pas. Deux
descriptions d'outils changent — `ticker_fundamentals_long` annonce désormais la
substitution, sa preuve et le champ `cik_source`, parce qu'une description est
une garantie et que « le refus est toujours 404 » ne serait plus vrai.

## Ce qui reste ouvert

1. ~~**`/filings`, `/governance`, `/ownership-filings`, `/insiders` et
   `/short-interest` lisent toujours le CIK de la table.**~~ **Traité par
   `docs/cik-cinq-familles.md`**, et la Phase 0 réclamée ici a redessiné le
   périmètre : `/filings`, `/governance`, `/filing-alerts` (famille que ce
   point ne listait pas) et `/filings/search` servent désormais l'**union** des
   deux index, CIK par ligne ; `/holders` et `/short-interest` ne dépendent
   d'aucun CIK ; et `/insiders` et `/ownership-filings` sont **refusés sur
   mesure** — ils passent par le mapping d'edgartools, qui résout déjà `XOM` et
   `CLBK` vers le CIK déclarant, et les tiers déposent des DEUX côtés selon la
   date. Le `no_proxy_filed` faux est corrigé.
2. **Le bulk `financial_metrics` n'est pas résolu** : `refresh_bulk_facts.py`
   est centré CIK et ne connaît pas le ticker. Les trois émetteurs substitués y
   restent sans ratios de screener.
3. **Les 453 tickers du cas B** restent hors règle, et la raison est
   structurelle (cf. plus haut).
4. **`RNA` est à re-mesurer** après la prochaine saison de 10-K : c'est une
   scission, pas une réattribution, et son refus d'aujourd'hui (98
   contradictions) ne dit rien de demain.
