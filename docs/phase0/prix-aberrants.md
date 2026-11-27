# D46 — un montant total écrit dans la case du prix par action

## 1. Le symptôme

- **`REEMF`** (D43-2, jeu `2026q1`) : deux achats de 100 149 060 titres déclarés
  à « 24 035 774,4 $ par action » — soit 100 149 060 × 0,24 $, le total de
  l'opération. `aggregate_insider_buys` multiplie sans borne : 4,8 × 10¹⁵ $.
- **Relu au MCP le 2026-11-27 à 13:56 UTC, avant toute lecture du jeu** :
  `screener_insider_cluster_buys` (`min_buyers=1`, tri par valeur, instantané
  du 2026-09-18) **ne sert pas `REEMF`** — il serait en tête. Hors du périmètre
  servi (`financial_metrics`), donc. Mais il sert en tête **`QUCY`** (Mainz
  Biomed) : **258 828 734 350 $** d'achats d'initiés, 1 acheteur, 2 achats, pour
  une capitalisation servie de **51,0 M$** (×5 000). Puis `SVREW` (un bon de
  souscription à 0,0102 $) à 919 M$. Le défaut est donc visible à l'écran.

## 2. Ce qu'on mesure, et la règle candidate, écrites avant la lecture

Pour chaque achat (`P`) de prix et de quantité positifs, la **référence** est la
**médiane des prix par action des AUTRES lignes du même émetteur dans le même
jeu**, codes `P`, `S` et `F` (achat, vente, retenue fiscale : les trois au prix
du marché ; les attributions et les levées d'options portent un prix d'exercice
ou zéro), prix positif, lignes du même dépôt comprises sauf la ligne elle-même.

Classes :

- `total_dans_le_prix` : prix > 100 × référence **et** prix ÷ quantité entre la
  moitié et le double de la référence (la signature de `REEMF`) ;
- `prix_lointain` : prix > 100 × référence, sans cette signature ;
- `sans_reference` : aucune autre ligne au prix du marché ; on relève alors les
  achats dont le montant (prix × quantité) dépasse **100 Md$**.

**Règle candidate** : un prix par action supérieur à 100 fois la référence, ou
un montant au-dessus de 100 Md$ sans référence, est traité comme un prix
absent — l'achat et l'acheteur restent comptés, **le montant n'entre pas dans
la valeur**, et la ligne est comptée à part. Jamais de correction (diviser par
la quantité serait fabriquer un prix que le déclarant n'a pas écrit).

## 3. Critères, poussés AVANT la lecture du jeu

Jeu `2026q1` (le dernier publié, celui de D43-2 à D45), lu par `read_form345`.

- **K1 — les cas nommés** : après la règle, la valeur de `QUCY` passe sous sa
  capitalisation servie (51,0 M$) et celle de `REEMF` sous la sienne
  (542 M$, `ticker_quote` du 2026-11-25).
- **K2 — la lecture, 100 % exigé** : chaque ligne écartée de la valeur est
  relue (quantité, prix, notes du dépôt, autres lignes du dépôt). **Aucune** ne
  doit être un prix plausible (ex. un regroupement d'actions dans le
  trimestre, qui multiplie le cours). Une seule suffit à refuser la règle.
- **K3 — innocuité** : aucun émetteur sans ligne écartée ne change de valeur ;
  acheteurs et nombre d'achats ne changent pour **aucun** émetteur.
- **K4 — ce qui reste, servi sans seuil** : les quinze premières valeurs après
  la règle, et celles qui dépassent encore leur capitalisation servie (MCP),
  nommées.

K1 à K3 tiennent, ou rien n'entre dans `app/`.

Rejouer : `python -m scripts.measure_prix_aberrants` (lecture seule,
`SEC_EDGAR_USER_AGENT` requise et jamais imprimée ; sortie 3, rien d'écrit, si
le jeu ne se lit pas).

## 4. Mesure (2026-11-27, gel `prix-aberrants-mesure.json`) — la règle est REFUSÉE

Critères poussés à 13:57 UTC (`35f79d2`), sonde lancée ensuite. Jeu `2026q1`
(dépôts du 2026-01-02 au 2026-03-31). **4 achats** écartés par la règle
(1 `total_dans_le_prix`, 3 `prix_lointain`, 0 `sans_reference`), 4 émetteurs
dont la valeur change.

| émetteur | ligne écartée | titre du papier | lecture |
|---|---|---|---|
| `MYNZ` (CIK 1874252) | 643 850 titres à 402 000 $ | Common Stock | **aberrant** : un autre dépôt du même jour déclare 685 000 titres à 1,51 $ ; 402 000 $ est un montant. Valeur 258,8 Md$ → **1,03 M$** |
| CIK 1950803 (sans symbole) | 3 841 titres à 100 000 $ | Common Shares | **aberrant** : un second dépôt déclare la même souscription à 26,03 $ (3 841 × 26,03 = 100 000) ; 384,2 M$ → 0,1 M$ |
| `PRHI` | 1 600 titres à 5 000 $ | **Series C Preferred Stock** | **prix vrai** : la note du dépôt cite 5 000 $ par action de préférence ; la référence (1,00 $) est celle de l'action ordinaire |
| `GPUS` | 33 titres à 22,83 $ | **13 % Series D Preferred** | **prix vrai** sur un autre papier ; la référence (0,185 $) est l'ordinaire |

- **K1 échoue.** `QUCY` est bien attrapé — c'est `MYNZ` dans le jeu (même
  émetteur, Mainz Biomed, CIK 1874252 ; valeur servie 258 828 734 350 $
  identique au dollar près) : le critère, écrit par symbole, l'a manqué sous
  ce nom, et passe sous sa capitalisation (1,03 M$ < 51,0 M$). Mais **`REEMF`
  n'est pas attrapé** : ses deux seules lignes au prix du marché sont les deux
  lignes aberrantes (deux dépôts, 100 149 060 titres à 24 035 774,4 $), donc
  chacune sert de référence à l'autre. 4,8 × 10¹⁵ $ restent.
- **K2 échoue, 2 sur 4** : `PRHI` et `GPUS` sont des prix vrais d'**actions de
  préférence**, comparés à la médiane de l'ordinaire. La référence ne regarde
  pas le titre du papier.
- **K3 tient** : aucune valeur ne bouge hors des 4 émetteurs ; acheteurs et
  achats inchangés partout.
- **K4** : après la règle, les premières valeurs sont `REEMF` (4,8 × 10¹⁵ $),
  `SVRE` (919 M$, servi sous `SVREW`), `WRB` (601 M$), puis des montants de 100
  à 170 M$.

**Rien n'entre dans `app/`.** Réécrire la règle sur ce que ce jeu vient de
montrer (référence au même titre du papier, plafond absolu qui attrape
`REEMF`) serait l'ajuster au résultat : la règle réécrite se juge d'abord
sur un jeu **non lu** (`2025q4`), critères poussés avant (D46-1).

**Vu hors critère** : les achats d'actions de préférence entrent dans la
valeur des « achats d'initiés » de l'action ordinaire (`PRHI` : 8 M$ sur
17,1 M$ servis ; `GPUS`), et `aggregate_insider_buys` ne lit pas
`SECURITY_TITLE`. Ce n'est pas un prix aberrant : dette à part (D47).

## 5. D46-1 — la règle réécrite, et ses critères, poussés AVANT la lecture de `2025q4`

Les deux échecs de §4 ont deux causes nommées ; la règle réécrite répond à
chacune, et à rien d'autre. Aucun seuil n'est retouché : le facteur 100 et le
plafond de 100 Md$ sont ceux de D46-0.

- **La référence ne mélange plus les papiers** (cause de K2) : médiane des prix
  des AUTRES lignes `P`, `S`, `F` du même émetteur dans le jeu **et du même
  titre du papier** (`SECURITY_TITLE`, comparé sans casse ni espaces
  multiples). Un papier qui n'a pas d'autre ligne n'a pas de référence.
- **Le plafond s'applique à toute ligne, avec ou sans référence** (cause de
  K1) : un achat dont le montant (prix × quantité) dépasse **100 Md$** est
  écarté même quand une référence existe — deux lignes aberrantes ne se
  couvrent plus l'une l'autre.

**Règle réécrite** : un achat est traité comme un prix absent si son prix
dépasse 100 fois la référence du même papier, **ou** si son montant dépasse
100 Md$. L'achat et l'acheteur restent comptés, le montant n'entre pas dans la
valeur, la ligne est comptée à part ; jamais de correction.

### Critères

**Sur deux jeux non lus par cette règle, `2025q4` puis `2025q3`** (le second
s'ajoute pour que le jugement porte sur plus que les quelques lignes d'un
trimestre ; ni l'un ni l'autre n'a servi à écrire la règle) :

- **L1 — la lecture, 100 % exigé** : chaque ligne écartée est relue une à une
  (quantité, prix, titre du papier, lignes de référence, notes du dépôt).
  **Aucune** ne doit être un prix vrai (un regroupement d'actions, un papier
  cher, un prix d'unité). Une seule suffit à refuser la règle.
- **L2 — innocuité** : aucun émetteur sans ligne écartée ne change de valeur ;
  acheteurs et nombre d'achats ne changent pour aucun émetteur.
- **L3 — la règle a été mise à l'épreuve** : au moins **3 lignes écartées**
  sur les deux jeux réunis. En dessous, la règle n'est ni acceptée ni refusée :
  elle n'a pas été jugée, et rien n'entre dans `app/`.

**Puis sur `2026q1`** (le jeu qui l'a fait naître, en contrôle seulement) :

- **L4 — les cas nommés** : `MYNZ` (CIK 1874252), le CIK 1950803 et `REEMF`
  sont écartés ; les lignes de préférence de `PRHI` et `GPUS` ne le sont pas.
- **L5** : L1 et L2 tiennent aussi sur `2026q1`.

L1 à L5 tiennent, ou rien n'entre dans `app/`. Si elles tiennent, le code va
dans `aggregate_insider_buys` (prix absent, ligne comptée à part), qui doit
alors lire les lignes `S` et `F` en plus des achats.

Rejouer : `python -m scripts.measure_prix_aberrants --quarter 2025q4 --rule d46-1`
(puis `2025q3`, puis `--zip mesures/form345-2026q1.zip`).

## 6. Mesure D46-1 (2026-11-27) — la règle réécrite est ACCEPTÉE

Critères poussés à 14:14 UTC (`12d35aa`), sonde lancée à 14:15 UTC. Gels :
`prix-aberrants-d46-1-2025q4.json`, `-2025q3.json`, `-2026q1.json`.

| jeu | ligne écartée | classe | lecture |
|---|---|---|---|
| `2025q4` | `DLPN`, 3 600 titres à 1 377 $ (référence 1,57 $, 12 lignes) | prix lointain | **faux** : la note du dépôt dit « prix moyen pondéré, de 1,33 $ à 1,43 $ » — 1,377 $ écrit sans la virgule |
| `2025q4` | `KYN`, 10 000 000 à 10 000 000 $ (4,43 % Series AAA Notes) | plafond | **faux** : note F1, « ce prix est le montant principal total des obligations achetées » |
| `2025q4` | `KYN`, 15 000 000 à 15 000 000 $ (4,60 % Series BBB Notes) | plafond | **faux** : note F4, même phrase |
| `2025q3` | `HYEX`, 13 075 920 titres à 23 536 656 $ | plafond | **faux** : 23 536 656 ÷ 13 075 920 = 1,80 $ — le total dans la case du prix |
| `2025q3` | `MKZR`, 9 000 titres à 9 000 $ (référence 4,84 $, 75 lignes) | prix lointain | **faux** : deux autres dépôts du même jour déclarent 9 000 titres à 5,10 $ — la quantité recopiée dans le prix |
| `2025q3` | `BRBR`, 1 316,48 titres à 49 999,99 $ (référence 54,18 $) | total dans le prix | **faux** : un second dépôt déclare le même achat à 37,98 $ (1 316,48 × 37,98 = 50 000) |

- **L1 tient** : 6 lignes écartées, 6 prix faux, aucun prix vrai.
- **L2 tient** sur les deux jeux : seules les valeurs des émetteurs écartés
  bougent (`DLPN` 5,02 M$ → 59 677 $, `KYN` 3,25 × 10¹⁴ $ → 711 150 $, `HYEX`
  3,08 × 10¹⁴ $ → 0, `MKZR` 81,5 M$ → 0,48 M$, `BRBR` 66,2 M$ → 0,35 M$) ;
  acheteurs et achats inchangés partout.
- **L3 tient** : 6 lignes ≥ 3.
- **L4 tient** (`2026q1`) : `REEMF` (2 lignes, plafond) 4,8 × 10¹⁵ $ → 0,
  `MYNZ` (plafond) 258,8 Md$ → 1,03 M$, CIK 1950803 (total dans le prix)
  384,2 M$ → 0,1 M$ ; `PRHI` et `GPUS` gardés (aucune autre ligne de leur
  papier de préférence, montants sous le plafond).
- **L5 tient** : ces 4 lignes sont celles relues en §4 ou au symptôme ;
  aucune autre valeur ne bouge.

**Vu hors critère** : `KYN` achète des **obligations** déclarées comme
papier non dérivé — elles entreraient dans la valeur de l'action à un prix
juste. C'est le défaut de D47 (le papier n'est pas l'ordinaire), pas un prix
aberrant.

**Code** (`aggregate_insider_buys`) : la ligne écartée est un prix absent,
comptée dans `aberrant_prices_excluded` (journal du passage,
`prix_aberrants_ecartes`) ; `read_form345` passe désormais ventes et retenues
à l'agrégat, pour la référence. Rejoué sur les trois jeux par le code servi :
3, 3 et 4 lignes écartées, valeurs identiques à la sonde pour chaque émetteur
changé et pour les quinze premiers.
