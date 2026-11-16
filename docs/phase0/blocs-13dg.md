# Phase 0 de R16 — accumulation d'un bloc 13D/G : la comparaison au dépôt précédent

**Protocole écrit et poussé AVANT toute lecture** (2026-11-16). La sonde :
`python -m scripts.measure_blocs_13dg`, qui relit le gel
`docs/phase0/blocs-13dg-brut.json` et écrit `docs/phase0/blocs-13dg.json`.
Aucun réseau, aucune base : rejouable au bit près sur le fichier figé.

## 0. Ce que la feuille demande, et ce que cette page tranche

La feuille (« Reste à faire », P2, Fiche ticker › Smart Money, source annoncée
`edgartools`) : « Accumulation d'un bloc 13D/G (comparaison au dépôt
précédent) — repère un activiste qui monte ».

`/ownership-filings` sert DÉJÀ les blocs > 5 % (`app/services/ownership.py`) :
jusqu'à 20 dépôts `SCHEDULE 13D/G` et `SC 13D/G`, chacun avec son détenteur,
son CIK, `percent_of_class` et `aggregate_shares` — mais chaque ligne seule.
`www.sec.gov` refuse le poste sans contact déclaré (12-0, 13-1, R12-0), donc
`edgartools` ne lit rien ici ; le payload servi, lui, se lit par le MCP
(`ticker_ownership_filings`). La question de R16-0 : **la comparaison d'un
dépôt au dépôt précédent DU MÊME DÉTENTEUR se calcule-t-elle sur les seules
lignes déjà servies ?** Si oui, R16-1 est un module pur à côté de `blocks`,
sans aucune lecture de plus ; sinon R16-1 doit lire plus loin dans l'index.

Découpage : R16-0 (cette page), R16-1 (back), R16-2 (front).

## 1. Le panel, fixé avant lecture

Celui de R13-0 (`docs/phase0/dilution.md` §1) : **RIO, AIXA, AIXA.DE, EOG,
TMDX, TTAN, 6525.T, RS, MPWR, KEX, ARDX**. Une réponse 404 (hors US) est
comptée comme telle, jamais comme « aucun bloc ».

**Deux témoins**, choisis avant lecture, qui n'entrent dans aucun compte du
panel et servent seulement à savoir si la comparaison TROUVE une paire quand il
doit y en avoir une :

- **CVI** (CVR Energy) : Carl Icahn y dépose des `13D/A` répétés — témoin
  ACTIF ;
- **AAPL** : les grands gestionnaires y déposent des `13G/A` réguliers —
  témoin PASSIF.

## 2. La lecture, fixée avant lecture

**L1** — `ticker_ownership_filings(symbol)`, une fois par symbole, le
2026-11-16. Figés par symbole : `http_status` (et `error` sinon), `counts`
entier ; par ligne de `blocks`, dans l'ordre servi : `filed_date`, `form`,
`schedule`, `is_amendment`, `era`, `holder`, `holder_cik`,
`percent_of_class`, `aggregate_shares`, `degraded`, `degraded_reason`,
`accession_number`. Les préavis (`planned_sales`) ne sont pas figés : hors
feuille. Une réponse arrivée en ligne et non en fichier est transcrite dans
`--extra`, champ par champ (doctrine, R7-0) — et c'est écrit dans le gel.

## 3. Les mesures, fixées avant lecture

Une ligne est **lisible** si `percent_of_class` n'est pas `null`. Le
**précédent** d'une ligne est la ligne du MÊME détenteur dont `filed_date` est
la plus récente STRICTEMENT antérieure (même jour : pas de précédent, compté à
part en M6). Deux clés de détenteur, mesurées côte à côte :

- **K1** = `holder_cik` sans zéros de tête (une ligne sans CIK n'a pas de
  clé K1) ;
- **K2** = `holder` passé par `app.services.committee_risks.label_key`
  (`nfkc_casefold_espaces`, lot 11d).

- **M1 — composition** : par symbole, lignes servies, `counts.blocks_available`,
  par `era`, par `schedule`, lisibles, et la plus ancienne `filed_date`.
- **M2 — paires** : par clé, lignes lisibles qui ont un précédent ; parmi
  elles, **comparables** (précédent lisible aussi) et **précédent illisible**
  (legacy ou dégradé).
- **M3 — sans précédent** : lignes lisibles sans précédent par K1, séparées
  selon que la liste est **pleine** (20 lignes servies = `MAX_BLOCKS`, le
  précédent peut être au-delà) ou **non pleine** (premier dépôt du détenteur
  dans l'histoire servie).
- **M4 — les deux clés** : paires trouvées par K1 seule, par K2 seule, par les
  deux ; pour celles des deux, le précédent est-il le même `accession_number` ?
- **M5 — pourcentage et actions** : sur les paires comparables par K1, signe
  de Δ`percent_of_class` contre signe de Δ`aggregate_shares` ; les paires où
  les deux signes diffèrent (le dénominateur a bougé : rachat, émission) sont
  listées avec leurs chiffres.
- **M6 — bascules** : paires (K1) dont `schedule` passe de `13G` à `13D`
  (passif → actif) ou l'inverse ; et lignes d'un même détenteur au même
  `filed_date`.

## 4. Les critères, fixés avant lecture

- **C1 — les témoins trouvent une paire** : passe si **chacun des deux
  témoins** a au moins une paire comparable par K1. Tombe sinon : la
  comparaison ne se calcule pas sur les lignes servies, et R16-1 doit lire plus
  loin dans l'index.
- **C2 — la clé** : passe si, sur les paires trouvées par K1 ou K2 (panel et
  témoins), **K1 seule et K2 seule sont toutes deux à 0**, et le précédent
  identique dans 100 % des paires des deux. Sinon les paires en désaccord sont
  nommées, et **K1 est retenue par règle** (identifiant SEC, pas un nom) ;
  K2 n'est jamais un repli silencieux.
- **C3 — la profondeur** : passe si aucune ligne lisible du panel n'est sans
  précédent sur une liste pleine (M3). Sinon : la profondeur de 20 coupe des
  paires, chiffré, et le choix (servir `previous_not_in_window` nommé, ou lire
  plus loin) revient à R16-1 avec ce prix.

**Règles décidées avant lecture, quel que soit le résultat** :

1. **Δ des actions servi à côté de Δ du pourcentage, jamais l'un sans
   l'autre** si M5 trouve au moins une paire où leurs signes diffèrent.
2. Un précédent **illisible** (legacy, dégradé) donne une comparaison `null`
   avec sa raison, jamais un Δ calculé contre `0`.
3. Aucun mot « activiste », « accumulation » ni « signal » dans le payload :
   un `13D` est déjà nommé `intent: active` par la route ; R16-1 sert un écart
   daté entre deux dépôts, pas un jugement.
