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

## 3. Mesure

À venir.
