# R62-0 — Classement SIC et Fama-French : Phase 0

Feuille : P3 · Screener, « Classement SIC et Fama-French ». En partie faite
(`back #113`) : la **division** SIC est servie et filtrable
(`DiscoveryMetrics.sic`, `sic_description`, `sic_division`, les dix bornes du
manuel SIC 1987 dans `app/services/discovery_metrics.SIC_DIVISIONS`). Ce qui
manque est le **classement Fama-French** — les 12 ou 48 industries que la
littérature dérive du code SIC.

Rejouable : `python -m scripts.measure_sic_fama_french` (relit le gel) ;
`--fetch` relit le fichier de définition publié et réécrit le gel.

**Ce document est écrit et poussé AVANT toute lecture de la source.** Les
critères du §3 ne bougent plus après ce commit ; un écart se dit au §5, jamais
en réécrivant le §3.

## 1. La question

Le classement Fama-French n'est **pas** un modèle : c'est une **table de
correspondance** publiée, qui range chaque code SIC dans une industrie (12, 17,
30, 38, 48 ou 49 selon le découpage). Il ne faut pas le confondre avec la
feuille « Régression Fama-French 5 facteurs + momentum » (`R49`), qui demande
des **rendements de facteurs** et reste en arbitrage : ici, aucun rendement,
aucune régression, aucune estimation — une lettre d'industrie à côté d'un code
déjà stocké.

Avant d'écrire une ligne dans `app/`, cinq choses sont à savoir :

1. si la définition se lit **sans clé et sans compte**, et ce que ses
   conditions d'utilisation autorisent — c'est la question qui a fait écarter
   le flux CNBC (`R28`) alors que la technique passait ;
2. si elle se **parse sans ambiguïté**, chaque ligne rangée dans une forme
   connue, aucune ligne ignorée en silence ;
3. ce qu'elle **couvre réellement** de l'univers servi — et la mesure doit
   écarter le fourre-tout, sinon la couverture est de 100 % par construction ;
4. si elle **apporte autre chose** que la division déjà servie, ou seulement un
   synonyme ;
5. si elle est **filtrable sans nouvelle colonne**. Le dépôt n'a pas d'Alembic :
   une colonne ajoutée à une table peuplée exige un `ALTER TABLE` à la main
   (`docs/no-nominal-ddl.md`). Si la réponse est oui, le chantier ne coûte ni
   DDL ni réingestion.

## 2. Ce qui est figé avant la lecture

**Source** : la bibliothèque de données de Kenneth R. French (Tuck School of
Business, Dartmouth), fichiers de définition des industries —
`https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/Siccodes12.zip`
et `Siccodes48.zip`. Aucune clé, aucun compte. Les conditions d'utilisation de
la page d'accueil de la bibliothèque sont relevées **avant** toute décision et
citées au §5 ; un fichier téléchargé ne vaut pas une autorisation.

**Univers de mesure** : la table `discovery_metrics` de la base servie, en
**lecture seule** (`SELECT` uniquement — aucun DDL, aucun `refresh_*`, aucune
écriture). C'est l'univers que le screener filtre réellement, donc le seul qui
mesure la couverture d'un filtre.

**Forme attendue de l'implémentation, écrite d'avance pour que la mesure puisse
la refuser** : une table statique de plages `(début, fin, industrie)` et une
fonction pure, sur le modèle de `SIC_DIVISIONS` / `sic_division()` — un code
hors de toute plage nommée rend `null`, **jamais l'industrie voisine, jamais le
fourre-tout de la source traité comme une industrie**.

## 3. Les critères, et le verdict qu'ils rendent

| | critère | seuil | ce qu'il tranche |
|---|---|---|---|
| **C1** | la définition répond 200 sans clé ni compte, et ses conditions sont lues et citées | binaire | si elles interdisent la réutilisation : feuille **écartée sur conditions**, comme `R28` |
| **C2** | chaque ligne du fichier se range dans une forme connue (en-tête d'industrie, ou plage de codes), compte des lignes ignorées | **0 ligne ignorée** | un parseur qui laisse tomber des lignes fabrique des trous invisibles |
| **C3** | part des lignes de `discovery_metrics` à `sic` non nul rangées dans une industrie **nommée**, le fourre-tout de la source **exclu du numérateur** | **≥ 95 %** | sous ce seuil, le classement sert surtout « Autre » |
| **C4** | nombre d'industries FF48 **réellement peuplées** dans la division D (manufacturier, SIC 2000-3999), la plus large des dix | **≥ 5** | sous ce seuil, FF n'est qu'un synonyme de la division : feuille **écartée sur mesure** |
| **C5** | la plus grosse industrie tient dans un filtre sur la colonne `sic` **déjà indexée** (`IN` ou plages) : nombre de codes distincts, nombre de plages, et durée d'une requête filtrée | **≤ 0,30 s** | si C5 passe, **aucun `ALTER TABLE`** ; s'il tombe, le chantier est bloqué par un DDL manuel |
| **C6** | les deux découpages publiés (12 et 48) sont mesurés côte à côte : industries peuplées, part du fourre-tout | mesure | dit lequel est servi, et le choix s'écrit au lieu de se supposer |
| **C7** | poids du bloc ajouté : par ligne du screener, et pour la liste de facettes servie comme `sic_divisions` | **≤ 80 o** par ligne, **≤ 4 Ko** la liste | le plafond MCP est à 200 Ko par réponse |

**Deux pièges nommés d'avance, parce qu'ils rendraient la mesure fausse sans
rien casser :**

- **le fourre-tout.** Les deux découpages portent une industrie « Other » qui
  ramasse tout ce qui n'est pas nommé ailleurs. La compter dans C3 rendrait
  100 % quel que soit le fichier. Elle est donc exclue du numérateur de C3, et
  son poids est mesuré **à part** (C6).
- **`sic` nul.** Une ligne sans code SEC n'est pas une ligne mal classée : elle
  est hors du dénominateur de C3, et son compte est dit. `null ≠ 0`, et ici
  `null ≠ mal classé`.

**Ce qui n'est pas mesuré, et pourquoi** : aucun rendement, aucun facteur,
aucune performance par industrie. Ce serait `R49`, qui reste en arbitrage. La
seule chose qu'on cherche ici est une **étiquette** dérivée d'un code déjà
stocké.

## 4. Ce que la mesure écrit

`docs/phase0/sic-fama-french.json` — un objet par critère, chacun avec sa
valeur mesurée, son seuil et son verdict (`pass` / `fail`), plus :

- `definition` : les deux fichiers lus, leur empreinte, leur date de lecture ;
- `industries` : par découpage, le nombre d'industries, de plages, de codes
  distincts, et le compte de lignes de l'univers par industrie ;
- `uncovered_codes` : les codes SIC de l'univers qu'aucune industrie nommée ne
  range, avec leur compte — **nommés, jamais résumés en un pourcentage** ;
- `query` : la requête de C5 telle qu'elle a été lancée, et sa durée.

Le gel de la définition va dans `docs/phase0/sic-fama-french-gel.json` : le
calcul ne lit **que** le gel, donc la mesure se rejoue sans réseau.

## 5. Résultats

Protocole poussé à **07:49 UTC** le 2026-11-18 (commit `b46b5bb`), définition
lue à **07:51:59 UTC**, mesure à **07:53:25 UTC** — dans cet ordre, et les
horodatages sont dans le gel et dans la sortie.

**Univers mesuré** : `discovery_metrics`, **7 537 lignes**, dont **1 184 sans
code SIC** (15,7 %, hors du dénominateur de C3) et **6 353 avec**, pour **387
codes SIC distincts**.

| | mesuré | seuil | verdict |
|---|---|---|---|
| **C1** | fichiers servis en 200, **sans clé, sans compte, sans frais** — mais **aucune condition d'utilisation n'est publiée** : ni dans les deux `.txt`, ni sur la page de la bibliothèque, ni sur la page des facteurs. La seule mention est « Copyright © Eugene F. Fama and Kenneth R. French » sur la page d'accueil | binaire | **FAIL — et c'est un arbitrage, pas une panne** |
| **C2** | **0 ligne ignorée** sur les deux fichiers (FF12 : 12 industries, 49 plages, 11 lignes vides ; FF48 : 48 industries, 598 plages, 47 lignes vides) | 0 | **pass** |
| **C3** | **99,56 %** des lignes à SIC non nul rangées dans une industrie FF48 **nommée** | ≥ 95 % | **pass** |
| **C4** | **29 industries FF48 réellement peuplées** dans la seule division D, qui porte 2 173 lignes — Drugs 736, MedEq 204, Chips 192, Mach 128, Autos 88, Chems 87, ElcEq 79, LabEq 75… | ≥ 5 | **pass, et largement** |
| **C5** | pire cas réel **Whlsl**, 30 codes SIC présents dans l'univers (41 plages dans la définition) : `WHERE sic = ANY(:codes)` sur la colonne **déjà indexée**, 110 lignes, **0,0216 s** | ≤ 0,30 s | **pass — aucun `ALTER TABLE`** |
| **C6** | FF12 : 11 industries peuplées, mais **869 lignes (13,7 %) dans aucune plage** ; FF48 : 47 industries peuplées, **11 lignes seulement** non rangées et 17 (0,27 %) dans le fourre-tout déclaré | mesure | **FF48, et le choix est mesuré** |
| **C7** | **119 o par ligne** pour FF12 avec son libellé (le plus long fait 72 caractères : « Manufacturing -- Machinery, Trucks, Planes, Off Furn, Paper, Com Printing »), 86 o pour FF48 ; **47 o** si la ligne ne porte que le code court et le numéro. Facettes : 918 o (FF12), 2 488 o (FF48) | ≤ 80 o / ≤ 4 Ko | **FAIL tel qu'écrit, et la conséquence est écrite ci-dessous** |

### Ce que les chiffres tranchent

**Le fourre-tout de FF12 est IMPLICITE, et c'est le piège que C3 attendait.**
L'industrie 12 « Other » de FF12 ne porte **aucune plage** dans le fichier :
tout ce qui n'est nommé ailleurs y tombe par défaut. Mesurer la couverture sans
cette précaution aurait rendu 100 % ; en ne comptant que les industries
nommées, FF12 tombe à **86,32 %** — sous le seuil de 95 %. FF48, lui, déclare
ses plages de fourre-tout explicitement (industrie 48 « Almost Nothing ») et
atteint 99,56 %. **C'est la mesure, et non une préférence, qui désigne FF48.**

**Les 11 lignes que FF48 ne range pas sont nommées** : SIC `900` (1 ligne) et
SIC `3990` (10 lignes). Elles rendront `null`, jamais l'industrie voisine.

**C4 enterre l'hypothèse « FF n'est qu'un synonyme de la division ».** La
division D (manufacturier) est un seul libellé pour 2 173 lignes ; FF48 la
découpe en **29 industries peuplées**, et la plus grosse — Drugs, 736 lignes —
est à elle seule un tiers de la division. Le classement apporte donc une
granularité que la division ne porte pas.

**C5 referme la question de structure, et elle était la plus coûteuse.** Le
filtre tient sur la colonne `sic` **déjà indexée**, avec une liste de 30 codes
au pire : **0,0216 s**, soit un septième du seuil et un ordre de grandeur sous
les 0,12 à 0,15 s des filtres financiers déjà servis. Donc **aucune colonne
neuve, aucun `ALTER TABLE` manuel, aucune réingestion** — la table de
correspondance reste une fonction pure, sur le modèle de `SIC_DIVISIONS`.

**C7 tombe, et le seuil ne bouge pas : c'est la forme servie qui change.** Un
libellé FF12 pèse à lui seul plus que le budget d'une ligne. La conséquence est
donc écrite ici plutôt que négociée : **le libellé ne voyage pas par ligne** —
la ligne du screener porte le code court et le numéro (**47 o**, mesuré), et le
libellé vit une seule fois dans la liste de facettes (**2 488 o** pour FF48),
exactement comme `sic_divisions` sert déjà ses dix libellés.

### Le verdict, et il ne porte pas sur la technique

Six critères sur sept passent ou se résolvent par une forme servie, et le coût
du chantier est quasi nul. **C'est C1 qui arrête tout** : la bibliothèque sert
ses définitions gratuitement, sans clé et sans compte, mais **ne publie aucune
condition d'utilisation** — seulement un copyright. Et la règle du dépôt est
écrite : *licence absente = tous droits réservés = l'idée seulement, pas la
reprise*. Transcrire les 598 plages de FF48 dans `app/` serait recopier le
travail de ses auteurs sans autorisation publiée.

**Donc aucune ligne de code, et un ticket d'arbitrage** — c'est la règle de la
file pour toute ligne qui contredit une décision documentée, et c'est le même
chemin que `R28` (flux CNBC, écarté alors que la technique passait). Les
options, chiffrées par ce qui précède :

- **A — demander l'autorisation** aux auteurs, puis transcrire avec citation.
  Coût : un courriel et une attente. C'est la seule option qui rend la reprise
  explicitement permise.
- **B — lire la définition au lieu de la recopier** : un client qui télécharge
  les deux fichiers et les met en cache, la table ne vivant jamais dans le
  dépôt. Le code servi ne redistribue pas le fichier, mais il en sert le
  résultat, et il ajoute une dépendance d'exécution à un serveur universitaire
  sans engagement de service.
- **C — ne pas servir Fama-French** et clore la feuille **écartée sur
  conditions**, la division SIC restant servie comme aujourd'hui.
- **D — un découpage maison** à partir des divisions SIC. Écarté d'avance : ce
  ne serait pas Fama-French, et le libellé de la feuille promet ce nom.

**L'option C s'applique par défaut tant que rien n'est tranché** : rien n'est
codé, rien n'est servi, et la mesure est là pour que la décision se prenne sur
des chiffres et non sur une impression.
