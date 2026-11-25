# Phase 0 — D30-0 : resserrer les pairs par le code SIC

Ligne **D30** de `docs/chantiers.md`. Mesuré au MCP le 2026-11-25 à 03:05 UTC :
`ticker_peers("EOG")` sert `EPD, WMB, KMI, VLO, PSX, TRGP, LNG, MPC, OKE, OXY`
— un seul producteur (`OXY`) sur dix — et `ticker_relative_valuation("EOG")`
en tire une décote EV/EBITDA de −48,3 %. Cause : le pool de `/peers` n'a qu'un
axe, l'industrie FinanceDatabase (`Universe.industry == target.industry`,
`app/routes/ticker.py`), qui range dans « Oil, Gas & Fuels » producteurs,
transporteurs par pipeline et raffineurs.

Découpage : **D30-0** (cette mesure), **D30-1** (le code, si la mesure le
permet).

**Ce protocole est commité et poussé AVANT le script et avant toute lecture
des effectifs.** Les sections 1 à 4 ne bougent plus après ce commit ; la
section 5 reçoit les résultats, et un écart s'y dit au lieu de réécrire §3.

## 1. Panel, choisi par une règle

Les titres **cotés sur une place américaine** du portefeuille (positions
ouvertes et closes de `portfolio_summary`) et de la `watchlist`, lus le
2026-11-25 à 03:30 UTC : `EOG, TMDX, TTAN, RIO, CRWD, NVO, VOXR` (portefeuille)
et `NAVN, RS, MPWR, KEX, ARDX` (watchlist) — **douze sujets**. `AIXA`,
`AIXA.DE` et `6525.T` sont hors du périmètre : `relative-valuation` est
US seulement. Aucun témoin ajouté après coup.

## 2. Ce qui est lu, et comment

Tout au MCP (l'API de production n'est pas joignable d'un script), figé dans
`docs/phase0/pairs-sic-gel.json`, relu par
`python -m scripts.measure_pairs_sic` qui écrit `docs/phase0/pairs-sic.json`.

Pour chaque sujet :

1. `ticker_peers(s)` : `selection` (capitalisation du sujet, `candidates`,
   `candidates_within_band`) et les symboles servis ;
2. la ligne du sujet au `screener` (son `industry`, `country`, `mic`, `sic`,
   `ff48`), lue avec une bande de capitalisation resserrée autour de la sienne ;
3. des **effectifs** au `screener`, avec la bande de `/peers`
   (`min_market_cap = cap/10`, `max_market_cap = cap×10`), le pays du sujet et
   le périmètre de places par défaut (places US), `limit=1` — seul `total` est
   relevé, pour ne pas rapatrier des centaines de lignes :
   - **I** : même industrie FinanceDatabase (le statu quo) ;
   - **I∩S4** : même industrie ET même SIC à 4 chiffres ;
   - **S4** : même SIC à 4 chiffres, toutes industries ;
   - **S3** : même groupe SIC à 3 chiffres — somme des effectifs des codes à
     4 chiffres du groupe que `screener_options` énumère ;
   - **F48** : même industrie Fama-French 48 (`ff48`).

Chaque effectif compte le sujet lui-même s'il est dans le pool : le script
retire 1 quand le sujet y est (même industrie, même code). Un sujet dont la
capitalisation est inconnue (`subject_market_cap_unknown`, les ADR) n'a pas
de bande : ses effectifs sont lus sans bande et **relevés sans critère**.

## 3. Ce qui n'est PAS mesuré, et pourquoi

- **La déduplication par raison sociale** de `/peers` n'est pas rejouée : un
  effectif du screener compte deux classes d'actions d'une même société deux
  fois. Les effectifs sont donc des **bornes hautes** ; l'écart se lit sur I,
  dont `ticker_peers` donne la valeur dédupliquée (`candidates_within_band`).
- **Les dix pairs servis par une autre règle** ne sont pas reconstitués : le
  classement par proximité se ferait sur des lignes complètes (≈ 1,2 Ko
  chacune au MCP). Seul EOG est lu en entier, au **S4**, comme relevé (§5).
- **L'effet sur les quatre primes** de `relative-valuation` n'est relevé que
  sur EOG : il exige les multiples de chaque pair, un appel
  `ticker_relative_valuation` par pair. Il ne tranche rien ; il dit l'ordre de
  grandeur de ce que le correctif déplace.
- **La pertinence économique** d'un pair : aucune mesure ne la donne. Le juge
  retenu est une classification PUBLIÉE et plus fine (le SIC de la SEC), pas
  un avis.

## 4. Critères et décision, fixés d'avance

Sur les sujets dont la capitalisation est connue (`n` dans le gel) :

| | critère | seuil |
|---|---|---|
| K1 | le défaut est général : part MÉDIANE du pool I (hors sujet) qui partage le SIC à 4 chiffres du sujet, `(I∩S4 − 1) / (I − 1)` | < 50 % |
| K2 | le resserrement a de quoi servir : sujets dont **S4** garde au moins trois pairs dans la bande | ≥ moitié des sujets |
| K3 | un niveau intermédiaire RESSERRE : pour S3 puis pour F48, sujets où son effectif est inférieur ou égal à celui de I (un niveau plus large que l'industrie n'est pas un resserrement) | ≥ moitié des sujets, par niveau |
| K4 | le SIC couvre les sujets : sujets du panel avec un `sic` servi | ≥ 10 sur 12 |

Décision :

- **K1 échoue** → le défaut d'EOG est local, pas de règle neuve ; D30 close
  sans code, la part mesurée entre dans la file.
- **K1, K2, K3 et K4 passent** → **D30-1 `PRÊT`**, une **cascade** :
  S4 si la bande y garde au moins trois pairs, sinon S3, sinon F48, sinon I
  (le statu quo). Le niveau retenu est servi dans `selection`
  (`peer_axis` : `sic4`, `sic3`, `ff48`, `industry`), jamais silencieux. Le
  pays, le périmètre de places, la bande ×10 et la déduplication restent ceux
  d'aujourd'hui.
- **K2 échoue mais K1 passe** → la cascade commence à S3 (même règle, un
  niveau de moins), à condition que S3 passe le seuil de K2 ; sinon à F48.
- **K3 échoue pour un niveau** → ce niveau sort de la cascade (S4 → S3 → I,
  ou S4 → F48 → I, ou S4 → I). La couverture ne peut pas baisser : le dernier
  niveau reste I, le statu quo. Relevé : combien de sujets finissent à chaque
  niveau.
- **K4 échoue** → la cascade garde I pour tout sujet sans `sic`, et le dit.
- Un sujet sans capitalisation (ADR) reste à l'ordre historique : la cascade
  ne s'applique qu'au classement par taille.

## 5. Résultats

Lecture au MCP le 2026-11-25 entre 03:15 et 03:25 UTC, transcrite dans
`pairs-sic-gel.json` ; `python -m scripts.measure_pairs_sic` (code de sortie
0) écrit `pairs-sic.json`.

**Six sujets sur douze n'ont pas de capitalisation** (`TTAN`, `NAVN`, `RIO`,
`NVO`, `VOXR` en `share_count_unavailable`, `MPWR` en
`share_basis_unverified`) : leurs pairs sont déjà servis à l'ordre
alphabétique, la cascade ne les touche pas. Les critères portent donc sur
**six sujets** : `EOG, TMDX, CRWD, RS, KEX, ARDX`.

Pairs dans la bande ×10 (sujet retiré) :

| sujet | SIC | FF48 | I | I∩S4 | S4 | S3 | F48 | part de I au même S4 | fin de cascade |
|---|---|---|---|---|---|---|---|---|---|
| EOG | 1311 | Oil | 26 | 10 | 10 | 10 | 17 | 38,5 % | S4 |
| TMDX | 3845 | MedEq | 49 | 5 | 5 | 54 | 57 | 10,2 % | S4 |
| CRWD | 7372 | BusSv | 17 | 11 | 12 | 17 | 32 | 64,7 % | S4 |
| RS | 5051 | Whlsl | 18 | 0 | 0 | 0 | 29 | 0 % | I |
| KEX | 4400 | Trans | 3 | 2 | 5 | 5 | 37 | 66,7 % | S4 |
| ARDX | 2834 | Drugs | 254 | 156 | 173 | 245 à 248 | 248 | 61,4 % | S4 |

Contrôle de la déduplication : l'effectif I du screener (sujet retiré) est
**égal** à `candidates_within_band` de `ticker_peers` sur les six sujets — aucune
double classe d'actions dans ces bandes.

| | mesuré | seuil | |
|---|---|---|---|
| K1 | médiane **49,9 %** (0 ; 10,2 ; 38,5 ; 61,4 ; 64,7 ; 66,7) | < 50 % | passe, **de 0,1 point** |
| K2 | **5 sur 6** gardent au moins trois pairs au S4 (RS n'en a aucun) | ≥ 3 | passe |
| K3 | S3 ≤ I : **4 sur 6** (TMDX et KEX plus larges) ; F48 ≤ I : **2 sur 6** | ≥ 3 par niveau | S3 garde, **F48 sort** |
| K4 | SIC lu pour **6 sujets sur 12** | ≥ 10 | **échoue** |

**Décision (§4, appliquée)** : K1 et K2 passent → **D30-1 `PRÊT`**. K3 retire
F48 → la cascade est **S4 → S3 → I**. K4 échoue → tout sujet sans `sic`
reste sur I, et `selection` le dit. Sur les six sujets : cinq finissent au S4,
RS reste sur I (aucun négociant en métaux de sa taille, ses pairs restent des
mineurs d'or et d'argent : **le défaut de RS n'est pas corrigé par cette
règle**, il se dit).

**K1 passe de 0,1 point, et il faut le lire tel quel** : un sujet de plus
dans le panel pouvait le faire tomber. Ce qui le rend net malgré tout est le
relevé d'EOG ci-dessous, où l'écart n'est pas de 0,1 point.

**Écarts au protocole, dits ici et non réécrits en §2** :

- `screener_options` n'énumère pas les codes à 4 chiffres (il donne les
  divisions et les industries FF48). S3 a été lu en interrogeant chaque code
  du groupe un à un : les codes du manuel SIC 1987 plus le code en `0` que la
  SEC emploie (`1310`, `3840`, `7370`, `5050`). Deux codes du groupe 283 n'ont
  pas été lus (`2830`, `2833`) ; S3 d'ARDX est alors borné par F48 (`Drugs`
  contient tout le groupe 283), d'où « 245 à 248 ». Le verdict de K3 n'en
  dépend pas : 248 ≤ 254.
- K4 n'a pas lu le SIC des six sujets sans capitalisation : rien ne le rend
  à bas prix au MCP. Il échoue donc sur ce qui n'a pas été lu, pas sur un SIC
  absent ; la conséquence prévue (I pour un sujet sans `sic`) s'applique de
  toute façon.

**Relevé EOG — les quatre primes contre les dix pairs du S4** (`OXY, FANG,
DVN, EQT, EXE, PR, OVV, APA, RRC, AR`, multiples servis par
`ticker_relative_valuation` sur chacun, médiane par `peer_comparison` du
dépôt) :

| multiple | servi aujourd'hui | contre le S4 | pairs utilisés |
|---|---|---|---|
| EV/EBITDA | **−48,3 %** | **+23,0 %** | 6 |
| P/E | −29,0 % | +3,0 % | 10 |
| P/B | −28,9 % | +88,1 % | 10 |
| P/FCF | −14,8 % | +90,2 % | 9 |

Les quatre changent de signe. Ce que le terminal sert aujourd'hui sur EOG —
« décote de près de moitié » — vient des multiples de transporteurs et de
raffineurs, pas d'une valeur relative à ses semblables.

**Relevé pour D30-1, sans critère** : S4 seul (sans l'industrie) fait entrer
chez KEX **Carnival** (`CCL`, SIC 4400 « transport par eau », croisières) à
côté des armateurs ; chez CRWD, S4 ajoute un pair hors « Software ». Le SIC
n'est pas plus pur partout, il l'est là où l'industrie mêle des métiers.

