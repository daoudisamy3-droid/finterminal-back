# Intégration Musaffa — statut Shariah dans FinTerminal

**Destinataire** : la session Claude qui travaillera sur `finterminal-back`.
**Auteur** : session Claude Code du 20/08/2026.
**Objet** : ajouter la conformité Shariah à l'univers, **par recoupement**, sans aspirer Musaffa.

Ce document porte les **mesures** et la **décision**. Il vit dans `docs/phase0/`
conformément à la règle du `CLAUDE.md` (« toute Phase 0 future vit là »).

---

## 0. Résumé exécutif

| Question | Décision |
|---|---|
| Périmètre | **L'intersection `universe` ∩ Musaffa uniquement** — 54 421 symboles mesurés, jamais les 131 463 de Musaffa |
| Stockage | Nouvelle table `shariah_status`, jointe en LEFT JOIN — pas de colonnes sur `universe` |
| Ingestion | `python -m scripts.refresh_shariah`, **manuel**, cadence trimestrielle — pattern `refresh_13f` / `refresh_bulk_facts` |
| À la requête | **Non.** 2,3 s de latence par page + ToS restrictives — le contraire du choix FINRA, pour d'autres raisons |
| Navigateur headless | **Inutile.** La donnée est dans le HTML servi, aucun JS à exécuter |
| Exposition | Filtre `shariah` sur `/screener` + `GET /ticker/{symbol}/shariah` |
| Verdict maison | **Aucun.** On relaie le statut Musaffa, on ne le recalcule ni ne le réinterprète |

---

## 1. Mesures du 20/08/2026

Tout ce qui suit a été mesuré, pas supposé. Les chiffres sont reproductibles.

### 1.1 Musaffa ne demande aucun contournement

| Mesure | Résultat |
|---|---|
| `curl -A "Mozilla/5.0" https://musaffa.com/` | **200**, serveur `envoy`, `x-ssr-cache: HIT` |
| Anti-bot (Cloudflare / Akamai / DataDome) | **aucun challenge** |
| Rendu | Angular SSR — la donnée est dans `<script id="ng-state">` du HTML |
| Poids d'une page | **44 Ko** en brotli (340 Ko brut) |
| Latence médiane | **~2,3 s** |

Conséquence directe : **pas de navigateur headless**, pas de Puppeteer, pas
d'Obscura. Un `httpx.get` + `json.loads` suffit. Toute proposition d'ajouter un
moteur de rendu à ce chantier est à refuser — elle multiplierait le coût par
cent pour zéro donnée supplémentaire.

### 1.2 Le contrat de parsing

Le JSON de `ng-state` porte une clé `stock-overview:<TICKER>` :

```python
state["stock-overview:AAPL"]["stock"] == {
    "id": "AAPL", "name": "Apple Inc",
    "shariahCompliantStatus": "COMPLIANT",
    "exchange": "NASDAQ", "country": "US", "isin": "US0378331005",
    "currency": "USD", "exchangeMarketCap": 4460857.1, "currentPrice": 315.24,
    "musaffaSectorName": "Information Technology", ...
}
state["stock-overview:AAPL"]["compliance"]["shariahCompliantStatus"]  # même valeur
```

**Trois valeurs observées, aucune inventée** : `COMPLIANT`, `NON_COMPLIANT`,
`QUESTIONABLE`. Un quatrième cas existe — la clé est là mais le champ est
absent : c'est une **absence**, pas un statut (cf. §3.2).

`compliance.canViewScreeningReport` vaut `false` en anonyme : le rapport
détaillé (revenus non conformes, ratios, purification) est derrière
l'abonnement. **Hors périmètre de ce chantier** — on n'ingère que le statut.

### 1.3 Le recoupement — le chiffre qui décide de tout

```
universe (delisted = false)      102 208 symboles
tickers Musaffa (28 sitemaps)    131 463 symboles
─────────────────────────────────────────────────
MATCH EXACT                       54 421   (53,2 % de l'univers)
univers non couvert               47 787
Musaffa inutilisé                 77 042   ← ne JAMAIS le télécharger
```

**Les deux référentiels partagent la convention Yahoo.** Un match insensible à
la casse ne rapporte **exactement 0 symbole** de plus : aucune normalisation
n'est nécessaire, et il ne faut pas en écrire une « au cas où » — elle
fabriquerait des faux appariements sans gain mesurable.

Répartition des 54 421 par sitemap Musaffa :

| pays | symboles | pays | symboles |
|---|---:|---|---:|
| germany | 27 394 | australia | 1 238 |
| us | 14 533 | austria | 688 |
| china | 3 497 | france | 554 |
| uk | 2 183 | brazil | 351 |
| canada | 1 768 | *autres* | ~745 |
| india | 1 471 | | |

**L'Allemagne pèse la moitié du chantier et n'apporte presque aucune société
nouvelle.** Les suffixes `.F`, `.SG`, `.BE`, `.MU`, `.DU` de notre univers
(35 466 lignes) sont les cotations secondaires de Francfort, Stuttgart, Berlin,
Munich et Düsseldorf — les mêmes émetteurs, cotés ailleurs. D'où le
séquencement du §5.

Les 47 787 non couverts sont majoritairement des places absentes des sitemaps
Musaffa : Corée (`.KS`), Hong Kong (`.HK`), Malaisie (`.KL`), Japon (`.T`).
Ce n'est pas un défaut d'appariement, c'est une **absence de couverture** — et
elle doit se lire comme telle dans le payload, jamais comme un statut inconnu.

### 1.4 Débit réel

Mesuré : le débit plafonne à **`concurrency / 2,5` req/s** (latence de 2,3 s).
Monter `--rps` sans monter `--concurrency` ne change rien. À `concurrency 8` on
tient ~3,2 req/s.

---

## 2. Décisions d'architecture

### 2.1 Table dédiée, pas de colonnes sur `universe`

`universe` est intégralement régénérée par `refresh_universe.py` depuis
FinanceDatabase. Y ajouter des colonnes d'une **autre source**, à une **autre
cadence**, imposerait à chaque refresh d'univers de préserver un état qui ne
lui appartient pas — et le jour où il ne le fait pas, le statut disparaît sans
qu'aucun test n'échoue.

Le repo a déjà tranché ce cas deux fois : `financial_metrics` et
`thirteenf_breadth` sont des tables séparées, jointes en LEFT JOIN. **Même
pattern, sans exception.**

### 2.2 Ingestion, pas appel à la requête

Le `CLAUDE.md` documente les deux précédents opposés :

- **13F** → ingéré, parce qu'inverser l'index coûterait 8 900 requêtes ;
- **short interest FINRA** → à la demande, parce que l'API est centrée titre et
  répond en 0,87 s.

Musaffa ressemble au premier, **pour des raisons différentes** — et il faut le
dire ainsi plutôt que d'invoquer le mauvais précédent : ce n'est pas
l'inversion d'index qui décide, c'est **2,3 s de latence** (dix fois le budget
d'un endpoint) et des **conditions d'utilisation qui interdisent l'accès
automatisé** (§9). Un appel Musaffa dans le chemin d'une requête utilisateur
multiplierait les deux problèmes par le trafic.

### 2.3 Aucun cache Redis

La lecture se fait sur une colonne indexée de notre propre Postgres, comme le
screener (0,12–0,15 s mesurées). Pas de namespace de cache, donc **pas de
constante de version de forme** à maintenir — la doctrine du bump ne s'applique
qu'aux payloads cachés.

---

## 3. Modèle de données

### 3.1 Table

```python
class ShariahStatus(Base):
    """Statut de conformité Shariah d'un titre, relayé depuis Musaffa.

    Une ligne = un symbole de `universe`. Alimentée exclusivement par
    `scripts/refresh_shariah.py`, en manuel. Aucun calcul, aucun verdict
    maison : le statut est relayé tel que Musaffa le publie.
    """

    __tablename__ = "shariah_status"

    # TOUJOURS le symbole de `universe` qu'on a interrogé — jamais celui rendu
    # par Musaffa (cf. le contrôle de redirection de refresh_shariah).
    symbol = Column(String, primary_key=True)

    status = Column(String, nullable=True, index=True)   # COMPLIANT | NON_COMPLIANT | QUESTIONABLE | NULL
    unavailable_reason = Column(String, nullable=True)   # not_rated | not_covered — jamais renseigné si status l'est

    musaffa_ticker = Column(String, nullable=True)       # audit : ce que Musaffa a répondu
    musaffa_name = Column(String, nullable=True)
    isin = Column(String, nullable=True, index=True)
    musaffa_exchange = Column(String, nullable=True)
    musaffa_country = Column(String, nullable=True)

    source_url = Column(String, nullable=False)
    fetched_at = Column(DateTime(timezone=True), nullable=False, index=True)
```

`isin` n'est pas décoratif : `universe` n'en a pas aujourd'hui, mais c'est la
seule clé qui permettrait un jour de propager un statut d'une cotation primaire
vers ses cotations secondaires allemandes. **Ne pas écrire ce rapprochement
maintenant** — sans ISIN côté univers, il reposerait sur une heuristique de
ticker, exactement le genre d'impression que la doctrine interdit.

### 3.2 `null ≠ 0`, appliqué aux statuts

Trois absences, trois traitements distincts. **Ne jamais les fusionner en un
`"UNKNOWN"` rangé à côté des vrais statuts** — un filtre `status != 'COMPLIANT'`
ramasserait alors des titres dont on ne sait rien.

| cas | `status` | `unavailable_reason` | ligne écrite ? |
|---|---|---|---|
| Musaffa publie un statut | la valeur brute | `NULL` | oui |
| page servie, champ absent | `NULL` | `not_rated` | oui |
| symbole absent de Musaffa (404) | `NULL` | `not_covered` | oui |
| échec réseau / 5xx après retries | — | — | **non**, on retentera |

Les deux lignes négatives sont écrites **à dessein** : sans elles, chaque run
retenterait les mêmes impasses. Un échec réseau, lui, n'est pas une donnée.

### 3.3 Recoupement obligatoire avant écriture

**Si `stock.id` rendu par Musaffa diffère du symbole demandé, la ligne est
rejetée, comptée ET nommée dans les logs.** Musaffa redirige (301) sur
certaines URL ; une redirection vers un autre titre écrirait le statut d'une
société sur le symbole d'une autre. C'est exactement le piège `BCPC` / `BC-PC`
déjà documenté côté FINRA — et il est silencieux, donc il se teste.

---

## 4. `scripts/refresh_shariah.py`

Conventions du repo : docstring et logs en français, `from __future__ import
annotations`, type hints, `X | None`, exécution manuelle uniquement, **jamais
au boot**.

### 4.1 Séparation logique pure / réseau

Comme `xbrl_facts` ou `short_interest` :

- `app/services/shariah.py` — **stdlib pur** : `parse_ng_state(html) -> dict | None`,
  la validation du recoupement, la classification de l'absence. Testable
  offline sur fixture, sans réseau ni mock.
- `scripts/refresh_shariah.py` — le fetch, le limiteur, l'upsert.

Un prototype **déjà testé en réel** existe :
`C:\Users\daoud\musaffa-extractor\musaffa_extract.py` (18 symboles US + 5
indiens, 0 échec). Il écrit un CSV, pas la base : **le porter, pas le copier**.
Sa fonction `parse_page` est le cœur à reprendre tel quel.

### 4.2 Algorithme

```
1. SELECT symbol FROM universe WHERE delisted = false        → 102 208
2. robots.txt → 28 sitemaps → tickers Musaffa                → 131 463  (21 s mesurées)
3. INTERSECTION                                              → 54 421   ← le périmètre
4. retirer les lignes fraîches (fetched_at > now - max_age)
5. fetch, parse, recoupement, rejet nommé
6. upsert par lots de 1000 (UPSERT_BATCH, comme refresh_universe)
```

**Les trois cardinalités de l'étape 3 sont loguées.** C'est le chiffre qui
prouve qu'on n'aspire pas Musaffa ; il doit être visible à chaque run, pas
reconstitué après coup.

### 4.3 CLI

```bash
python -m scripts.refresh_shariah                          # tout le périmètre
python -m scripts.refresh_shariah --countries us,uk,canada # par sitemap Musaffa
python -m scripts.refresh_shariah --max-age-days 90        # défaut : ignore les lignes fraîches
python -m scripts.refresh_shariah --limit 50               # échantillon
python -m scripts.refresh_shariah --dry-run                # cardinalités seules, zéro fetch
```

`--dry-run` n'est pas un confort : c'est le moyen de vérifier le périmètre
**avant** de lancer deux heures de requêtes.

### 4.4 Budget de débit

**Limiteur dédié `MUSAFFA_LIMITER`, jamais `SEC_LIMITER`.** Autre hôte, autre
politique, autre sanction — la règle est déjà écrite pour FINRA, elle
s'applique identiquement ici. Défaut : 3 req/s, `concurrency 8`, retries
exponentiels honorant `Retry-After`.

User-Agent identifiable avec un contact, pas un faux Chrome. Un opérateur qui
peut nous écrire nous écrira ; un opérateur qui ne le peut pas nous bannit.

### 4.5 Garanties (mêmes que `refresh_universe`)

- le parse est validé **avant** toute insertion ; une réponse sans
  `stock-overview` ne produit aucune ligne ;
- l'upsert est idempotent, relançable sans doublon ;
- les valeurs manquantes deviennent `NULL`, **jamais `""` ni `0`** ;
- toute ligne rejetée est comptée **et nommée** dans les logs ;
- un Ctrl-C laisse la base cohérente : la reprise se fait sur `fetched_at`.

---

## 5. Plan de run

| phase | périmètre | symboles | ETA @3,2 req/s | volume |
|---|---|---:|---:|---:|
| 1 | marchés primaires : us, uk, canada, india, australia, france, brazil | ~22 100 | **~1 h 55** | ~970 Mo |
| 2 | china + reste (austria, uae, turkey…) | ~4 900 | ~25 min | ~215 Mo |
| 3 | germany (cotations secondaires) | 27 394 | ~2 h 20 | ~1,2 Go |

**Ne lancer la phase 3 que si le front affiche réellement les lignes
allemandes.** 27 394 requêtes pour des cotations secondaires d'émetteurs déjà
couverts en phase 1 est un coût à justifier par un usage, pas par la
complétude.

---

## 6. Exposition API

### 6.1 Screener — le vrai gain produit

Le filtre « halal » sur un screener multi-pays est ce que la donnée permet de
neuf. Trois points de vigilance, tous déjà documentés dans le `CLAUDE.md` :

1. **LEFT JOIN, jamais INNER.** Reprendre exactement la forme de
   `financial_metrics` dans `app/routes/screener.py` :
   `select_from(Universe).outerjoin(ShariahStatus, ShariahStatus.symbol == Universe.symbol)`.
   Laisser SQLAlchemy inférer le FROM produit un **produit cartésien
   silencieux** — un `SAWarning`, aucune erreur, et un `total` faux.
2. **Un filtre `shariah` actif exclut les `NULL`**, exactement comme les
   filtres financiers. C'est voulu : « montre-moi les titres conformes » ne peut
   pas rendre un titre dont la conformité est inconnue. À documenter, pas à
   contourner.
3. Le total chute fortement au premier filtre : la couverture plafonne à
   **53,2 %** de l'univers. Le dire dans la réponse (`shariah_coverage` ou un
   `snapshot` dédié) plutôt que de laisser l'utilisateur croire à un bug.

Ajouter `shariah_status` aux `LIST_COLUMNS` et la liste des valeurs à
`ScreenerOptions`.

### 6.2 Endpoint ticker

`GET /api/v1/ticker/{symbol}/shariah`

- **Pas de `_require_us_coverage`.** Musaffa couvre 28 pays ; opposer une gate
  US serait servir une justification fausse dans une réponse d'API — le
  précédent FINRA sur le `reason` dit exactement pourquoi ça compte.
- **200, jamais 404, quand le titre n'est pas couvert** : `status: null` +
  `unavailable_reason: "not_covered"`. Ne pas être noté est un fait, pas une
  panne — même traitement que `no_proxy_filed` en gouvernance.
- Famille sans équivalent FMP → forme propre, documentée, comme `governance` et
  `ownership_filings`. Pas de normalizer à écrire.
- `fetched_at` est **dans le payload**. L'âge de la donnée servie doit être
  visible, comme `data_age_days` du short interest.

### 6.3 Front

Un chip de statut (conforme / non conforme / douteux / non couvert), la source
et la date au survol. **Le « non couvert » doit être visuellement distinct du
« non conforme »** — les confondre transformerait une absence de donnée en
accusation.

---

## 7. Fraîcheur et cadence

**Trimestrielle**, calée sur les publications de résultats — un statut bascule
quand un ratio de dette ou un revenu non conforme franchit un seuil, ce qui
n'arrive qu'au dépôt. La règle du `CLAUDE.md` s'applique telle quelle : la
cadence se cale sur la fréquence de **changement**, pas de publication.

`--max-age-days 90` par défaut : un run relancé le lendemain ne refetche rien.

---

## 8. Ce qu'il ne faut pas faire

- ❌ Télécharger les 77 042 tickers Musaffa hors univers, ou les 131 463.
- ❌ Ajouter un navigateur headless — la donnée est dans le HTML.
- ❌ Appeler Musaffa depuis un endpoint, même avec cache.
- ❌ Recalculer ou réinterpréter le statut. **Aucun verdict maison** : on ne
  dispose ni des ratios ni de la méthodologie complète (rapport payant).
- ❌ Fusionner « non noté », « non couvert » et « non conforme ».
- ❌ Écrire une normalisation de ticker — mesurée à zéro gain.
- ❌ Utiliser `SEC_LIMITER`.
- ❌ Mettre le refresh au boot ou en cron sans décision explicite.
- ❌ Exposer un endpoint de dump qui rediffuserait le jeu Musaffa entier.

---

## 9. Point juridique — à trancher par Daoud, pas par un agent

Les [conditions d'utilisation Musaffa](https://musaffa.com/terms-of-use/)
interdisent explicitement l'accès automatisé :

> *"use, launch, develop, or distribute any automated system, including without
> limitation, any spider, robot, cheat utility, **scraper**, or offline reader
> that accesses the Service"*

Les pages sont publiques, listées par Musaffa dans ses propres sitemaps en
`changefreq: daily`, et `robots.txt` n'interdit que `?page=` (qu'on n'utilise
pas). Mais **une clause contractuelle ne se compense pas par un `robots.txt`
permissif.**

Trois options, dans l'ordre de préférence :

1. **Écrire à Musaffa** pour une licence de données B2B avant toute mise en
   production accessible à des tiers. C'est un fournisseur de données : c'est
   leur métier de vendre ça.
2. Usage strictement personnel et interne, débit bas, UA identifiable, pas de
   redistribution.
3. Ne pas faire le chantier.

**Un agent ne tranche pas ce point.** Il implémente une fois l'arbitrage rendu.
En attendant, phase 1 sur un échantillon suffit à valider la chaîne technique.

---

## 10. Découpage et Definition of Done

| PR | contenu | DoD |
|---|---|---|
| `feat(shariah): model + pure parsing` | table, `app/services/shariah.py`, fixture, tests offline | `pytest -m "not network"` vert, aucune ligne réseau dans le service |
| `feat(shariah): refresh script` | `scripts/refresh_shariah.py`, limiteur, upsert | `--dry-run` loge les 3 cardinalités ; run `--limit 50` idempotent (relance = 0 doublon) |
| `feat(screener): shariah filter` | join, filtre, options | un test compare le `total` avec et sans filtre — c'est le contrôle qui attrape le produit cartésien |
| `feat(ticker): shariah endpoint` | route + payload daté | 200 avec `status: null` sur un titre non couvert (ex. un `.KS`) |
| `feat(front): shariah chip` | badge + tooltip source/date | « non couvert » ≠ « non conforme » visuellement |

### Tests attendus (style du repo)

- Pas de `pytest-asyncio` : helper local `def run(coro): return asyncio.run(coro)`.
- Fixture **réelle figée** — le blob `ng-state` d'un titre (33 Ko), pas la page
  complète, et pas de HTML synthétique.
- `test_parse_returns_status_from_fixture` — `COMPLIANT` sur AAPL.
- `test_absent_status_is_none_never_empty_string` — doctrine `null ≠ 0`.
- `test_ticker_mismatch_is_rejected_and_named` — le piège de la redirection.
- `test_screener_total_is_unchanged_without_shariah_filter` — le LEFT JOIN.
- Test réseau marqué `pytestmark = pytest.mark.network`.

**Rappel de la règle de vérification** : ne jamais tronquer la sortie d'un
contrôle entre la mesure et sa lecture. Écrire le run complet dans un fichier,
puis l'interroger.

---

## Annexe — reproduire les mesures du §1.3

```python
import re, httpx, json
UA = {"User-Agent": "musaffa-coverage-check/1.0 (+contact)"}
r = httpx.get("https://musaffa.com/robots.txt", headers=UA, timeout=60)
sitemaps = [u for u in re.findall(r'^\s*Sitemap:\s*(\S+)\s*$', r.text, re.M)
            if re.search(r'-stocks(-\d+)?\.xml$', u)]

tickers = {}
with httpx.Client(headers=UA, timeout=180) as c:
    for u in sitemaps:
        country = re.sub(r'-stocks(-\d+)?\.xml$', '', u.rsplit('/', 1)[-1])
        for m in re.finditer(r'<loc>\s*https://musaffa\.com/stock/([^/<\s]+)/?\s*</loc>',
                             c.get(u).text):
            tickers.setdefault(m.group(1), country)
# 131 463 tickers, 21 s
```

Puis, côté base : `SELECT symbol FROM universe WHERE delisted = false`, et
l'intersection des deux ensembles — **54 421**.
