# Phase 0 de R46-0b — actualités hors US en repli : le nom long

**Protocole écrit et commité AVANT la lecture du panel** (2026-11-17). Il
reprend celui de R46-0 (`docs/phase0/actualites-hors-us.md` §1 à §4) mot pour
mot, à **une seule différence fixée d'avance** (R46-0 §5.3) : le nom envoyé à la
recherche Yahoo est `longName`, et non `shortName`.

La sonde : `python -m scripts.measure_actualites_hors_us --name-field longName --fetch`
lit Yahoo et fige `docs/phase0/actualites-hors-us-nom-long-brut.json` ; sans
`--fetch`, elle relit ce gel et écrit `docs/phase0/actualites-hors-us-nom-long.json`.
Le gel de R46-0 n'est ni relu ni réécrit. Sortie **3** sans rien écrire si la
recherche ne répond pas en 200 sur une cotation du panel.

**Aucune lecture de `longName` n'a été faite avant ce protocole** : R46-0 n'a
figé que `shortName` (son gel ne porte pas `longName`), et ce réveil n'a lancé
aucun essai.

## 1. Le panel — inchangé

AIXA.DE, 6525.T, RIO.L, NOVO-B.CO, ASML.AS, SAP.DE, MC.PA, NESN.SW, 7203.T,
SHEL.L ; témoin US **EOG** (hors verdict) ; symbole inconnu **ZZQXJWV**.

## 2. Les lectures — L0, L1, L2 inchangées, le nom change

- **Le nom** : `longName` de `yf.Ticker(s, session).info` (`shortName` s'il
  manque, et la source retenue est figée par cotation), réduit par **la même
  règle** que R46-0 (`short_name` de la sonde : clé du lot 11d, formes
  juridiques du lot 12 et liste élargie de R46-0 retirées en fin). Aucun mot
  ajouté à la liste, aucun nom tapé à la main, aucune troncature : si
  `longName` est long (« LVMH Moët Hennessy - Louis Vuitton, Société
  Européenne »), il part tel que la règle le rend, et c'est la mesure.
- L0, L1 et L2 relus à neuf, mêmes paramètres (`newsCount=50`, 0,5 s entre deux
  appels, session `curl_cffi` `chrome124`) : la comparaison avec R46-0 porte
  sur deux lectures à une heure d'écart, pas sur un même instant — dit tel quel.

## 3. Les mesures — inchangées

M1 à M5 de R46-0 : couverture, rattachement **R_cote OU R_nom** (R_nom sur le
nom réellement envoyé), débit rattaché par 30 jours, poids par article, latence.

## 4. Les critères — inchangés

- **C1** — L2 répond 200 sur les 10 cotations (sinon sortie 3, rien d'écrit).
- **C2 — le verdict** : alimentée = débit rattaché ≥ **4 articles par 30
  jours**. **Au moins 6 cotations sur 10 alimentées → R46-1 se code** (repli de
  `/ticker/{s}/news` hors US par recherche sur le nom long, rattachement R_cote
  OU R_nom, `source` nommée). **Sinon la feuille se clôt** avec les deux
  mesures, sans troisième essai de nom.
- **C3** — un article pèse ≤ 1 Ko, et la médiane de L2 ≤ 2 s.
- **C4** — l'inconnu rend 0 article en 200, jamais une erreur maquillée.
- AIXA.DE et 6525.T (le portefeuille) sont dits à part, quel que soit le
  verdict.

## 5. Résultats

À remplir après la lecture, sur le gel seul.
