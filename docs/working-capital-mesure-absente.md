# ΔBFR : quatre pourcentages servis, aucune mesure dans le dépôt

> **FERMÉ le 2026-10-04.** La sonde décrite plus bas a été écrite
> (`scripts/measure_working_capital_universe.py`) et passée sur le bulk SEC du
> 2026-10-03 ; la mesure est dans
> **`docs/phase0/working-capital-univers.md`**. Onze des quatorze chiffres ont
> été remplacés par leur valeur mesurée, les trois autres — **24,0 %**,
> **10,3 %**, **13,4 %** — ont été **RETIRÉS** des textes servis, parce qu'ils
> exigent un cours et un bêta par émetteur et ne sont pas mesurables depuis ce
> chemin. Les deux documents nommés en §1 comme sources n'ont jamais existé et
> ne seront pas créés : les citations du code pointent désormais le fichier qui
> existe.
>
> **Résultat qui contredit le constat ci-dessous, et il faut le lire :** onze
> des chiffres servis sans mesure se sont révélés JUSTES, six à moins d'un
> demi-point. Une mesure avait donc bien existé par ce même chemin de calcul,
> et n'avait simplement jamais été commitée. Cela ne rachète pas l'écart de
> méthode — un chiffre juste sans source reste invérifiable, et il était
> impossible de distinguer les onze qui tombaient juste des trois qui n'étaient
> pas mesurables du tout — mais c'est une information différente de « des
> chiffres inventés », et le §9 de la mesure la détaille.
>
> Ce document est conservé en l'état parce qu'il explique pourquoi la sonde
> existe, et parce que le test qui verrouillait l'ABSENCE de mesure
> (`tests/test_dcf.py`) verrouille maintenant sa PRÉSENCE en s'y référant.

**Constat du 2026-10-04, branche `feat/working-capital-and-currency`.** Ce
document n'établit aucun chiffre. Il nomme un écart et décrit la sonde qui le
fermerait.

## L'écart

Le lot « fonds de roulement » sert quatre pourcentages dans des textes lus par
un appelant **et par un agent** :

| chiffre servi | ce qu'il affirme | où |
| --- | --- | --- |
| **−10,6 %** (Q1 −35,6 %, Q3 +1,9 %) | déplacement médian du flux libre quand le ΔBFR y entre | `dcf.WORKING_CAPITAL_NOTE`, docstring de `app/services/dcf.py`, `Query` de la route, description de l'outil MCP |
| **24,0 %** | part du panel coté dont une conclusion bascule (dont signe de la croissance implicite 10,3 %, marge de sécurité 13,4 %) | mêmes quatre endroits |
| **49,4 %** | part des émetteurs dont le FCFF est calculable pour lesquels le ΔBFR l'est aussi | mêmes quatre endroits |
| **51,9 %** | part de ceux-là dont la chaîne tient sur dix exercices | note, docstring MCP |

S'y ajoutent, dans les docstrings de `working_capital_change` et
`scenario_assumptions` : **2 438** et **1 921** émetteurs, **646** émetteurs,
**69,8 %** de concordance de signe, médiane **0,885** du rapport ΔBFR de
l'exercice à la moyenne (Q1 −0,28, Q3 1,94), **68,2 %** d'émetteurs déplacés de
plus de 10 %, **638** émetteurs de base.

Trois de ces textes nomment une source :
`docs/phase0/working-capital-and-currency.md` et
`docs/working-capital-and-currency.md`.

**Aucun des deux fichiers n'existe.** Recherché le 2026-10-04 sur l'arbre de
travail : aucun fichier sous `docs/` ni `docs/phase0/`, aucun script sous
`scripts/`, aucune fixture, aucune note ne reproduit l'un de ces nombres. Les
occurrences de « 10,6 », « 24,0 », « 49,4 » et « 51,9 » ailleurs dans `docs/`
appartiennent à d'autres chantiers (strates du screener hors-US, stocks de sel
de l'EIA, percentiles de `/quality`) et n'ont aucun rapport.

Le dépôt interdit la donnée inventée. Quatre pourcentages dans la description
d'une API publique, sans mesure reproductible et avec un renvoi vers un
document absent, sont exactement cela. Ils **ne sont pas supprimés** — les
supprimer effacerait l'argument du défaut en même temps que le chiffre, et en
inventer d'autres serait la même faute — mais l'écart est épinglé par
`tests/test_dcf.py::test_the_working_capital_percentages_have_NO_measurement_in_the_repo_yet`,
qui verrouille l'absence et **doit casser le jour où la mesure est faite**.

## La sonde qui fermerait l'écart

À écrire comme `scripts/measure_working_capital_universe.py`, convention des
`measure_*` existants : manuel, aucune écriture en base, impression d'un
tableau à recopier dans `docs/phase0/working-capital-and-currency.md`.

**Entrée.** Le bulk `companyfacts.zip` de la SEC, lu comme le fait
`scripts/refresh_bulk_facts.py` (index central, décompression à la volée des
seules entrées du périmètre : 6 909 émetteurs sur 20 237). Pas d'appel
unitaire : 6 909 requêtes EDGAR pour une mesure unique seraient refusées par le
plafond.

**Chaîne par émetteur.** `xbrl_facts.extract_fundamentals(facts)`, puis
`quality_scores._Series`, puis exactement les fonctions servies — aucune
réimplémentation, sinon la sonde mesure autre chose que la production :

- `dcf.free_cash_flow_to_firm(series, year, tax_rate, include_working_capital=False)`
  et le même appel à `True` ;
- `dcf.working_capital_change(series, year)` et
  `dcf.working_capital_coverage(series, years)`.

**Dénominateurs, à écrire avant de compter.** Chacun des quatre chiffres a le
sien, et c'est là que la mesure se perd si on ne les pose pas :

1. émetteurs à bilan **classé** (`balance_sheet != unclassified` : banques et
   assureurs sortent) ;
2. parmi eux, ceux dont le FCFF hors ΔBFR est **calculable** — c'est le
   dénominateur des **49,4 %** ;
3. parmi (2), ceux dont le ΔBFR de l'exercice de référence est calculable — le
   numérateur des **49,4 %** ;
4. parmi (3), ceux dont `working_capital_coverage.chain.complete_10y` est vrai
   — les **51,9 %**, dont le dénominateur est (3) et non (2) ;
5. parmi (3) **à FCFF positif**, le déplacement
   `flow_including / flow_excluding − 1` : médiane, Q1, Q3, et part au-delà de
   ±10 % — les **−10,6 %** et **68,2 %**. Le filtre « FCFF positif » n'est pas
   cosmétique : un rapport de deux nombres dont le dénominateur change de signe
   n'a pas de médiane interprétable, et la note l'annonce déjà (« 638
   émetteurs … à FCFF positif »).

**Les 24,0 %** demandent un cours, donc le sous-panel coté, donc les deux
payloads complets par émetteur : « change de conclusion » doit être défini en
deux critères séparés et comptés séparément — signe de
`reverse_dcf.implied_growth.value` qui change, et
`dcf_fcff.scenarios.central.margin_of_safety_pct` qui change de signe. Les
deux chiffres (10,3 % et 13,4 %) ne s'additionnent pas : un émetteur peut
basculer des deux côtés, donc l'union est à compter, pas à sommer.

**Sortie.** `docs/phase0/working-capital-and-currency.md` : date de la mesure,
version du bulk (`Last-Modified` de l'archive), les cinq dénominateurs avec
leur effectif, les quantiles, et le décompte des refus par raison
(`working_capital_change_unavailable_for_fiscal_year` en tête). Puis
`docs/working-capital-and-currency.md` pour la décision elle-même, que les
docstrings nomment déjà.

**Et ensuite.** Les nombres servis sont à **remplacer** par ceux que la sonde
rend, y compris s'ils diffèrent — surtout s'ils diffèrent. Un chiffre qui
tombe juste après coup ne prouve rien ; un chiffre qui bouge prouve que la
sonde mesurait quelque chose.
