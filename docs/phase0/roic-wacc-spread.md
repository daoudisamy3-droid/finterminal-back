# Phase 0 — l'écart ROIC − WACC : ce qui est mesuré

**Date : 2026-10-04.** Sonde commitée : `scripts/measure_roic_wacc_spread.py`.

```
python -m scripts.measure_roic_wacc_spread panel    --out <f> [--json <f>]
python -m scripts.measure_roic_wacc_spread fixtures --out <f>
python -m scripts.measure_roic_wacc_spread all      --out <f> [--json <f>]
```

`panel` lit la **production** (28 `GET`, clé dans `$FINTERMINAL_API_KEY`,
jamais écrite dans la trace) ; `fixtures` ne touche pas au réseau et lit les
companyfacts versionnés de `tests/fixtures/`. Les deux sont en LECTURE SEULE.

La décision que ces mesures justifient est dans `docs/roic-wacc-spread.md`.

**Les trois pourcentages que le dépôt SERT sortent d'ici** — la note de
`dcf.VALUE_CREATION_NOTE`, le paragraphe du module `dcf` et la description de
la route `/cost-of-capital` ne portent aucun autre chiffre, et
`tests/test_dcf.py::test_every_roic_wacc_spread_figure_SERVED_has_its_MEASUREMENT`
les extrait par regex pour vérifier qu'ils sont littéralement dans ce fichier.

---

## 0. Le panel, et pourquoi ces 14

14 cotations **nommées**, aucun tirage : 8 US (AAPL, MSFT, EOG, CRWD, NVO, XOM,
JPM, KO) et 6 hors US (RIO, AIXA.DE, SAP.DE, SHEL.L, 7203.T, SU.TO). Chacune
porte une décision :

| cotation | ce qu'elle mesure |
|---|---|
| AAPL, MSFT, EOG, KO | le chemin heureux : les deux jambes |
| CRWD | dette courante non publiée → le ROIC tombe, le WACC tient |
| XOM | pas de `operating_income` → le ROIC tombe, le WACC tient |
| NVO | aucune des deux jambes, en DKK |
| JPM | **bilan non classé** : le seul émetteur qui mesure que les deux endpoints refusent AU MÊME ENDROIT |
| RIO | déposant privé étranger : le ROIC tient, la capitalisation tombe (ratio ADR) |
| AIXA.DE, SAP.DE, SHEL.L, 7203.T, SU.TO | hors US : `/quality` répond, `/dcf` fait 404 |

---

## 1. Les deux jambes, émetteur par émetteur (production, 2026-10-04)

| symbole | /quality | ROIC | raison ROIC | /dcf | WACC | exercice | devise | impôt identique |
|---|---|---|---|---|---|---|---|---|
| AAPL | 200 | 0.873938 | — | 200 | 0.097082 | 2025 | USD | oui |
| MSFT | 200 | 0.270986 | — | 200 | 0.096925 | 2026 | USD | oui |
| EOG | 200 | 0.145405 | — | 200 | 0.076037 | 2025 | USD | oui |
| CRWD | 200 | — | `current_debt_not_reported` | 200 | 0.110844 | 2026 | USD | — |
| NVO | 200 | — | `current_debt_components_without_total` | 200 | — | 2025 | DKK | — |
| XOM | 200 | — | *(aucune raison nommée)* | 200 | 0.072442 | 2025 | USD | — |
| JPM | 200 | — | `not_applicable_to_unclassified_balance_sheet` | 200 | — | 2025 | USD | — |
| KO | 200 | 0.171641 | — | 200 | 0.068420 | 2025 | USD | oui |
| RIO | 200 | 0.139618 | — | 200 | — | 2025 | USD | oui |
| AIXA.DE | 200 | — | `current_debt_not_reported` | **404** | — | 2025 / — | EUR / — | — |
| SAP.DE | 200 | 0.162776 | — | **404** | — | 2025 / — | EUR / — | — |
| SHEL.L | 200 | 0.087716 | — | **404** | — | 2025 / — | USD / — | — |
| 7203.T | 200 | 0.041763 | — | **404** | — | 2026 / — | JPY / — | — |
| SU.TO | 200 | 0.115680 | — | **404** | — | 2025 / — | CAD / — | — |

`shape_version` lue en production sur les 9 payloads `/dcf` servis : **`v4`**
partout. Le champ `value_creation_spread` est servi sur **0/14** — cette
branche n'est pas déployée, et la sonde mesure la production, jamais la copie
de travail.

Les 404 hors US portent tous la même phrase : « ces blocs exigent dix exercices
au moins et un nombre d'actions daté de son dépôt. La source hors SEC en sert
4 à 5 et ne date aucune publication ».

---

## 2. LA COUVERTURE — et c'est le chiffre servi

- les **DEUX** jambes, donc l'écart : **4/14** = **28,6 %** — AAPL, MSFT, EOG, KO
- le **ROIC seul** : **5/14** — RIO, SAP.DE, SHEL.L, 7203.T, SU.TO
- le **WACC seul** : **2/14** — CRWD, XOM
- **aucune des deux** : **3/14** — NVO, JPM, AIXA.DE

Couverture du ROIC : **9/14** = **64,3 %**.
Couverture du WACC : **6/14** = **42,9 %**.

**Hors US : 0 des 5 cotations hors US portent l'écart.** Ce n'est pas un hasard
de panel, c'est structurel : `/quality` est sorti de la gate US le 18/09 et
sert le ROIC sur **5/5** d'entre elles, tandis que `/cost-of-capital` et `/dcf`
appellent tous deux `_require_us_coverage` et refusent les 5 en 404. Tant que
cette gate tient, la couverture de l'écart hors US restera nulle — et c'est
pour cela que l'écran doit servir la RAISON et non un tiret.

---

## 3. LA COMMENSURABILITÉ — mesurée là où elle compte

Sur les 4 émetteurs qui portent les deux jambes :

| symbole | impôt appliqué `/quality` | impôt appliqué `/dcf` | identique | exercice | devise | écart |
|---|---|---|---|---|---|---|
| AAPL | `0.15610002335586043` | `0.15610002335586043` | **oui** | identique | identique | 0.776855 |
| MSFT | `0.19396265985271252` | `0.19396265985271252` | **oui** | identique | identique | 0.174061 |
| EOG | `0.2172272870166614` | `0.2172272870166614` | **oui** | identique | identique | 0.069368 |
| KO | `0.1788348543567946` | `0.1788348543567946` | **oui** | identique | identique | 0.103221 |

**Impôt identique : 4/4. Exercice identique : 4/4. Devise identique : 4/4.**

Et le refus du bilan non classé, des deux côtés, sur JPM :

- `/quality` → statut `not_applicable`, raison `not_applicable_to_unclassified_balance_sheet`
- `/dcf` → statut `not_applicable`, raison `not_applicable_to_unclassified_balance_sheet`
- mêmes deux chaînes : **vrai**

---

## 4. POURQUOI CE N'EST PAS UNE COÏNCIDENCE (hors réseau, `fixtures`)

Les quatre égalités du §3 ne sont pas quatre nombres qui se ressemblent : c'est
**le même calcul écrit à deux endroits.**

- `dcf.TAX_RATE_FLOOR is quality_scores.TAX_RATE_FLOOR` : **vrai**
- `dcf.TAX_RATE_CAP is quality_scores.TAX_RATE_CAP` : **vrai**
- bornes : **[0.0 ; 0.5]** des deux côtés
- `dcf.effective_tax_rate` refait `income_tax / pretax_income`, écrête aux
  mêmes bornes, et refuse de même quand le résultat avant impôt est ≤ 0

Rejoué sur les companyfacts versionnés (figés le 2026-09-18, donc des valeurs
différentes de la production — c'est attendu) :

| fixture | exercice | classé | impôt `roic` | impôt `dcf` | identique | ROIC |
|---|---|---|---|---|---|---|
| AAPL | 2025 | oui | `0.15610002335586043` | `0.15610002335586043` | **OUI** | 0.873938 |
| EOG | 2025 | oui | `0.2172272870166614` | `0.2172272870166614` | **OUI** | 0.145405 |
| RIO | 2025 | oui | `0.2964717188358045` | `0.2964717188358045` | **OUI** | 0.139618 |
| SAP | 2025 | oui | `0.2866601752677702` | `0.2866601752677702` | **OUI** | 0.161355 |
| JPM | 2025 | **non** | — | `0.21416075487292513` | — | — (`not_applicable`) |

**La ligne JPM est la nuance à ne pas lire de travers**, et la sonde la montre
exprès. `dcf.effective_tax_rate` ne porte AUCUNE garde `classified` : appelée
directement sur JPM, elle rend un taux. Le refus du bilan non classé est posé
un niveau plus haut, dans `build_cost_of_capital`, qui sort avant d'y arriver —
exactement comme `quality_scores.roic` le pose dans sa première ligne. Les deux
endpoints refusent donc au même endroit, mais **pas par la même ligne de
code**, et seul l'assemblage le garantit. C'est ce que
`test_an_unclassified_balance_sheet_refuses_the_spread_on_BOTH_SIDES`
verrouille.

---

## 5. CE QUE L'ÉCART N'EST PAS, et qui ne se mesure pas

Les deux jambes **ne reposent pas sur la même base**, et aucune mesure ne
répare cela :

| | ROIC | WACC |
|---|---|---|
| base du capital | **comptable**, soldes de clôture (`stockholders_equity + long_term_debt + current_debt − cash`) | fonds propres à la **valeur de marché**, dette à la valeur comptable |
| base de temps | **exercice écoulé et clos** | **spot** : souverain 10 ans du jour, cours du jour |

C'est la convention praticienne et elle est **étiquetée dans le payload**
(champ `bases`), pas corrigée. Un capital investi réévalué au marché serait une
estimation de plus, non mesurée — et ce dépôt a déjà payé, le 2026-10-04, trois
chiffres retirés pour exactement cette raison
(`docs/phase0/working-capital-univers.md`).

**Ce qui n'est donc PAS mesuré ici** : l'ampleur de l'écart que cette asymétrie
introduit. Elle exigerait une valeur de marché du capital investi par émetteur,
qui n'existe dans aucun dépôt. Le champ `bases` dit au lecteur où il est, il ne
le corrige pas.

---

## 6. QUATRE MESURES QUI CONTREDISENT LE BRIEF DU LOT

Le brief de ce lot annonçait des couvertures qui ne sont pas celles que la
production rend. Mesuré ci-dessus, dans le même run :

1. **Couverture du WACC : 6/14, pas 5/14.** XOM porte un WACC servi
   (`0.072442`, statut `computed`). Le brief le classait parmi ceux qui n'ont
   « ni l'un ni l'autre ». C'est cohérent : le WACC ne consomme pas
   `operating_income`, seul le FCFF le fait — donc l'absence d'`operating_income`
   chez XOM tue le ROIC et laisse le WACC debout.
2. **Couverture du ROIC : 9/14, pas 8/14.** Même cause : le brief comptait XOM
   et SAP.DE de travers.
3. **« 1 porte le WACC seul » → ils sont 2** : CRWD **et** XOM.
4. **« 4 n'ont ni l'un ni l'autre » → ils sont 3** : NVO, JPM, AIXA.DE.

Et deux raisons nommées de travers :

5. **Le refus du WACC de RIO n'est PAS
   `foreign_private_issuer_adr_ratio_unknown`.** Mesuré : `wacc.status =
   missing_inputs`, `wacc.reason = null`, `wacc.missing_inputs =
   ["market_value_of_equity"]`. La raison ADR est portée par le compte
   d'actions, pas par le WACC, et **le WACC de RIO sort donc aujourd'hui avec
   une raison `null`** — un trou de nommage réel, mais qui appartient à une
   autre case que celle-ci.
6. **Le refus de NVO n'est pas « devises divergentes ».** Mesuré :
   `wacc.missing_inputs = ["cost_of_equity", "market_value_of_equity"]`. Le
   coût des fonds propres tombe parce qu'aucun souverain 10 ans n'est tabulé
   pour le DKK (`risk_free_rate_unavailable_for_currency`) — seuls USD et EUR
   le sont. Et le ROIC de NVO tombe pour une troisième raison encore
   (`current_debt_components_without_total`).

Le chiffre **28,6 %**, lui, est bien celui du brief (« ~29 % du panel »), et
les quatre émetteurs qui portent l'écart sont bien AAPL, MSFT, EOG, KO.

---

## 7. LA GARDE `fiscal_year_mismatch` : ce qu'elle arrête, et ce qu'elle n'arrête pas

**Mesurée satisfaite 4/4 aujourd'hui, et ce n'est pas un hasard** : les deux
endpoints résolvent leur exercice par la MÊME expression,
`sorted(series.values["net_income"], reverse=True)[0]`, écrite une fois dans
`quality_scores.compute_quality` (ligne ~1093) et une fois dans
`dcf.build_cost_of_capital` (ligne ~1674). Sur une même série, elles ne peuvent
pas différer.

La garde est donc **un tripwire, pas un filtre**, et le dire est le point :

- **ce qu'elle arrête** : le jour où l'une des deux expressions change
  d'ancrage (le résultat net au profit du chiffre d'affaires, par exemple), le
  bloc refuse au lieu de servir la différence de deux exercices ;
- **ce qu'elle ne peut PAS voir** : les deux endpoints ont des **caches
  indépendants** (`CACHE_TTL["valuation"] = 900 s`, `CACHE_TTL["quality"]`
  plus long). Un dépôt de 10-K entre deux lectures peut faire lire 2026 à
  `/quality` et 2025 à un `/cost-of-capital` encore chaud. Aucun code à
  l'intérieur d'un payload ne voit l'autre cache. C'est pour cette divergence
  que `roic_fiscal_year` est **servi** : un lecteur peut la constater, le
  payload ne peut pas l'empêcher.

Même raisonnement que la garde de devise de #147, posée un jour où elle
n'arrêtait rien.

---

## 8. Ce qui n'a PAS de garde, et pourquoi

**Il n'y a pas de refus `currency_mismatch` sur l'écart.** Les deux jambes
lisent la devise au même endroit, `fundamentals["currency"]`, une seule fois.
Un tel refus serait **inatteignable par construction**, et une raison
inatteignable se lit comme une garantie — c'est ce que
`test_the_two_working_capital_refusals_are_DISJOINT_and_both_REACHABLE`
interdit déjà sur le lot voisin. Le payload sert donc `currency` et le drapeau
`bases.shared.currency_is_single_sourced`, et rien de plus. La garde de devise
qui mord dans ce module est celle de la **conclusion** du DCF
(`quote_currency_differs_from_presentation_currency`), qui compare la devise
des comptes à celle du cours — deux grandeurs réellement différentes.
