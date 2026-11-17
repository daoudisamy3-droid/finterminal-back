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

*(à remplir par la passe)*
