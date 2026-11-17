# Phase 0 — R24 : l'estimation du PIB en temps réel (GDPNow)

Ligne **R24** de `docs/chantiers.md` (feuille « Estimation du PIB en temps
réel », P2, Macro › Cycle & récession, source annoncée « FRED GDPNOW »).
Découpée le 2026-11-17 : **R24-0** (cette mesure), R24-1 (back), R24-2 (front).

**Ce protocole est commité et poussé AVANT la mesure.** Les sections 1 à 4 ne
bougent plus après ce commit ; la section 5 reçoit les résultats.

## 0. D'où part la ligne

- **La doctrine écartait GDPNow** (`docs/macro-extended.md`, « Séries
  écartées » : « l'estimation d'un modèle pour un trimestre non publié, donc
  une prévision »). **Daoudi a levé l'interdit sous condition** sur `#309`
  (2026-11-17 00:00 UTC) : « Recheck pour voir si c'est une bonne idée ; si ça
  l'est, je te donne l'autorisation de l'appliquer et donc de passer
  l'exception. » Cette Phase 0 est ce « recheck » : elle doit pouvoir conclure
  **non**, et ses seuils sont fixés ici avant de lire les erreurs.
- **Le terminal ne sert aucune croissance du PIB** : le registre étendu porte
  4 séries trimestrielles (SLOOS ×2, profits ×2), aucun PIB (mesuré au lot
  10b, `docs/phase0/regime-macro-mesure.md`).
- **Ce qui a été sondé avant ce commit, et dit ici pour que la mesure ne s'en
  cache pas** (2026-11-17 vers 00:15 UTC, depuis le poste, `curl_cffi`) :
  1. `fredgraph.csv?id=GDPNOW` répond 200 sans clé : 62 trimestres, de
     2011-07-01 à 2026-10-01 (dernier point 3,4810). Une valeur par trimestre,
     **aucune date d'estimation** dans l'export.
  2. La fiche publique `fred.stlouisfed.org/series/GDPNOW` porte
     « Updated: Nov 9, 2026 11:02 AM CST » et « Next Release Date: Nov 17,
     2026 », et sa note dit que la valeur historique d'un trimestre est **la
     dernière estimation avant l'estimation avancée du BEA** (« advance
     estimate »), la valeur courante étant révisée plusieurs fois par
     trimestre.
  3. L'Atlanta Fed publie le classeur du modèle,
     `GDPTrackingModelDataAndForecasts.xlsx` (200, **10,99 Mo**), dont trois
     onglets suffisent : `TrackRecord` (« out of sample forecast errors of
     model's final nowcasts before advance GDP release since 2011q3 » : le
     trimestre, l'estimation finale, l'estimation avancée du BEA, la date de
     publication, l'erreur), `CurrentQtrEvolution` (chaque estimation du
     trimestre en cours, **datée**, avec les publications qui l'ont fait
     bouger) et `TrackingArchives` (les mêmes, archivées, depuis 2014).
  4. Vu en passant, et à chiffrer par la mesure, pas à supposer : FRED montre
     **4,2373 pour 2025T4**, la ligne 2025T4 de `TrackRecord` porte **2,9990**.
     Et deux dates de publication de `TrackRecord` (2026T3, 2024T3) tombent le
     jour même de la fin du trimestre, ce que le BEA ne fait jamais.
- **Les millésimes de FRED (ALFRED) exigent la clé**, absente du poste
  (`docs/doctrine-agent.md`). Le classeur de l'Atlanta Fed les remplace pour
  cette mesure : il date chaque estimation lui-même.

## 1. Panel et lecture

Une seule passe, `.venv/Scripts/python -m scripts.measure_gdpnow --fetch`,
depuis le poste. Elle fige dans `docs/phase0/gdpnow-brut.json` :

- l'export `fredgraph.csv` de `GDPNOW` (tous les points) et de
  `A191RL1Q225SBEA` (croissance du PIB réel au millésime courant, depuis
  2011-07-01) ;
- de la fiche FRED de `GDPNOW` : le texte « Updated: … » et « Next Release
  Date: … » tels quels ;
- du classeur de l'Atlanta Fed : taille, SHA-256, durée de téléchargement et
  de lecture des trois onglets, puis `TrackRecord` (lignes de données),
  `CurrentQtrEvolution` (date, publications, estimation) et, de
  `TrackingArchives`, la date et la colonne du PIB de chaque ligne.

Puis, sans réseau, `.venv/Scripts/python -m scripts.measure_gdpnow` relit le
brut et écrit `docs/phase0/gdpnow.json`. Le classeur lui-même n'est pas
commité (11 Mo) : son empreinte et sa date sont dans le brut, et
`docs/sources/atlantafed-gdpnow-trackrecord.md` transcrit les seuls passages
utilisés.

## 2. Ce qui est mesuré

1. **S1 valeur et date courantes** : la valeur FRED du trimestre en cours,
   la date « Updated » de la fiche, et la date de la ligne de
   `CurrentQtrEvolution` dont l'estimation égale la valeur FRED (au 1e-3) ;
   la dernière ligne de `CurrentQtrEvolution` (date et valeur).
2. **S2 retard de FRED** : jours calendaires entre la dernière estimation de
   l'Atlanta Fed et celle que FRED sert.
3. **S3 accord de l'historique** : pour chaque trimestre de `TrackRecord`,
   écart entre la valeur FRED et l'estimation finale du classeur ; nombre de
   trimestres à plus de 0,001 point, et lesquels.
4. **S4 précision** (écart = estimation avancée du BEA − estimation finale du
   modèle), sur tous les trimestres de `TrackRecord` puis **hors 2020** (les
   quatre trimestres du Covid) : erreur absolue moyenne (EAM), racine de
   l'erreur quadratique moyenne, biais moyen, part des trimestres à moins de
   1 point, et **part des trimestres où le signe** (croissance ou
   contraction) est le bon.
5. **S5 le point de comparaison naïf** : la même EAM pour la prévision
   « le trimestre ressemblera au précédent » (estimation avancée du trimestre
   précédent, lue dans la même colonne de `TrackRecord`).
6. **S6 révisions dans le trimestre** : pour le trimestre en cours et chacun
   des quatre derniers trimestres archivés, nombre d'estimations, première et
   dernière, plus haute et plus basse.
7. **S7 révision ultérieure du BEA** : écart entre l'estimation avancée de
   `TrackRecord` et le millésime courant de `A191RL1Q225SBEA`, même trimestre
   (EAM) — pour dire contre quoi le modèle est jugé.
8. **S8 taille** : poids en JSON compact (`separators=(",", ":")`) d'une
   réponse servant la valeur courante, sa date, l'évolution du trimestre en
   cours et le palmarès entier.

## 3. Critères, fixés avant la mesure

**La question de Daoudi — « est-ce une bonne idée ? » — se tranche par C1 et
C2. Si l'un des deux tombe, la ligne se clôt sans code.**

- **C1 utile** — hors 2020, l'EAM du modèle est **≤ 1,0 point** et le signe
  est le bon sur **≥ 90 %** des trimestres.
- **C2 meilleur que rien** — hors 2020, l'EAM du modèle est **plus basse
  d'au moins 25 %** que celle de la prévision naïve (S5). Un modèle qui ne
  bat pas « comme le trimestre d'avant » n'apporte rien qu'une série publiée
  n'apporte déjà.
- **C3 datable** — la valeur servie peut porter la date de l'estimation : la
  ligne de `CurrentQtrEvolution` égale à la valeur FRED existe, et sa date
  est à **≤ 1 jour** de la date « Updated » de la fiche. Sinon FRED sert une
  valeur dont la date n'est pas établie, et la source devient le classeur.
- **C4 frais** — S2 **≤ 3 jours**. Sinon la source est le classeur de
  l'Atlanta Fed (jeu reconstruit : cron, seuil dans `/health`,
  `cron-watchdog`), et FRED n'est pas lu.
- **C5 historique cohérent** — S3 : **≥ 95 %** des trimestres d'accord au
  1e-3. Sinon le palmarès servi vient de `TrackRecord`, jamais de FRED, et
  les trimestres en désaccord sont nommés.
- **C6 taille** — la réponse de S8 sous **20 Ko** en JSON compact.

Un critère que la passe ne peut pas lire (source muette, onglet absent) sort
`null` avec sa raison, et le script sort en **3** au lieu de conclure.

## 4. Ce qui n'est pas mesuré

- **Les millésimes FRED à la date de l'estimation** (`realtime_start` de
  l'API, ALFRED) : la clé manque au poste. C3 les remplace par la date du
  classeur ; la route de R24-1 lira `last_updated` par l'API et le premier
  appel servi le vérifiera.
- **La disponibilité depuis Railway** de `atlantafed.org` : non sondée ici ;
  ne compte que si C3 ou C4 tombe.
- **Une lecture de marché** : aucun seuil, aucun régime, aucune « récession
  annoncée » n'est tiré de l'estimation. Elle se sert, étiquetée « estimation
  de modèle », à côté des séries publiées et jamais mêlée à elles.
- Les autres modèles (New York Fed Staff Nowcast, St. Louis Fed ENI) : hors
  feuille.

## 5. Résultats

Passe unique le 2026-11-17 à 00:09:38 UTC (`--fetch`), depuis le poste ;
gel `docs/phase0/gdpnow-brut.json` (194 Ko, dont 1 909 estimations archivées),
résultats `docs/phase0/gdpnow.json`. Toutes les adresses ont répondu 200.
Classeur : 10 987 247 octets, SHA-256 `891ed121…ccc8990`, 2,8 s de
téléchargement, 0,85 s de lecture des trois onglets. **Les six critères
passent.** Deux mesures marquées « hors protocole » ont été ajoutées APRÈS
lecture des premiers résultats (S3d, S9) ; elles ne changent aucun critère,
elles changent ce que R24-1 doit servir.

### 5.1 La question de Daoudi (C1, C2 passent)

| hors 2020 (57 trimestres, 2011T3–2026T3) | modèle | prévision naïve |
|---|---|---|
| erreur absolue moyenne | **0,611 pt** | 1,512 pt (56 trim.) |
| racine de l'erreur quadratique | 0,835 pt | — |
| biais moyen (BEA − modèle) | +0,023 pt | — |
| trimestres à moins de 1 point | 82,5 % | — |
| signe (croissance ou contraction) juste | **96,5 %** | — |

- **C1** : 0,611 ≤ 1,0 et 96,5 % ≥ 90 % → passe.
- **C2** : sur les 56 mêmes trimestres, 0,608 contre 1,512, soit **59,8 %
  de mieux** (seuil 25 %) → passe.
- Avec 2020 (61 trimestres) : EAM 0,762, racine 1,145 — exactement les deux
  chiffres que l'Atlanta Fed imprime sous son palmarès, ce qui recoupe le
  calcul. Les trois pires écarts sont de 2020 (−3,89 ; −3,81 ; −3,15) ; hors
  2020, 2025T1 (+2,46) et 2011T4 (−2,42).

### 5.2 Datable et frais (C3, C4 passent)

- FRED sert **3,4810 pour 2026T4**, fiche « Updated: Nov 9, 2026 11:02 AM
  CST » ; l'estimation du classeur égale au 1e-3 est celle du **2026-11-09**
  (« Wholesale trade », 3,48096), qui est aussi la **dernière** du classeur.
  Écart de date : 0 jour ; retard de FRED : 0 jour.
- Une seule observation : ce que vaut le retard de FRED d'habitude n'est pas
  mesuré (il faudrait ALFRED). R24-1 servira `last_updated` de l'API, jamais
  la date du jour.

### 5.3 L'historique FRED (C5 passe, avec deux trimestres nommés)

59 trimestres sur 61 d'accord au 1e-3 (96,7 %). Les deux autres, datés par
S3d :

| trimestre | FRED | palmarès | FRED égale l'estimation du |
|---|---|---|---|
| 2025T4 | 4,2373 | 2,9990 | **2026-01-29** — la date prévue de l'estimation avancée ; le BEA l'a publiée le 2026-02-20 (calendrier décalé), et le modèle a encore tourné jusqu'au 2026-02-19 |
| 2017T3 | 2,7182 | 2,5201 | **2017-10-25**, deux jours avant la publication du 2017-10-27 |

**FRED fige donc parfois une estimation antérieure à la finale.** Le palmarès
servi vient du classeur, jamais de FRED.

Et le palmarès lui-même porte **deux dates de publication fausses** (S3b) :
2026T3 et 2024T3 y sont datés du dernier jour du trimestre (2026-09-30,
2024-09-30), là où les archives du même classeur portent 2026-10-29 et
2024-10-30. R24-1 prend la date des archives.

### 5.4 Ce que le palmarès ne dit pas (S6, S9 — hors protocole)

Le palmarès juge la **dernière** estimation, faite la veille de la
publication. Or l'estimation bouge beaucoup dans le trimestre (S6) :

| trimestre | estimations | première | dernière | plus basse – plus haute |
|---|---|---|---|---|
| 2025T4 | 23 | 2,97 (23/12) | 3,00 (19/02) | 2,68 – 5,45 |
| 2026T1 | 30 | 3,13 (20/02) | 1,24 (29/04) | 0,95 – 3,21 |
| 2026T2 | 40 | 3,70 (30/04) | 1,54 (28/07) | 1,14 – 4,30 |
| 2026T3 | 38 | 4,95 (30/07) | 3,27 (28/10) | 3,27 – 6,18 |
| 2026T4 (en cours) | 6 | 3,22 (29/10) | 3,48 (09/11) | 3,22 – 3,74 |

Erreur selon le délai restant avant l'estimation avancée (S9), hors 2020,
1 753 estimations archivées de 2014T2 à 2026T3 :

| délai avant la publication | estimations | EAM | à moins de 1 point |
|---|---|---|---|
| plus de 60 jours | 574 | **1,295 pt** | 46,9 % |
| 30 à 60 jours | 589 | 0,969 pt | 62,1 % |
| moins de 30 jours | 590 | 0,674 pt | 78,0 % |

**À plus de 60 jours, le modèle ne fait que 14 % de mieux que la prévision
naïve** (1,295 contre 1,512). C'est le cas aujourd'hui : l'estimation du 9
novembre porte sur un trimestre publié fin janvier. Ce n'est pas un motif de
refus — les critères fixés d'avance passent — mais **R24-1 doit servir
l'erreur qui correspond au délai de l'estimation affichée**, pas l'EAM du
palmarès seul, sinon le chiffre paraîtrait deux fois plus sûr qu'il ne l'est.

### 5.5 Contre quoi le modèle est jugé (S7)

L'estimation avancée du BEA est elle-même révisée : **0,953 point** d'écart
absolu moyen entre elle et le millésime courant de `A191RL1Q225SBEA`, sur les
61 trimestres. Le modèle vise la première publication, pas la valeur
définitive ; le payload le dira.

### 5.6 Taille (C6 passe)

Valeur, date, six estimations du trimestre, 61 lignes de palmarès et la
précision : **5 309 octets** en JSON compact.

## 6. Ce que R24-1 en retient

1. **L'exception à la doctrine est prise** (`docs/macro-extended.md`, « GDPNow :
   l'exception du 2026-11-17 ») : C1 et C2 répondent oui à la question de
   Daoudi.
2. **Valeur courante : FRED `GDPNOW` par l'API** (clé présente en
   production), `last_updated` de la série comme date d'estimation, jamais
   l'heure de lecture.
3. **Palmarès, évolution du trimestre et erreur par délai : le classeur de
   l'Atlanta Fed** — ni FRED (§5.3), ni un chiffre figé dans le code (il change
   chaque trimestre). 11 Mo et ~3,6 s à froid : lu à la requête derrière un
   cache de 24 h, ou jeu reconstruit avec ses trois pièces (règle 3) ; à
   trancher par R24-1 selon que `atlantafed.org` répond depuis Railway, ce que
   cette Phase 0 ne sait pas. Classeur muet : la valeur FRED reste servie,
   les blocs du classeur sortent `null` avec leur raison.
4. **Étiquette** : `kind: "model_estimate"`, une route ou un bloc à part,
   jamais une ligne de `EXTENDED_SERIES` (elle se mêlerait aux séries
   publiées du groupe `cycle`), aucun seuil, aucun régime.

## 7. Complément R24-1a : l'erreur selon la position dans le trimestre

**Protocole commité et poussé AVANT la mesure** (2026-11-17). R24-1 est
découpée en R24-1a (cette mesure et le module pur) et R24-1b (clients, route,
outil MCP).

### 7.1 Pourquoi

S9 classe chaque estimation par les jours qui la séparent de l'estimation
avancée du BEA. **Pour l'estimation en cours, cette date n'est pas connue** :
le classeur ne la porte pas (onglets `CurrentQtrEvolution`, `ChartCalculation`,
`TrackingArchives` relus le 2026-11-17 : seules les dates passées y sont), et
le calendrier FRED servi par `macro_calendar` (`release_id` 53) s'arrête au
2026-12-31 le 2026-11-17 — la publication de 2026T4, fin janvier, n'y est pas.
Et Phase 0 §5.3 a vu une date prévue décalée de trois semaines (2025T4).
L'erreur au délai que R24-1 doit servir (§5.4) se mesure donc sur une date
**connue au moment de l'estimation** : la **fin du trimestre estimé**.

### 7.2 Ce qui est mesuré (S10, S11)

Même gel (`docs/phase0/gdpnow-brut.json`), sans réseau, mêmes estimations
qu'en S9 (archives hors 2020, trimestres du palmarès), mêmes erreurs
(estimation avancée du BEA − estimation du jour).

- **S10** : `d` = fin du trimestre − date de l'estimation, en jours
  calendaires. Trois classes, fixées ici : **`d > 30`** (plus d'un mois avant
  la fin du trimestre), **`0 ≤ d ≤ 30`**, **`d < 0`** (après la fin du
  trimestre). Par classe : nombre d'estimations, EAM, part à moins de 1 point.
- **S11** : délai entre la fin du trimestre et la date de publication des
  archives (médiane, minimum, maximum), pour dire à quoi la classe S10
  correspond en délai S9.

### 7.3 Critères

- **C7 ordonné** : l'EAM décroît strictement de `d > 30` à `0 ≤ d ≤ 30` puis
  à `d < 0`. Sinon la classe ne dit rien de la confiance et R24-1b sert
  l'erreur du palmarès seule, nommée « dernière estimation avant publication ».
- **C8 assez d'estimations** : chaque classe ≥ 200 estimations.

Si C7 et C8 passent, R24-1b sert, à côté de la valeur, l'EAM de la classe de
son estimation, la classe nommée, et les trois classes.

### 7.4 Résultats

Passe du 2026-11-17, sans réseau, sur le gel du 2026-11-17 à 00:09:38 UTC :
`.venv/Scripts/python -m scripts.measure_gdpnow_horizon --workbook mesures/gdpnow.xlsx`
(code 0), résultats `docs/phase0/gdpnow-horizon.json`. **C7 et C8 passent.**

| position de l'estimation (hors 2020) | estimations | EAM | à moins de 1 point |
|---|---|---|---|
| plus de 30 jours avant la fin du trimestre | 574 | **1,311 pt** | 46,0 % |
| 0 à 30 jours avant la fin du trimestre | 588 | 0,921 pt | 63,8 % |
| après la fin du trimestre | 591 | 0,707 pt | 77,2 % |

- Les mêmes 1 753 estimations qu'en S9, et presque les mêmes chiffres (1,295 /
  0,969 / 0,674) : **S11** le dit, la publication tombe **28 jours** après la
  fin du trimestre en médiane (25 au moins ; 84 au plus, 2025T3, l'année du
  calendrier décalé). La fin du trimestre est donc un repère équivalent, et
  connu d'avance.
- L'estimation du 2026-11-09 (2026T4) est à **52 jours** de la fin du
  trimestre : classe « plus de 30 jours », **1,31 pt** d'erreur moyenne — deux
  fois l'EAM du palmarès (0,611).
- **Le module servi relit le classeur comme la sonde de la Phase 0** :
  `parse_workbook` de `app/services/gdpnow.py`, rejoué sur le classeur
  téléchargé le 2026-11-17 (même `Last-Modified` que le gel, 2026-11-09 15:51
  GMT, 10 987 247 octets), rend 61 lignes de palmarès, 6 estimations du
  trimestre et 1 909 archives, **identiques au gel**.
