# D236-2 — le chiffre d'affaires hors US repose sur `Operating Revenue` : juste ?

## La question

Depuis décembre 2026, Yahoo répond une liste VIDE pour `Total Revenue` (D236). Le
chemin Yahoo de `ticker_fundamentals_long` n'a pas perdu son chiffre d'affaires
pour autant : `yf_fundamentals.YF_LINES["revenues"]` porte depuis septembre la
chaîne `("Total Revenue", "Operating Revenue")`, et c'est le repli qui sert
désormais TOUTES les cotations hors US (`AIXA.DE`, relu au MCP le 2026-12-20 à
20:55 UTC : `tag_used: "Operating Revenue"` sur les quatre exercices). Le repli
avait été écrit quand `Total Revenue` répondait 48 fois sur 48 : il n'a jamais été
jugé. Il alimente la marge brute, la rotation de l'actif, le DCF, les multiples
de ventes et le score de Piotroski de chaque titre hors US.

Ce qui est su avant cette mesure : sur les 5 titres du gel de novembre (`EOG`,
`XOM`, `MSFT`, `JPM`, `BKTI`), `Operating Revenue` valait exactement
`Total Revenue`. Cinq titres déjà lus ne jugent rien.

## Protocole — écrit et commité AVANT la lecture

**Référence.** Le chiffre d'affaires annuel que sert le chemin SEC du dépôt
(`xbrl_facts.extract_fundamentals`, concept `revenues`), lu dans l'archive
`companyfacts.zip` du poste (gelée le 2026-11-23). C'est le chiffre publié par
l'émetteur, us-gaap ou ifrs-full.

**Panel, choisi par une règle.** Les 60 premières lignes de
`company_tickers_exchange.json` de la SEC (classées par la SEC), ticker de la
forme `^[A-Z]{1,5}$`, un ticker par CIK, en retirant les titres déjà lus
(gel de novembre de D236 et panel de D71-0 : `EOG`, `XOM`, `MSFT`, `JPM`,
`BKTI`, `RIO`, `TMDX`, `TTAN`, `NAVN`, `RS`, `MPWR`, `KEX`, `ARDX`, `BGL`,
`OXY`, `AXGN`, `ACIW`, `RGLD`, `ADI`, `MATX`, `COLL`). Les émetteurs 20-F du
haut du classement (Taiwan Semi, Novo, Toyota, SAP…) y entrent par cette règle :
ce sont eux qui ressemblent au chemin hors US.

**Cellule.** (titre, exercice) où la SEC sert un chiffre d'affaires annuel ET où
Yahoo sert `Operating Revenue` dans ses comptes annuels, pour une clôture à
7 jours au plus de celle de la SEC, dans la même devise (`financialCurrency` de
Yahoo contre la devise servie par le chemin SEC). Les autres sont comptées à
part, jamais jugées : `yahoo_sans_operating_revenue`, `sec_sans_chiffre`,
`devises_differentes`, `cloture_sans_vis_a_vis`.

**Concordance.** |Yahoo / SEC − 1| ≤ 1 %.

**Critères.**

- **C1** — au moins 95 % des cellules concordent.
- **C2** — parmi les titres dont Yahoo dit le secteur `Financial Services`
  (banques, assurances, cartes), au moins 90 % des cellules concordent, s'il y en
  a au moins 4. Une banque n'a pas de « chiffre d'affaires » au sens d'une
  industrielle : c'est là que les deux définitions peuvent diverger.
- **C3** — au moins 80 % des titres du panel ont `Operating Revenue` servi par
  Yahoo sur au moins un exercice (sinon le repli ne sert presque personne et la
  question est ailleurs).

**Décision, écrite avant.**

- C1 et C2 passent : le repli reste, il est désormais JUGÉ ; la description de
  l'outil et la note de couverture disent que le chiffre d'affaires hors US est
  `Operating Revenue` depuis décembre 2026, avec cette mesure.
- C1 passe, C2 échoue : le repli reste hors secteur financier ; sur une cotation
  `Financial Services`, `revenues` sort vide avec sa raison, jamais une autre
  grandeur sous le même nom.
- C1 échoue : le repli est retiré ; `revenues` sort vide sur le chemin Yahoo,
  `coverage.missing_concepts` le nomme et une note dit pourquoi.
- C3 échoue : rien ne change dans le code, la ligne reste ouverte avec ce
  constat.

Les écarts sont tous listés, titre par titre, et chacun relu avant de conclure ;
aucun critère ne se réécrit après lecture sans le dire.

Rejouer : `python -m scripts.measure_operating_revenue --fetch` (réseau : Yahoo
et l'archive locale) puis `python -m scripts.measure_operating_revenue` (relit
le gel `docs/phase0/chiffre-affaires-operating-revenue.json`).

## Résultat — lu le 2026-12-20 vers 21:20 UTC, critères inchangés

Gel : `docs/phase0/chiffre-affaires-operating-revenue.json` (60 titres).
`Total Revenue` : servi par Yahoo sur **0 titre sur 60** — la panne de D236 dure.

| critère | mesuré | seuil | verdict |
|---|---|---|---|
| C1 — cellules concordantes à 1 % | 189 / 223 = **84,75 %** | 95 % | **échoue** |
| C2 — secteur `Financial Services` | 20 / 36 = 55,56 % | 90 % | échoue |
| C3 — titres où Yahoo sert `Operating Revenue` | 60 / 60 | 80 % | passe |

Non jugés : 4 sans chiffre d'affaires SEC (`SKHY`, `NVS`, `HSBC`, `CYATY`), 1
clôture de Toyota sans vis-à-vis.

**Les 34 écarts, relus un par un** (Yahoo contre SEC, exercice le plus récent) :

- `Operating Revenue` est une AUTRE grandeur que le chiffre publié :
  `V` +27,5 % (revenu brut avant remises aux clients ; Visa publie 40,0 Md$ de
  revenu net pour l'exercice 2025), `PM` +130,9 % (accises comprises ; Philip
  Morris publie 40,6 Md$ de revenu net), `MS` −6,6 % (contre le revenu net
  d'intérêts publié), `AMGN` −4,4 % (ventes de produits seules, hors autres
  revenus), `CVX` −2,4 % (hors autres produits), `BABA` −3,6 %, `META` −1,3 %
  et −1,1 %.
- La référence SEC est elle-même partielle chez `AXP` : 41,3 Md$ sous
  `RevenueFromContractWithCustomerExcludingAssessedTax` pour 72,2 Md$ de revenus
  nets d'intérêts publiés ; Yahoo y est juste. Compter ces 4 cellules justes
  laisse C1 à 193 / 223 = 86,5 %, toujours sous 95 %. Le défaut du chemin SEC
  est inscrit à part (D237).
- `MUFG` : 11,9 billions de yens de « Revenues » déposés contre 7,4 servis par
  Yahoo ; deux définitions de banque, aucune n'est « le chiffre d'affaires ».

**Recoupé avant la panne** (gel de D71-0 du 2026-11-28, où les deux lignes
coexistaient, rejoué par le même script) : `Operating Revenue` différait de
`Total Revenue` de plus de 1 % sur 9 cellules sur 132 — `RS` (Reliance, suivie)
−2,1 à −8,7 %, `OXY` de −12,6 à +7,8 %. Le repli n'était donc juste que par
coïncidence là où les deux lignes se confondent.

## Décision appliquée (celle écrite avant : C1 échoue)

Le repli est retiré : `YF_LINES["revenues"]` ne lit plus que `Total Revenue`.
Sur le chemin Yahoo, `revenues` sort `series: []`, est nommé dans
`coverage.missing_concepts`, et une note de `coverage.notes` dit pourquoi quand
`Operating Revenue` est servi. Forme `v4`.

**Prix, nommé.** Tant que Yahoo ne sert plus `Total Revenue`, aucune cotation hors
US n'a de chiffre d'affaires dans `ticker_fundamentals_long`, ni dans son agrégat
glissant (`period="ttm"`, même table de libellés). Dans `ticker_quality`, relu sur
`AIXA.DE` (détenue) avant le changement : le DuPont (marge nette, rotation de
l'actif), deux critères du Piotroski (marge brute, rotation de l'actif) et le
Beneish lisent `revenues` ; ils passent en `missing_inputs`. Rejoué hors réseau
sur les états réels d'AIXTRON (même script, fixture du dépôt privée de
`Total Revenue`) : DuPont et Beneish `missing_inputs`, Piotroski 5 points sur
**6 critères évalués au lieu de 8**, Altman Z″ inchangé. Chez AIXTRON, le
chiffre retiré était juste (633,2 M€ en 2024, comme le rapport annuel) : on le
perd quand même, parce que rien, sur une cotation hors US, ne dit QUAND il l'est.
Les familles de valorisation (bandes, pairs, coût du capital, DCF) étaient déjà
fermées hors US et ne perdent rien.

Ce que ça ne fait pas : la ligne brute `Total Revenue` de `ticker_fundamentals`
(états de Yahoo tels quels, lus par l'écran) n'est pas touchée ; le BPA et
l'EBITDA bruts non plus ; la surveillance d'une ligne qui disparaît partout
reste à faire (D236-3).
