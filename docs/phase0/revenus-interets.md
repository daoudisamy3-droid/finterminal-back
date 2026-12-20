# D237 — le chiffre d'affaires des émetteurs à intérêts

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de la
mesure.

```
python -m scripts.measure_revenus_interets --fetch   # fige le panel (réseau SEC)
python -m scripts.measure_revenus_interets           # rejoue le jugement
```

`BEFORE` = `2c97297b` — le commit qui fige les critères, **poussé avant toute
lecture**. Gel du panel : `docs/phase0/revenus-interets-brut.json`, jugement :
`docs/phase0/revenus-interets.json`.

## 1. Le symptôme, et la cause lisible dans le code

Relevé à D236-2 le 2026-12-20 : le chemin SEC sert à `AXP` **41,3 Md$** de
chiffre d'affaires 2025 sous `RevenueFromContractWithCustomerExcludingAssessedTax`
quand l'émetteur publie **72,2 Md$** de revenus nets d'intérêts.

La cause n'a demandé aucune lecture réseau. La chaîne de `CONCEPTS["revenues"]`
portait `RevenuesNetOfInterestExpense` **en dernier**, derrière les deux tags de
contrats clients :

```
Revenues, SalesRevenueNet, OperatingRevenue,
RevenueFromContractWithCustomerExcludingAssessedTax,
RevenueFromContractWithCustomerIncludingAssessedTax,
RevenuesNetOfInterestExpense        <- en queue
```

Le premier tag qui couvre un exercice gagne — **priorité sémantique, jamais date
de dépôt**. Le tag des contrats clients l'emportait donc alors qu'il ne couvre
pas les intérêts, qui sont l'essentiel du revenu d'un émetteur de cartes.

## 2. Les critères, écrits avant la lecture

- **Seuil 10 %**, pris dans la ligne de file.
- **Témoin** : un émetteur non financier DOIT sortir `aligne`. Sinon la sonde est
  fausse et **aucune conclusion n'est tirée**.
- **Quatre verdicts** fixés d'avance : `aligne`, `ecart_nir`, `ecart_revenues`
  (qui ne devrait jamais arriver — `Revenues` est en tête de chaîne — et
  signalerait une chaîne cassée), `non_mesurable`.
- **La règle candidate n'est pas « les banques prennent tel tag »** : aucune règle
  publiée ne le dit, et la ligne de file l'interdit explicitement. Elle est
  arithmétique : `RevenuesNetOfInterestExpense` est, par définition us-gaap, le
  total des revenus NET des charges d'intérêts, donc un **sur-ensemble** du revenu
  des contrats clients chez un émetteur à intérêts. Le réordonnancement n'est
  justifié que si, **partout où les deux tags coexistent, NIR ≥ contrats, sans une
  seule exception** — et seulement si **aucun non-financier ne change de valeur**.
- Panel : 13 émetteurs à intérêts, 5 non financiers. Lecture par
  `EDGARService.get_company_facts`, donc par `SEC_LIMITER`.

## 3. Mon témoin a échoué, et c'est ma SONDE qui était fausse

Au premier passage, `XOM` est sorti **`non_mesurable`** au lieu de `aligne`. Mes
critères disent qu'alors aucune conclusion ne se tire. J'ai d'abord cru que mon
panel était mal choisi et j'ai commencé à écrire que le refus était correct.
**C'était faux, et c'est la sonde qu'il fallait corriger, pas le texte.**

Ma sonde appelait `get_company_facts(symbol)`, qui résout le CIK par la table
SEC. Le ticker `XOM` y pointe sur **ExxonMobil Holdings Corporation**
(CIK 2115436), dont `Revenues` porte 8 faits **tous en 10-Q**. Mais le service,
lui, a une **troisième porte** que sa propre docstring décrit : quand le CIK de
la table ne publie aucun compte, il cherche le **CIK déclarant**
(`resolve_reporting_cik`) — `XOM` → **0000034088**, le vrai Exxon, qui sert
**17 exercices**. Vérifié par le chemin du service :
`get_fundamentals_long("XOM")` rend `cik_source.substituted: true` et 17 points
de `revenues`.

Court-circuiter la résolution, c'est **mesurer un autre émetteur**. La sonde
rejoue désormais la porte à l'identique — elle parse, et ne cherche le CIK
déclarant que si la série annuelle est vide, exactement comme le service (le tag
peut exister sans aucun fait annuel, c'est le cas d'`XOM`). Après correction :
**témoin `XOM` = `aligne`**, et les critères sont satisfaits **tels qu'écrits**,
sans substitution décidée après la lecture.

La leçon, qui vaut au-delà de ce chantier : **une sonde qui n'emprunte pas le
chemin du service ne mesure pas le service.** Ici elle a failli produire deux
affirmations fausses — « le panel était mal choisi » et « `XOM` ne sert aucun
exercice annuel » — dont la seconde aurait contredit `back #126`, qui a
précisément réparé ce CIK.

`SYF` reste `non_mesurable` **après** la résolution : `resolve_reporting_cik` ne
retient aucun candidat défendable, ce qui est l'étiquette
`entity_without_xbrl_facts` du service. La cause est au §5, et ce n'est pas un
défaut.

## 4. Ce que la lecture a donné

| symbole | exercice | tag retenu AVANT | servi | publié (NIR) | écart | verdict |
|---|---:|---|---:|---:|---:|---|
| `AXP` | 2025 | contrats clients | 41 304 M$ | 72 229 M$ | **+74,9 %** | `ecart_nir` |
| `SOFI` | 2025 | contrats clients | 619 M$ | 3 613 M$ | **+483,4 %** | `ecart_nir` |
| `BFH` | 2025 | `RevenuesNetOfInterestExpense` | 3 845 M$ | 3 845 M$ | +0,0 % | `aligne` |
| `JPM` | 2025 | `Revenues` | 182 447 M$ | 182 447 M$ | +0,0 % | `aligne` |
| `WFC` `GS` `MS` | 2025 | `RevenuesNetOfInterestExpense` | — | = | +0,0 % | `aligne` |
| `COF` `ALLY` `BAC` `C` | 2025 | `Revenues` | — | pas de NIR | — | `aligne` |
| `AAPL` `KO` `MSFT` `CAT` | 2025-26 | — | — | pas de NIR | — | `aligne` |

**`JPM` est le contrôle le plus utile du lot** : il publie les deux tags, à la
valeur identique (182 447 M$). `Revenues` reste donc en tête sans que rien ne
bouge, ce qui prouve que le réordonnancement ne démonte pas la tête de chaîne.

### La règle candidate tient

**21 exercices où `RevenuesNetOfInterestExpense` et un tag de contrats clients
coexistent, et NIR ≥ contrats 21 fois sur 21 — zéro exception.** Neuf exercices
d'`AXP` (2016-2025), sept de `SOFI` (2019-2025), deux de `BFH`. Une seule
exception aurait suffi à refuser la règle.

### Et la non-régression

**260 points comparés, 17 changent, tous chez `AXP` (10) et `SOFI` (7).** Les
quinze autres émetteurs sortent **identiques au point près** : `COF` 18 points,
`ALLY` 17, `BFH` 18, `JPM` 19, `BAC` 19, `C` 19, `WFC` 10, `GS` 15, `MS` 19,
`AAPL` 20, `KO` 10, `MSFT` 19, `CAT` 19, `XOM` 17.

## 5. Synchrony : le `null` est juste, et on n'y touche pas

`SYF` sort `non_mesurable` et ce n'est **pas** un défaut. Relu sur ses
companyfacts complètes : l'émetteur ne porte **aucun** tag de haut de compte —
ni `Revenues`, ni `RevenuesNetOfInterestExpense`, ni tag de contrats clients. Il
publie la présentation bancaire par composantes : `InterestAndFeeIncomeLoansAndLeases`,
`InterestIncomeOperating`, `InterestIncomeExpenseNet`, `NoninterestIncome`.

Servir un chiffre demanderait de **fabriquer** un total que l'émetteur a
précisément choisi de ne pas publier — exactement ce que la ligne de file
interdit (« ne rien choisir pour une banque sans règle publiée ») et ce que
`xbrl_facts` refuse déjà pour `assets_current` sur un bilan non classé. Le
`null` reste, à juste titre.

## 6. Le correctif

`RevenuesNetOfInterestExpense` passe **avant** les deux tags de contrats
clients, après `Revenues` / `SalesRevenueNet` / `OperatingRevenue`. C'est le
placement le plus conservateur qui corrige le défaut : remonter le tag en tête
de chaîne aurait aussi marché sur ce panel (`JPM` porte les deux à l'identique)
mais n'était pas nécessaire, et une tête de chaîne se change sur une mesure plus
large que dix-sept émetteurs.

`_FUNDAMENTALS_LONG_CACHE_VERSION` **v20 → v21** : le contenu servi change, donc
sans bump `AXP` et `SOFI` auraient gardé leur ancienne valeur pendant les 7 jours
du TTL.

Trois tests dans `tests/test_xbrl_facts.py`, dont la contre-épreuve est faite :
avec la chaîne remisée, `test_revenues_net_of_interest_expense_beats_the_contract_tags`
**échoue**, les deux gardes passent dans les deux cas — c'est leur office.

## 7. Ce qui reste ouvert

- **Le bulk `financial_metrics` n'est pas régénéré** par ce correctif : les ratios
  d'`AXP` et de `SOFI` fondés sur le chiffre d'affaires restent sur l'ancienne
  valeur jusqu'au prochain `python -m scripts.refresh_bulk_facts`, qui est manuel
  et trimestriel. Nommé, pas corrigé.
- **L'étendue n'est pas mesurée hors panel.** Dix-sept émetteurs à intérêts ne
  disent pas combien de déposants sont concernés sur les ~6 900 de l'univers. Le
  comptage transversal demande `companyfacts.zip` (1,41 Go), à télécharger à la
  main depuis le poste — même déblocage que D14-b-2.
- `MUFG`, cité dans la ligne de file (11,9 billions de yens sous `Revenues`
  contre 7,4 chez Yahoo), **n'a pas été lu** : c'est un déposant 20-F en IFRS,
  donc une autre chaîne et une autre question. Reste ouvert.
