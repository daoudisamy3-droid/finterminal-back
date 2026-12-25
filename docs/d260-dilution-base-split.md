# Variation du nombre d'actions — une seule base de split

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de la
décision. Mesures : `docs/phase0/d260-dilution-base-split.md`.

## La décision

`shareholder_year` remet l'exercice précédent dans la base de split de
l'exercice courant, par `_split_factor` — **le helper partagé, déjà importé par
ce module**, celui que `quality_scores.c_shares` emploie pour exactement ce
piège. Aucun ajustement n'est écrit une seconde fois.

Le facteur se calcule entre les deux **DATES DE DÉPÔT**, pas entre les
exercices, parce que c'est de là que vient le décalage : un exercice est repris
en comparatif du rapport suivant, et la déduplication retient le dépôt le plus
récent. AAPL 2018 est servi depuis le 10-K FY2020 (déposé après la division
4:1), AAPL 2017 depuis le FY2019 (déposé avant).

## Ce qui est servi, et pourquoi trois champs et pas un

| champ | contenu |
|---|---|
| `previous` | le nombre **tel que déposé**, inchangé |
| `previous_adjusted` | celui qui a servi au calcul |
| `split_factor_between_filings` | le facteur appliqué |
| `change_unavailable_reason` | pourquoi la variation est refusée, le cas échéant |

Remplacer `previous` cacherait le redressement. Ne servir que
`previous_adjusted` laisserait le lecteur refaire la division à la main et
retomber sur le défaut. Les deux sont donc côte à côte, et le facteur dit
lequel est lequel.

## Sans plan de divisions, PAS de variation

`null` avec sa raison, jamais la variation non redressée. Un `null` nommé est
honnête ; un chiffre faux de 280 points ne l'est pas. Même choix que `c_shares`,
pour la même raison.

**Le coût est réel et il est assumé** : `_load_market` court-circuite le
chargement pour un déposant non domestique, donc un 20-F/40-F n'a aucun plan et
perd ce chiffre — **20 des 50 émetteurs du panel de référence**. C'est la
position que le dépôt tient déjà sur la même question, `c_shares` refusant tout
20-F sous `foreign_private_issuer_share_basis_unknown`.

Deux distinctions qui comptent :

- **un plan VIDE n'est pas un plan ABSENT** : aucune division connue donne un
  facteur 1 et la variation est servie ;
- **le chemin yfinance n'a aucun `filed`** et ne sert qu'UNE base : il n'y a pas
  deux dépôts à raccorder, et refuser priverait toutes les cotations hors US
  d'un chiffre juste.

## Deux dettes ouvertes par ce lot, et aucune n'est refermée ici

1. **Charger le plan de divisions indépendamment de la base de prix.** Il vient
   du même appel yfinance que les clôtures, et la dilution n'a besoin d'aucun
   prix : le court-circuit du déposant non domestique lui coûte le chiffre pour
   une raison qui ne le concerne pas.
2. **La distribution sectorielle porte le même défaut** (`_ratios_by_cik`), sans
   correctif disponible : les cadres SEC sont coalescés en `{cik: float}`, sans
   date de dépôt, et un plan par société demanderait ~5 000 séries de prix, déjà
   mesurées et refusées. **L'ampleur n'est pas mesurée.**

## Le défaut que ce lot a aussi corrigé dans la FILE

La ligne de la file demandait de vérifier « NVDA 2024, AMZN et GOOGL 2022 ».
Mesuré : c'est NVDA **2023**, AMZN **2020**, et GOOGL **aucun exercice**. Les
trois cibles étaient fausses, pour la même raison que le défaut lui-même — le
facteur se place entre les dépôts, pas entre les exercices.
