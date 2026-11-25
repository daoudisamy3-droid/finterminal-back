# `universe` alimentée depuis B3 — rendre visibles 154 jeux de ratios invisibles

`CLAUDE.md` n'est pas versionné : **ce fichier est l'exemplaire de référence de
la décision.** Les mesures qui la justifient vivent dans
`docs/phase0/b3-universe-orphelins.md`, avec leurs deux JSON.

**Chantier** : « CHANTIER C », arbitré le 2026-10-03.
**Code** : `app/services/b3_universe.py` (logique pure),
`scripts/refresh_b3_universe.py` (ingestion, **simulation par défaut**),
`app/services/b3_listed.py` (transport et garde B3, inchangé).

---

## 1. Le problème, mesuré en production le 2026-10-03

| mesure | valeur |
|---|---|
| symboles dans `cvm_financial_metrics` | **512** |
| dont AUCUNE ligne dans `universe` | **180** |
| dont porteurs d'un ROE exploitable | **157** |
| `universe` total | 112 687 |
| `universe` sur `mic='BVMF'` | 1 453 (dont 659 BDR en suffixe `34`) |
| `universe.snapshot_date_source` | `github_commit` 112 680, `github_commit_never_updated` 7 |

Le screener part d'`universe` en LEFT JOIN (`app/routes/screener.py`,
`CVM_JOIN = CvmFinancialMetrics.symbol == Universe.symbol`). **Sans ligne dans
`universe`, ces jeux de ratios sont structurellement invisibles** — aucune
requête, aucun filtre, aucun tri ne peut les ramener. Ce n'est pas un défaut de
couverture, c'est un défaut de jointure.

## 2. Le levier : 134 appels, pas l'annuaire paginé

`cvm_financial_metrics` porte déjà `cvm_code` par symbole, et les 180
orphelins se replient sur **134 codes CVM distincts** : un `GetDetail` par
code, **134 appels**, contre les 3 525 appels / ~26 min qu'aurait coûtés
`GetInitialCompanies`. L'annuaire paginé n'est pas nécessaire à ce chantier, et
son piège `pageSize >= 150` (HTTP 200, 91 octets, `results: []`,
`totalRecords: null`) n'a donc pas à être affronté.

**Simulation du 2026-10-03** : 134 appels, **0 fiche vide, 0 échec**,
**177 corroborés, 3 refusés**. Latence remesurée à part sur 10 appels : médiane
**0,414 s**, moyenne **0,473 s** pause de politesse comprise, soit **~63 s**
pour les 134.

## 3. B3 ne date pas son annuaire — c'est une mesure, pas une supposition

`GetDetail` sert 23 clés. Les deux seules qui portent une date ne datent pas le
jeu :

| clé | ce qu'elle porte | verdict |
|---|---|---|
| `lastDate` | `02/10/2026 23:10:45` — **131 valeurs distinctes sur 134 fiches, toutes du jour** | horodatage de la FICHE |
| `dateQuotation` | `07/09/1971`, `11/10/2023`… | date de PREMIÈRE cotation |

Aucune ne peut jouer le rôle de `snapshot_date`. Les autres clés utiles :
`companyName` (0 vide), `code` + `otherCodes` (le troisième témoin), `cnpj`,
`industryClassification` (**toujours 3 niveaux, 0 vide, en portugais**),
`industryClassificationEng` (**null 177/177**), `activity` (**168/177**),
`status` (`'A'` 177/177), `hasQuotation` (`'S'` 177/177),
`describleCategoryBVMF` (null 177/177), `market` (segment de gouvernance :
`BOLSA` 77, `NOVO MERCADO` 66, `BOVESPA NIVEL 2` 16, `SOMA` 10,
`BOVESPA NIVEL 1` 8).

---

## 4. Les arbitrages

### A1 — La provenance est une COLONNE DÉDIÉE, pas une valeur de `snapshot_date_source`

`snapshot_date_source` répond à « **comment connaît-on la DATE** de cette
ligne ». « **Qui a fourni la ligne** » est une autre question. Les confondre est
exactement ce que la PR #136 a refusé en servant `metrics_source` par ligne
plutôt qu'en déduisant la source du suffixe du symbole — et le suffixe est
particulièrement muet ici : `universe` porte déjà **1 453 lignes `.SA` venues de
FinanceDatabase**, dont 659 BDR.

→ **`universe.provenance`**, `String`, **NOT NULL**, indexée, **défaut
serveur `'financedatabase'`**. C'est le défaut qui porte la migration : les
112 687 lignes existantes la reçoivent sans qu'aucun script ne les parcoure.

**Les DEUX défauts sont déclarés, et ils ne couvrent pas le même chemin.**
`server_default` écrit `'financedatabase'` sur les 112 687 lignes au moment de
l'`ALTER TABLE`, et sur tout `INSERT` SQL brut qui omet la colonne ; `default`
(côté Python) est ce qui fait qu'un `Universe.__table__.insert()` sans la clé
n'arrive pas en `NULL` sur une colonne `NOT NULL`. Retirer l'un en le croyant
redondant casse l'autre chemin.

**Et le piège, mesuré sur la CI de ce lot** : un défaut ne s'applique qu'à une
clé **ABSENTE** du dict. Une clé **présente à `None`** est refusée, et aucun
défaut ne peut la rattraper — mesuré, une ligne sans la clé ressort à
`'financedatabase'`, la même ligne avec `provenance=None` est refusée par la
contrainte. `tests/test_screener_bresil.py` bâtissait ses lignes sur un
`{colonne: None for colonne in Universe.__table__.columns}`, qui défait le
défaut par construction : 16 erreurs de setup, une seule ligne de fixture en
cause. La correction appartenait donc à la **fixture** et pas à la colonne, et
`tests/test_b3_universe.py` épingle désormais les deux moitiés — pour que
personne ne « répare » le cas en rendant la colonne nullable, ce qui rouvrirait
la vraie faille : une ligne d'univers dont on ne sait plus qui l'a fournie.

→ **`scripts/refresh_universe.py` l'écrit EXPLICITEMENT** dans ses lignes, donc
dans le `set_` de son upsert `DO UPDATE`. Sans ça, une ligne posée par ce
chantier que FinanceDatabase rattraperait un jour garderait `b3_listed`,
c'est-à-dire une provenance **devenue fausse** — et une provenance fausse ne se
remarque pas, contrairement à une absente. Le cas arrivera : `docs/cvm-bresil.md`
§6.3 dit que le trou est celui de l'amont, et un amont se répare.

### A2 — `snapshot_date_source = 'b3_get_detail_run'`, une valeur NEUVE

B3 ne date pas son annuaire (§3). La date d'une ligne B3 est donc celle de
l'ingestion, et **ce n'est pas un échec de lecture** : c'est la nature de la
source.

Réutiliser `SNAPSHOT_SOURCE_RUN` (`ingestion_run`) serait mentir — cette
valeur-là signifie « l'API GitHub était indisponible », un incident.

**Et le front doit tester la valeur d'ÉCHEC, pas l'inégalité au chemin
heureux.** `finterminal-front/src/components/screener/ScreenerFooter.jsx` fait
`snapshotDateSource !== 'github_commit'` pour afficher « la date du dataset
amont n'a pas pu être lue » : une lecture plus FINE s'y annoncerait comme une
panne. Le correctif est dans le dépôt front, **hors de ce lot**.

Mesure qui borne le risque dans l'intervalle : `read_snapshot`
(`app/models/universe.py`) sert la date la **plus ancienne** des tranches non
abandonnées. Les 177 lignes B3 étant datées du jour, **le screener ne servira
pas `b3_get_detail_run` tant qu'une tranche FinanceDatabase sera plus vieille**
— c'est-à-dire en pratique toujours. L'écran ne casse donc pas le jour de
l'ingestion ; il casserait le jour où ce ne serait plus vrai, et c'est
exactement le genre de bombe à retardement qu'on ne laisse pas armée.

### A3 — Le secteur B3 n'entre PAS dans `sector` / `industry`

`universe.sector` porte du **GICS en anglais** (`Real Estate` 113, `Financials`
76, `Information Technology` 44) et **alimente un filtre servi** : le screener
filtre par secteur et sert la liste des secteurs au front. B3 sert sa propre
taxonomie, **en portugais**, à trois niveaux
(`Utilidade Pública / Energia Elétrica / Energia Elétrica`), et
`industryClassificationEng` est **null 177/177**.

L'y écrire empoisonnerait le filtre : `sector=Utilities` ne trouverait pas
`AESO3`, et la liste gagnerait ~40 valeurs portugaises à côté des onze GICS.

→ `sector` et `industry` restent **`NULL`** (mesuré à l'ingestion :
`sector_ecrits: 0`). Un `null` se voit ; une valeur dans la mauvaise langue se
propage. La classification n'est pas perdue : elle part dans `summary` (A4).

**Coût assumé** : ces 177 lignes ne répondront à **aucun filtre sectoriel** tant
qu'une correspondance B3→GICS n'aura pas été construite. C'est un chantier
distinct, et il demande une table de correspondance, pas une devinette.

### A4 — `summary` reçoit la classification B3 puis l'activité

`summary` est du `Text` libre, rempli sur 1 354 des 1 453 lignes BVMF
existantes, et **n'alimente aucun filtre** : c'est ce qui autorise le portugais
là où `sector` l'interdit. On y écrit les mots de B3 eux-mêmes,
`f"{industryClassification}. {activity}"`.

**La mesure du 2026-10-03 avait un trou, et ce chantier l'a comblé** : elle
avait vu `activity` peuplé sur la fiche témoin `AESO3` sans jamais le compter
sur les 177. Compté à l'ingestion : **168 servis, 9 absents**, soit 7 codes CVM.
Les neuf lignes sont nommées dans `docs/phase0/b3-universe-orphelins.md` §4.
Elles reçoivent la classification **seule** — pas de point orphelin, pas de
`None` sérialisé. `summary` n'est `NULL` sur **aucune** des 177 : la
classification, elle, est servie partout.

### A5 — Les 24 lignes à suffixe de droit/reçu sont ÉCRITES, et comptées

Mesuré sur les 177 : les suffixes `9, 10, 12, 13, 14, 98, 99` — **24 lignes** —
sont par convention brésilienne des droits et reçus de souscription, pas des
actions.

**On les écrit.** Les refuser demanderait de classer une ligne **sur son
suffixe**, c'est-à-dire exactement l'heuristique de libellé que ce dépôt
s'interdit (`b3_listed` : « un champ écrit par la place à côté de
l'identifiant, jamais une comparaison de libellés »). B3 **déclare** ces 24
codes comme codes de négociation et la garde à trois témoins les confirme ; les
écarter substituerait notre taxonomie à la sienne, sans témoin.

→ Le chantier les **compte et les nomme** (`suffixes.droits_recus: 24`), et le
point reste ouvert : *24 lignes portent un suffixe de droit/reçu ; les
distinguer demande un témoin servi par la place, qu'aucun point d'entrée mesuré
ne fournit aujourd'hui.* Coût si c'est une erreur : 24 lignes de bruit sur
112 864, réversibles par un `DELETE`.

**Le recensement de l'arbitrage était incomplet, et le compteur le dit plutôt
que de l'élargir en silence** — cf. §6.

### A6 — Les autres colonnes

| colonne | valeur | raison |
|---|---|---|
| `symbol` | celui de `cvm_financial_metrics`, tel quel (`AESO3.SA`) | c'est la clé de jointure du screener ; la changer raterait la cible |
| `name` | `companyName` | 0 vide sur 177 — et **pas `tradingName`**, qui est un nom de négociation (`AESOPERACOES`) |
| `country` / `exchange` / `mic` | `Brazil` / `SAO` / `BVMF` | convention mesurée des 754 lignes brésiliennes déjà présentes |
| `delisted` | `False` | `status='A'` et `hasQuotation='S'` sur 177/177 |
| `market_cap` | **`NULL`** | c'est une CATÉGORIE textuelle du vocabulaire FinanceDatabase (« Large Cap »…), pas un montant. Le montant vit dans `discovery_metrics.market_cap_usd` (PR #138) |
| `snapshot_date` | date de l'ingestion | A2 |
| `snapshot_date_source` | `'b3_get_detail_run'` | A2 |
| `provenance` | `'b3_listed'` | A1 |

### A7 — Le rafraîchissement automatique est DANS ce chantier

Règle permanente du projet : un jeu reconstruit repart avec sa cadence, son
seuil d'âge servi dans `/health`, **et un lecteur automatique de ce seuil**.

- **Cadence : mensuelle**, `0 2 1 * *`. Calée sur la fréquence de CHANGEMENT
  (quelques nouvelles cotations brésiliennes par mois), pas sur celle de
  publication. 134 appels / ~63 s : le coût ne justifie pas plus rare, et un
  trimestre laisserait une introduction invisible jusqu'à 90 jours.
- **Point d'entrée** : `python -m scripts.scheduled_refresh --job b3_universe`,
  enregistré comme les sept autres. L'étape est
  `("scripts.refresh_b3_universe", "--apply")` — **le drapeau est dans la
  grille et un test l'épingle** : la simulation étant le défaut, un job sans
  `--apply` tournerait tous les mois sans jamais rien écrire.
- **Seuil : 45 jours**, tranche `universe_b3_listed` dans le registre ADDITIF
  de filtres de `/health` (`_FRESHNESS_FILTERS`), **filtrée sur
  `provenance='b3_listed'`** et jamais sur le suffixe `.SA`. Ordre invariant :
  `min_interval_days` 25 < cadence 28-31 < `max_age_days` 45.
- `scripts/check_schedules.py` (`cron-watchdog`) lit ce seuil sans rien à
  ajouter.

**Le filtre a un SYMÉTRIQUE obligatoire, et c'est le piège de ce chantier.**
Deux jeux vivent désormais dans la même table. `read_snapshot_date` du
planificateur lit `max(snapshot_date)` : sans filtre sur le jeu **amont** lui
aussi, l'ingestion B3 du mois rendrait l'univers FinanceDatabase
perpétuellement « frais » (jamais plus de 31 jours, pour une garde de 60) et le
job trimestriel `universe` **ne travaillerait plus jamais**. Rien ne casse, rien
ne crie : le jeu vieillit sans fin. D'où `"universe": provenance ==
'financedatabase'` dans les deux registres, et un test qui rejoue le scénario
sur un moteur réel.

**NE PAS créer le service Railway dans ce chantier.** La recette exacte, avec
son ordre obligatoire, est dans `docs/scheduled-refreshes.md` ; la pose est une
étape séparée, après le merge.

---

## 5. Ce qui N'EST PAS fait, et pourquoi

### Le DDL n'est pas exécuté

`ALTER TABLE` sur une table peuplée est une décision du product owner, pas un
effet de bord d'un script (`docs/no-nominal-ddl.md`). `create_all` n'émet que du
`CREATE` conditionnel : **il n'ajoutera jamais `provenance` à `universe`**, et
le défaut ne se verrait qu'à la première écriture, en production, en colonne
inconnue.

Le script **refuse d'écrire** tant que la colonne manque et **rend le DDL
exact** — même comportement que `refresh_b3_market_cap` pour ses trois colonnes
de change. En simulation, il l'avertit sans échouer.

```sql
ALTER TABLE universe
  ADD COLUMN provenance varchar NOT NULL DEFAULT 'financedatabase';
CREATE INDEX ix_universe_provenance ON universe (provenance);
```

### Le screener ne SERT pas `provenance`, et c'est une mesure qui l'a tranché

La question était laissée ouverte : une ligne sans secteur ni catégorie de
capitalisation a l'air cassée, et dire d'où elle vient l'expliquerait. La règle
de départage était « trancher en regardant si le front a un endroit où
l'afficher sans bruit ; si le doute persiste, ne pas la servir ».

**Mesure, 2026-10-03** : `grep -rn "metrics_source\|metricsSource" finterminal-front/src`
rend **0 occurrence**. Le front ne consomme pas même la provenance de métrique
que le back lui sert déjà depuis la PR #136. Il n'y a donc aucun endroit où
afficher celle-ci, et le doute ne persiste pas : **on ne la sert pas**. Une
colonne en base ne coûte rien ; une clé d'API servie est un contrat.

### L'ingestion réelle n'est pas lancée

`--apply` n'a **pas** été exécuté. Les chiffres du §6 sont ceux de la
simulation, qui lit la base et interroge B3 sans rien écrire.

---

## 6. Trois mesures contraires à l'arbitrage, servies plutôt que tues

**1. Le gain réel est de 154 lignes à ROE, pas 157.** L'arbitrage annonçait
« les 157 orphelins à ROE deviennent joignables ». Mesuré : les **trois
refusés portent tous un ROE** (`AZEV11` et `AZEV12` à −553,52, `MOVI9` à
+10,73). 157 − 3 = **154**. Les trois restent invisibles au screener, et c'est
le comportement voulu : B3 ne déclare pas ces codes de négociation, donc on
n'affirme pas qu'ils cotent.

**2. Le recensement des suffixes de A5 est incomplet.** Il énumérait 14
suffixes pour 170 lignes ; les 177 corroborés en portent **20**. Les six
absents — `3B` ×5 était bien listé, mais pas `6B` ×2, `7` ×1, `19` ×1, `97` ×1,
`15` ×1, `4B` ×1 — pèsent 7 lignes, et l'un d'eux, **`AZUL97`**, appartient à la
même famille `9x` de reçus de souscription que `98` et `99`.

**On n'élargit pas l'ensemble en silence** : `RIGHT_OR_RECEIPT_SUFFIXES` reste
celui que l'arbitrage a nommé (24 lignes, le chiffre publié), et
`suffix_census` sert un troisième compteur, `hors_recensement_A5`, qui porte ce
que la mesure a trouvé en plus : **`{"15": 1, "19": 1, "97": 1}`**. Élargir
changerait un chiffre publié sans décision ; taire cacherait une mesure.

**3. `activity` manque sur 9 lignes.** Cf. A4. Ce n'était pas un fait connu :
l'arbitrage disait explicitement que la mesure ne l'avait pas compté.

---

## 7. Les chiffres de la simulation du 2026-10-03

`python -m scripts.refresh_b3_universe --dump mesures/`

| compteur | valeur |
|---|---|
| orphelins | **180** |
| codes CVM distincts | **134** |
| appels B3 / fiches vides / échecs | **134 / 0 / 0** |
| corroborés | **177** |
| refusés | **3**, tous `trading_code_not_declared` |
| `b3_fiche_vide` | **0** |
| `activity` servis / absents | **168 / 9** |
| `summary` non nuls | **177** |
| `sector` écrits / `market_cap` écrits | **0 / 0** |
| suffixes de droit/reçu (A5) | **24** |
| suffixes hors recensement A5 | `15` ×1, `19` ×1, `97` ×1 |
| orphelins à ROE | **157** |
| dont corroborés | **154** |
| dont refusés | **3** |
| colonnes manquantes | `provenance` (DDL non passé) |
| lignes écrites | **0** — simulation |

**Contrôles de non-régression, mesurés AVANT** (et à remesurer après
l'ingestion réelle) : `universe` = **112 687** ; `mic='BVMF'` = **1 453** ;
`mic='BVMF' AND country='Brazil' AND NOT delisted` = **728** ; témoin US
(`country='United States'` + whitelist MIC, non radiés) = **7 317**.

Après l'ingestion réelle, le contrôle qui compte est en deux temps :
`count(*) WHERE provenance='financedatabase'` doit valoir **exactement 112 687
avant et après**, et `universe` doit passer à **112 864**. Par `count`, pas sur
parole.

**La durée bout en bout de la simulation (30 971,9 s) est un artefact du
POSTE**, pas une mesure de B3 : le processus a été suspendu pendant la passe.
Le transport borne chaque appel à 30 s, donc 134 appels ne peuvent pas dépasser
~4 050 s ; et la latence remesurée à part sur 10 appels donne **0,473 s de
moyenne, soit 63,4 s extrapolées**. Un chiffre impossible est signalé, pas
publié.

---

## D27 — la tranche se relit à chaque passage (2026-11-25)

**Mesuré sur la production** (`health`, 2026-11-25 00:11 UTC) :
`universe_b3_listed` sert `snapshot_date` 2026-10-03, 53 j, `stale: true`
(seuil 45), alors que le passage du 2026-11-01 est sorti en `ok` en 2 s. Une
fois les orphelins écrits, le script n'avait plus aucune date neuve à poser :
`cron-watchdog` restait rouge sans retour possible.

**Correction.** Chaque passage `--apply` relit aussi les lignes `b3_listed` à
B3 et pose la date du jour sur celles que B3 déclare encore. Cette colonne
seule, ces lignes seules ; l'insertion reste en `DO NOTHING`. Une ligne non
relue garde son ancienne date et est nommée dans le journal. B3 muette : aucune
date ne bouge, la tranche vieillit et l'alarme redevient juste.

**Limite.** `/health` date cette tranche par sa ligne la plus récente : une
ligne que B3 ne déclare plus reste servie sans que l'alarme la voie.

**Lecture réelle du 2026-11-25** (`GetDetail`, depuis le poste, sans base) sur
les 180 symboles de `docs/phase0/b3-universe-orphelins.json` : 134 appels en
71,9 s, 0 fiche vide, 173 confirmés, 7 non déclarés (3 le 2026-10-03).
