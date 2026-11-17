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

Lecture faite le 2026-11-17 à 15:58 UTC, **après** le commit du protocole
(`42fa6a9`). `python -m scripts.measure_actualites_hors_us --name-field longName`
rejoue tout depuis `actualites-hors-us-nom-long-brut.json` (139 Ko : titres,
éditeurs, dates, étiquettes ; ni lien ni résumé) ;
`tests/test_measure_actualites_hors_us_nom_long.py` épingle les nombres
ci-dessous. Les dix cotations avaient un `longName` : le repli sur `shortName`
n'a pas servi.

### 5.1 Verdict : critère tenu, 7 cotations sur 10

| cotation | nom envoyé (`longName` réduit) | L2 | fenêtre | R_cote | R_nom | rattachés | par 30 j | R46-0 |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| AIXA.DE | `aixtron` | 20 | 64,3 j | 20 | 7 | 20 | **9,3** | `null` |
| 6525.T | `kokusai electric` | 6 | 51,9 j | 6 | 4 | 6 | 3,5 | 3,5 |
| RIO.L | `rio tinto` | 49 | 25,2 j | **0** | 25 | 25 | **29,8** | `null` |
| NOVO-B.CO | `novo nordisk` | 50 | 5,2 j | **0** | 17 | 17 | **98,3** | `null` |
| ASML.AS | `asml` | 49 | 8,1 j | **0** | 20 | 20 | **74,4** | 74,6 |
| SAP.DE | `sap` | 50 | 19,0 j | **0** | 27 | 27 | **42,7** | `null` |
| MC.PA | `lvmh moët hennessy - louis vuitton, société européenne` | 0 | — | 0 | 0 | 0 | `null` | 43,5 |
| NESN.SW | `nestlé` | 47 | 47,5 j | 47 | 19 | 47 | **29,7** | `null` |
| 7203.T | `toyota motor` | **0** | — | 0 | 0 | 0 | `null` | 15,0 |
| SHEL.L | `shell` | 50 | 11,8 j | **0** | 18 | 18 | **45,8** | `null` |
| *EOG (témoin)* | `eog resources` | 50 | 14,0 j | 50 | 24 | 50 | 106,9 | 106,4 |

**7 cotations alimentées sur 10, seuil 6 : R46-1 se code** (§4). C1 tenu (10
réponses 200), C3 tenu (386 o par article au plus, médiane de L2 0,58 s), C4
tenu (l'inconnu rend 0 article en 200). L0 lève toujours sur les onze lectures,
L1 (par symbole) rend toujours 0 sur les dix. Portefeuille : **AIXA.DE passe de
0 à 9,3 articles rattachés par 30 jours ; 6525.T reste à 3,5**, sous le seuil.

### 5.2 Ce que le verdict cache

- **AIXA.DE n'est alimentée que par l'étiquette, et l'étiquette ramasse des
  revues de marché.** Sur ses 20 rattachés, 7 portent le nom dans le titre ; les
  13 autres sont étiquetés `AIXA.DE` mais parlent du marché (« Global chip
  stocks tumble… », « European stocks ease… »). **Sur R_nom seul, AIXA.DE tombe
  à 3,3 par 30 jours** — et le verdict tiendrait quand même, à **6 sur 10**
  (RIO.L, NOVO-B.CO, ASML.AS, SAP.DE, NESN.SW, SHEL.L). Le rattachement dit
  « étiqueté ou titré au nom de l'émetteur », jamais « porte sur lui » (R46-0
  §5.2, lot 12) : R46-1 doit servir à part lequel des deux a rattaché chaque
  article.
- **Six émetteurs sur dix ne sont rattachés que par le nom** (R_cote à 0) : Yahoo
  les étiquette sous leur cotation américaine (`RIO`, `NVO`, `ASML`, `SAP`,
  `SHEL`). Sans R_nom, le repli ne servirait que AIXA.DE, 6525.T et NESN.SW.
- **Un `longName` trop long tue la recherche** : celui de MC.PA (« LVMH Moët
  Hennessy - Louis Vuitton, Société Européenne ») rend 0 article, quand
  « LVMH » (le `shortName`) en rendait 45 en R46-0. Aucun des deux champs ne
  sert les dix cotations : `shortName` en perd six, `longName` une.
- **Une réponse 200 VIDE n'est pas une absence.** 7203.T rend 0 article dans
  la lecture figée, pour la requête `toyota motor` — **exactement** celle qui en
  rendait 50 en R46-0. Relue **hors protocole, déclaré** (aucun nombre n'entre
  au §5.1), trois fois de suite quarante secondes plus tard : 50, 50, 50 ; et
  `kokusai electric` 6, comme figé. La recherche Yahoo rend donc parfois une
  liste vide en 200. R46-1 ne doit jamais mettre un 200 vide en cache long ni
  le dire « aucun article » : il le sert comme une lecture vide, nommée.
- **Le nom long n'apporte presque pas d'articles hors sujet par homonymie** à
  la relecture des titres : « sap » et « shell » se retrouvent dans des titres
  de rapports de marché qui citent l'émetteur parmi d'autres (« … as IBM,
  Oracle, SAP… »), pas comme nom commun. Relu titre par titre sur SAP.DE,
  SHEL.L, RIO.L, NOVO-B.CO, AIXA.DE, NESN.SW et ASML.AS.

### 5.3 Ce que la suite reçoit

**R46-1** — repli de `/ticker/{s}/news` hors US : recherche Yahoo par nom,
`longName` réduit par la règle du §2 ; rattachement R_cote OU R_nom, **la
règle qui a rattaché servie par article** ; articles non rattachés écartés et
comptés ; `source` nommée ; un 200 vide servi comme lecture vide, jamais mis en
cache long. Prix nommé : MC.PA (nom long trop long) et 7203.T (lecture vide
transitoire) n'auraient rien eu à cette lecture ; aucun troisième essai de nom
n'est fait (§4). **R46-2** — l'affichage, fixture sortie de la vraie route.
