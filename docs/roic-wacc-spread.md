# L'écart ROIC − WACC — la décision

**2026-10-04.** Mesures : `docs/phase0/roic-wacc-spread.md`.
Sonde : `scripts/measure_roic_wacc_spread.py`.

Cette note dit **ce qui est servi**, **les deux bases étiquetées**, **les refus
et leur précédence**, et **pourquoi l'écart n'est pas un faux**. Elle ne dit
rien d'un titre.

---

## D0. L'écart EST servi, et il l'est parce qu'il est mesuré comparable

`GET /api/v1/ticker/{sym}/cost-of-capital` → `value_creation_spread`, et donc
aussi `GET /api/v1/ticker/{sym}/dcf` → `data.cost_of_capital.value_creation_spread`
(le payload embarque le bloc complet ; le front n'appelle que `/dcf`).

Le chemin passe par `app/services/dcf.py` et **non** par
`app/services/quality_scores.py`. Vérifié avant d'être suivi : `dcf.py` importe
déjà `quality_scores as qs`, construit déjà `qs._Series(fundamentals)`, résout
déjà le même exercice par la même expression, porte déjà la même garde
`classified`, et **tient le WACC**. Le ROIC n'y est donc **pas recopié** :
`qs.roic(series, year, classified)` est **appelé**. Un ROIC recalculé à côté
d'un ROIC servi est la faute que ce chemin évite.

Conséquence verrouillée par un test : le ROIC servi dans l'écart est, **au
dernier bit**, celui que `/quality` affiche sur le même exercice. Un lecteur
qui voit 87,39 % dans l'onglet Qualité et un écart dans l'onglet Valorisation
peut refaire la soustraction et retomber exactement sur le nombre servi.

**Ce qui autorise la soustraction est mesuré** (§3 et §4 de la mesure) :

- **même taux d'impôt effectif, au dernier chiffre, 4/4** sur les émetteurs qui
  portent les deux jambes ;
- **même exercice, 4/4** ; **même devise, 4/4** ;
- **même refus** quand le bilan n'est pas classé : `not_applicable` /
  `not_applicable_to_unclassified_balance_sheet` **des deux côtés**.

Et ce n'est pas une coïncidence de quatre nombres : `dcf.effective_tax_rate`
**importe** `TAX_RATE_FLOOR` et `TAX_RATE_CAP` de `quality_scores`
(`is` vérifié dans la sonde) et refait `income_tax / pretax_income` écrêté à
[0 ; 0,5], avec le même refus sur un résultat avant impôt ≤ 0. C'est le même
calcul écrit deux fois, pas deux calculs qui se ressemblent.

---

## D1. Les DEUX BASES sont étiquetées, pas corrigées

L'asymétrie résiduelle est réelle et elle est **dans le payload**, champ
`bases`, pas en note de bas de page :

| | ROIC | WACC |
|---|---|---|
| base du capital | **comptable**, soldes de **clôture** : `stockholders_equity + long_term_debt + current_debt − cash_and_equivalents` | fonds propres à la **valeur de marché** (cours × actions), dette à la valeur **comptable** |
| base de temps | rendement de l'**exercice écoulé et clos** | coût **spot** : souverain 10 ans **du jour**, cours **du jour** |

`bases.asymmetry_handling = "labeled_not_corrected"`.

**Pourquoi ne pas corriger.** Retraiter le capital investi à la valeur de
marché ajouterait une estimation non mesurée au cœur du chiffre, et ce dépôt a
retiré trois pourcentages le 2026-10-04 pour précisément ce motif
(`docs/working-capital-mesure-absente.md`). C'est aussi la convention
praticienne — Damodaran calcule le même écart de la même façon — mais **la
convention ne dispense pas de l'écrire** : un lecteur qui ne la connaît pas ne
peut pas la déduire du nombre, et c'est exactement ce nombre qu'il croira sans
vérifier.

L'ampleur de l'écart que cette asymétrie introduit **n'est pas mesurée et n'est
pas servie** : elle exigerait une valeur de marché du capital investi par
émetteur, qui n'existe nulle part. Le champ dit au lecteur où il est.

---

## D2. L'écart sort avec sa SENSIBILITÉ, et toute la sensibilité est d'un côté

Doctrine du dépôt : toute valeur dérivée de la prime de risque sort avec sa
sensibilité à ±1 point. L'écart la dérive de `wacc.sensitivity`, déjà servie.

`sensitivity.roic_invariant_to_premium = true`, et c'est le fait utile : **le
ROIC est un rendement lu dans des comptes clos et ne bouge pas d'un bit quand
la prime bouge.** L'écart se déplace donc exactement de l'opposé du WACC — une
prime plus haute fait un coût plus haut, donc un écart plus bas, d'autant de
points. Chaque cellule sert sa jambe WACC, sa jambe ROIC et leur différence,
**non arrondies**, pour que la soustraction se refasse sur les nombres servis.

---

## D3. L'UNITÉ : des POINTS, jamais des pourcents

`unit = "percentage_points"`.

`value` reste une **fraction**, dans la même base que `roic` et `wacc`, pour
que la soustraction se refasse à l'œil sur les deux nombres servis à côté — et
`value` est **la différence exacte**, non arrondie : ni `roic` ni `wacc` ne le
sont, et un arrondi à six décimales rendrait l'identité fausse au septième
chiffre sans rien gagner à l'écran.

C'est la convention déjà en place pour
`reverse_dcf.history_comparison.gaps_in_points`, que le front rend avec son
unité `points` (« +6,94 pt »). `0,0694` se lit **6,94 points**. L'écrire
« 6,94 % » en ferait un taux qui ne rapporte rien à rien : c'est la classe de
défaut du taux de rotation (#146) et de la capitalisation en sous-unité.

---

## D4. Les REFUS, et leur PRÉCÉDENCE servie

Quatre refus, tous **nommés**, jamais `0.0`, jamais un tiret nu, jamais un 500 :

| statut | raison | ce qu'elle dit |
|---|---|---|
| `not_applicable` | `not_applicable_to_unclassified_balance_sheet` | banque, assureur : il n'y a ni ROIC ni WACC à comparer. `missing_legs` reste **vide** — rien ne manque, le calcul est hors sujet |
| `missing_inputs` | `roic_unavailable` | la jambe **mesurée** manque |
| `missing_inputs` | `wacc_unavailable` | la jambe **modélisée** manque |
| `undefined` | `fiscal_year_mismatch` | les deux jambes existent mais ne portent pas sur le même exercice |

Les statuts sont disjoints et mènent à deux endroits différents :
`missing_inputs` envoie chercher une donnée, `undefined` dit que la
soustraction n'a pas de sens.

**La précédence est un CHAMP**, `reason_precedence =
"not_applicable_outranks_data_absence_outranks_fiscal_year_mismatch"`, servi
même au chemin heureux. Raison : plusieurs refus peuvent s'appliquer ensemble
et **rien ne disait lequel sort** — c'est ce que #147 a corrigé avec
`reason_precedence = "data_absence_outranks_flow_decision"`.

L'ordre, et pourquoi :

1. **le bilan non classé d'abord** — c'est le seul refus que les deux endpoints
   partagent mot pour mot ;
2. **puis l'absence d'une jambe** — servir `fiscal_year_mismatch` sur une jambe
   manquante laisserait croire qu'aligner les exercices ferait apparaître
   l'écart, alors qu'il n'y a rien à aligner ;
3. **puis la divergence d'exercice.**

Et comme `reason` n'en sert qu'une, **rien n'est perdu** : `missing_legs` nomme
les deux jambes quand les deux manquent.

**Il n'y a pas de refus `currency_mismatch`**, et c'est délibéré : les deux
jambes lisent `fundamentals["currency"]` au même endroit, une seule fois, donc
un tel refus serait inatteignable par construction — et une raison
inatteignable se lit comme une garantie. Le payload sert `currency` et
`bases.shared.currency_is_single_sourced`.

### La garde `fiscal_year_mismatch` est un TRIPWIRE, et il faut le dire

Mesurée satisfaite **4/4** aujourd'hui, et pas par chance : les deux endpoints
résolvent l'exercice par la même expression écrite à deux endroits. Sur une
même série, elles ne peuvent pas différer — donc **appelée depuis
`build_cost_of_capital`, la garde ne filtre rien.**

Elle est posée quand même, et pour deux raisons nommées :

- elle **casse** le jour où l'une des deux expressions change d'ancrage ;
- la divergence qu'elle ne peut **pas** voir est celle des **deux caches
  indépendants** de `/quality` et `/cost-of-capital`. C'est pour celle-là que
  `roic_fiscal_year` est **servi** : le payload ne peut pas l'empêcher, un
  lecteur peut la constater.

Même raisonnement que la garde de devise de #147, qui n'arrêtait rien le jour
où elle a été posée.

---

## D5. La LIMITE est servie, pas tue

**Couverture mesurée : 28,6 % du panel de référence (4/14)**, contre 64,3 %
pour le ROIC seul et 42,9 % pour le WACC seul. **Structurellement nulle hors
US : 0 des 5 cotations hors US du panel.**

Ce n'est pas un trou de données, c'est une gate : `/quality` est sorti de la
gate US le 18/09 et sert le ROIC sur 5/5 des cotations hors US, tandis que
`/cost-of-capital` et `/dcf` appellent tous deux `_require_us_coverage` et les
refusent en 404 (« ces blocs exigent dix exercices au moins et un nombre
d'actions daté de son dépôt »).

**Donc un écran hors US affiche un bloc vide, et il DIT POURQUOI avec la raison
servie** — jamais un tiret nu. C'est le défaut voisin, mesuré et laissé en
place parce qu'il appartient à une autre case : dans
`front/src/pages/ticker-tabs/ValuationTab.jsx`, les lignes `ROIC`,
`Dette / EBITDA` et `Couverture intérêts` affichent `'—'` sans aucune raison
(`MetricRow` ne porte pas de prop `reason`). Ce lot ne le reproduit pas.

---

## D6. ZÉRO VERDICT — et c'est critique sur ce chiffre précis

Un écart positif est le chiffre le plus tentant à commenter du terminal.
**Aucun mot de jugement n'est servi, nulle part** : ni « crée de la valeur »,
ni « détruit de la valeur », ni « avantage durable », ni « rentable ». Aucune
flèche. Aucune teinte sémantique.

À l'écran : **une seule teinte non sémantique de part et d'autre de zéro, la
POSITION portant le signe** — exactement ce que front #66 a fait pour les
écarts sectoriels.

Deux contrôles mécaniques, pas une intention :

- `tests/test_dcf.py::test_the_spread_payload_carries_NO_VERDICT_WORD` — 23
  mots interdits, recherche par **frontière de mot** (la convention citée parle
  de « rendement », et un grep de sous-chaîne obligerait à réécrire une phrase
  juste) ;
- `front/scripts/check-roic-wacc-spread.mjs` — les mêmes mots dans la logique,
  les libellés et le JSX, plus l'interdiction de `semantic-positive` /
  `semantic-negative`, des flèches de tendance et de tout hex en dur.

---

## D7. La dette supprimée — une phrase en dur devenue fausse

`front/src/components/quality/QualityBlocks.jsx` affichait **en dur**, en pied
du bloc ROIC :

> « Ni WACC ni écart ROIC − WACC : la prime de risque serait une hypothèse. »

**Fausse depuis back #110.** La prime EST arbitrée, datée, sourcée, âgée et
servie avec sa sensibilité — mesuré en production le 2026-10-04 sur AAPL :
`value 0.0409`, `as_of 2026-09-01`, `author "Aswath Damodaran (NYU Stern)"`,
`status assumption`, `age_days 33`, `stale false` pour un seuil de 45 jours, et
surchargeable par l'appelant. Le front disait donc au lecteur que le dépôt
refuse de faire quelque chose qu'il sait faire.

C'était la **troisième** phrase en dur devenue fausse de ce dépôt (front #64,
front #65). Elle est **supprimée**, et ce qui la remplace est **construit
depuis la donnée servie** : le pied du bloc ROIC renvoie vers l'onglet
Valorisation uniquement quand le payload sert de quoi le faire, et toute raison
affichée vient du champ `reason` du back. **Une phrase en dur ne se contredit
jamais toute seule.**

---

## D8. `shape_version`

**`v4` → `v5`.** Vérifié avant de la prendre, le 2026-10-04 : `main` et les
quatre autres branches ouvertes (`feat/global-screener`, `feat/market-news`,
`feat/ohlcv-weekly-monthly`, `feat/ttm-non-us`) portaient toutes `v4`, dans
leur dernier commit **comme dans leur copie de travail**.

L'ajout est strictement additif — aucun champ existant ne change d'un bit —
mais le bump n'est pas optionnel : sans lui, un payload déjà chaud servirait
pendant les 15 minutes du TTL une réponse **sans** le bloc, indistinguable d'un
émetteur dont l'écart est refusé. C'est précisément la confusion que ce lot
existe pour supprimer.

Un numéro de forme n'est pas un compteur local à une branche : git auto-fusionne
la ligne de valeur quand les deux côtés écrivent la même chaîne (c'est arrivé
sur `v2`, et seul le désaccord des commentaires l'a signalé). Si une autre
branche prend `v5` d'ici la fusion, **c'est `v6` ici.**

---

## D9. Ce qui n'a PAS été touché, et pourquoi

- **`app/mcp_tools_ticker.py`** : aucun outil ajouté (le compteur de 75 est
  détenu par un autre chantier) **et aucune description modifiée**. Le champ
  atteint les lecteurs MCP par le payload de `ticker_dcf`, qui embarque le bloc
  complet. La description n'a pas été enrichie parce qu'un chantier parallèle
  travaille dans ce fichier et qu'un texte d'outil est un texte **servi** :
  tout nombre qu'on y écrirait entrerait sous la règle 2.
- **`app/routes/ticker.py`** : une seule addition, un paragraphe dans la
  docstring de `/cost-of-capital`. Aucun changement de signature, de paramètre
  ou de comportement — le bloc voyage de lui-même, parce que `build_dcf`
  embarque `cost_block` entier.
- **Les trois tirets nus de `ValuationTab.jsx`** : mesurés, nommés en D5,
  laissés en place. C'est une autre case.
