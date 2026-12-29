# D299-1 — les achats d'initiés hors de portée sont-ils dans les jeux trimestriels SEC ?

Rejouable : `python -m scripts.measure_d299_jeux_trimestriels` (hors réseau : lit
le gel de D299-0 et les jeux `mesures/form345-<trimestre>.zip` ; sortie 3, rien
d'écrit, si un jeu manque). Gel : `docs/phase0/d299-1-jeux-trimestriels-inities.json`.

## 1. La question

D299-0 (`#1482`) a tranché que le plafond de 50 Form 4 reste, et désigné le
levier : une source qui connaît les codes de transaction sans lire chaque dépôt,
les « Insider Transactions Data Sets » trimestriels de la SEC (Form 3/4/5), déjà
lus la nuit pour les achats groupés (`scripts/refresh_discovery_metrics.py`,
`read_form345`). Avant toute ligne dans `app/`, trois choses à savoir : les
achats que le plafond cache y sont-ils, à l'identique ; avec quel retard un dépôt
y paraît ; et ce qu'il faudrait garder la nuit.

## 2. Protocole, écrit et poussé AVANT la lecture

**Référence** : le gel de D299-0 (`docs/phase0/d299-plafond-depots-inities.json`,
lu le 2026-12-29 entre 04:12 et 04:20 UTC), qui garde chaque ligne d'achat (code
`P`) lue dans les Form 4 des dix titres du panel, **avant les filtres** de la
route : date de transaction, quantité, prix, date de dépôt, numéro de dépôt. Rien
n'est relu sur EDGAR.

**Jeux** : `2024q4` à `2026q3`, les huit trimestres que la fenêtre de 730 jours
(du 2024-12-29 au 2026-12-29) touche et que la SEC a publiés ; `2026q4` n'existe
pas encore. Déjà téléchargés dans `mesures/` (gitignoré) par les sondes
précédentes. Lus par `NONDERIV_TRANS.tsv`, `SUBMISSION.tsv`.

**Appariement** : une ligne du gel et une ligne du jeu sont la même si elles ont
le même numéro de dépôt, le code `P`, la même date de transaction, la même
quantité (à l'action près) et le même prix (à 0,0001 $ près). Deux lignes
identiques d'un même dépôt sont comptées en multiensemble.

**« Hors de portée »** : un achat est hors de portée à `K = 50` si sa date de
dépôt précède la fenêtre effective servie par D299-0 à 730 jours
(`2026-12-29 − window_days_effective`). Une date de dépôt égale à la borne est
dite « à la borne » et comptée à part (l'ordre des dépôts d'un même jour n'est
pas dans le gel).

**Critères, fixés avant de lire** :

- **C1 — présence.** Chaque achat du gel déposé au plus tard le 2026-09-30 est
  retrouvé dans les jeux, mêmes date, quantité et prix. **Passe** si 100 %, et
  en particulier tous les achats hors de portée d'EOG, ADBE, BSX et NAVN. Un
  achat absent est nommé avec son numéro de dépôt.
- **C2 — rien de plus.** Pour chaque émetteur du panel, les lignes `P` des
  jeux dont le dépôt tombe dans la fenêtre couverte (2024-12-29 au 2026-09-30)
  et qui ne sont pas dans le gel. **Passe** si aucune ligne de Form 4 n'est en
  plus ; les lignes de Form 5 et d'amendements (`4/A`) sont comptées à part,
  puisque la route ne lit que des Form 4. Émetteur : le CIK des dépôts du gel,
  sinon celui que `SUBMISSION.tsv` associe au symbole.
- **C3 — retard.** La date que chaque jeu se donne lui-même (horodatage des
  fichiers de l'archive) moins la fin de son trimestre. La partie que la route
  devrait encore lire en direct court du début du premier trimestre non publié
  jusqu'au jour de la requête : au pire, un trimestre plus ce retard. **Passe**
  si ce pire est ≤ 180 jours, la fenêtre par défaut, sur laquelle D299-0 a
  mesuré qu'aucun titre du panel n'atteint 50 dépôts (36 au plus, EOG).
- **C4 — taille, une mesure et pas un critère.** Par trimestre : lignes
  `NONDERIV_TRANS` au code `P` ou `S`, tout le marché et panel seul, et leur
  poids en JSON compact sur les seuls champs qu'un stockage nocturne garderait
  (dépôt, émetteur, date, code, quantité, prix, détention, nature). Le choix du
  périmètre (marché entier ou titres suivis) se fera sur ce chiffre.

Ce que la mesure ne dit pas : si les filtres de la route (quantité nulle, plan
d'achat, doublons entre dépôts) rendent le même verdict sur les lignes des jeux
que sur le XML. `form345_declaration` existe déjà pour cela côté achats groupés ;
le lot de code le rejouera.

## 3. Mesure — lue le 2026-12-29 vers 05:10 UTC, hors réseau, depuis le poste

Protocole poussé avant la lecture (`15877e26`). Huit jeux lus, 228 801 lignes
`P`/`S` ; 78 achats du gel déposés dans la fenêtre couverte, dont 57 hors de
portée à `K = 50`. Aucun « à la borne ».

**C1 — présence : échoue tel qu'écrit, 65 sur 78.** Les 13 absents ont tous
leur dépôt dans les jeux, la même date et la même quantité : **seul le prix
diffère, et toujours de moins d'un demi-centime** (écart maximal 0,0049 $). Le
jeu SEC sert le prix **arrondi au centime** quand le XML du Form 4 en porte
quatre décimales : 49,2195 → 49,22 ; 390,3445 → 390,34 ; 443,976 → 443,98 ;
12,7248 → 12,72. La tolérance de 0,0001 $ fixée avant la lecture ne le
prévoyait pas. **Seconde lecture, après la mesure et nommée comme telle**, au
demi-centime : **78 sur 78, et les 57 hors de portée tous retrouvés.**

| titre | achats couverts | hors de portée à `K = 50` | retrouvés (0,0001 $ / au centime) | jeux |
|---|---|---|---|---|
| EOG | 2 | 2 (dépôt du 2025-10-27) | 2 / 2 | 2025q4 |
| TMDX | 5 | 0 | 5 / 5 | 2025q3, 2025q4, 2026q3 |
| BSX | 11 | 1 (dépôt du 2025-02-13) | 3 / 11 | 2025q1, 2026q2, 2026q3 |
| ADBE | 4 | 3 (dépôts du 2025-01-30 et du 2025-03-21) | 0 / 4 | 2025q1, 2026q2 |
| PODD | 6 | 1 | 6 / 6 | 2025q4 à 2026q3 |
| NAVN | 50 | 50 | 49 / 50 | 2025q4, 2026q1 |
| TTAN, RS, MPWR | 0 | — | — | — |

`RIO` n'a aucun dépôt dans les jeux (émetteur étranger), comme dans le gel.

**C2 — rien de plus : échoue tel qu'écrit, 13 lignes de Form 4 en plus ; ce
sont les 13 mêmes.** Chacune porte un numéro de dépôt du gel, la date et la
quantité d'un achat « absent » de C1, et son prix au centime. Au demi-centime :
**0 ligne en plus** sur les neuf émetteurs, aucun Form 5 ni `4/A`. TTAN, RS et
MPWR, dont le gel n'a lu aucun achat en 730 jours, n'en ont aucun dans les jeux
non plus.

**C3 — retard : passe.** Date que chaque jeu se donne, moins la fin de son
trimestre :

| jeu | 2024q4 | 2025q1 | 2025q2 | 2025q3 | 2025q4 | 2026q1 | 2026q2 | 2026q3 |
|---|---|---|---|---|---|---|---|---|
| horodatage | 21/07/2025 | 21/07/2025 | 21/07/2025 | 13/11/2025 | 05/01/2026 | 06/04/2026 | 03/07/2026 | 03/10/2026 |
| jours | 202 | 112 | 21 | 44 | 5 | 6 | 3 | 3 |

Les trois premiers partagent le même jour : la SEC les a **reconstruits** le
2025-07-21, leur horodatage n'est pas leur parution, et ils sont écartés du
calcul. Sur les cinq autres, le pire est **44 jours** (2025q3) ; les quatre
derniers paraissent en 3 à 6 jours. La partie à lire en direct court donc au
pire sur **136 jours** (un trimestre plus 44), sous les 180 de la fenêtre par
défaut, où D299-0 n'a vu aucun titre du panel atteindre 50 dépôts (36 au plus).

**C4 — taille (mesure).** Huit trimestres, tout le marché : **228 801 lignes**
`P`/`S` (4 861 à 6 443 achats et 17 168 à 27 601 ventes par trimestre, 2 606 à
2 975 émetteurs), **52,8 Mo** en JSON compact sur les huit champs retenus, soit
5,4 à 7,6 Mo par trimestre. Le panel seul : **1 187 lignes, 275 Ko**.

## 4. Ce que la mesure tranche

1. **Les jeux trimestriels portent les achats que le plafond cache**, tous :
   l'achat EOG du 2025-10-27 (3 actions à 107,64 $ et 4 à 107,97 $, jeu
   2025q4), les trois d'ADBE, celui de BSX, les cinquante de NAVN.
2. **Le prix y est arrondi au centime.** Un lot qui sert la partie ancienne de
   la fenêtre depuis les jeux doit le dire (le prix d'un achat de 186 240 actions
   à 48,3323 $ sort à 48,33 $, soit 428 $ d'écart sur 9,0 M$) et ne jamais
   mêler, pour un même dépôt, une ligne du XML et une ligne du jeu. Une
   comparaison entre les deux sources se fait au demi-centime.
3. **Le retard ne coûte pas de portée** : au pire 136 jours restent à lire en
   direct, et cette part tient sous le plafond de 50 sur tout le panel.
4. **Le périmètre se choisit sur 52,8 Mo contre 275 Ko.** La route `/insiders`
   accepte n'importe quel titre US, donc seul le marché entier la sert partout ;
   les titres suivis suffisent au portefeuille et à la watchlist. C'est le
   premier choix du lot de code (D299-2), avec la table, son seuil d'âge dans
   `/health` et le surveillant — les trois, ou rien.
5. **Ce que la mesure ne dit pas** reste vrai : les filtres de la route
   (quantité nulle, plan d'achat, doublons entre dépôts) n'ont pas été rejoués
   sur les lignes des jeux. `form345_declaration` les sert déjà aux achats
   groupés ; D299-2 devra montrer que le verdict de C4 de D299-0 (TTAN, ADBE,
   NAVN) est le même, lu depuis les jeux.
