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

*(vide : ce document est poussé avant la lecture. Rempli par le réveil qui lance
`python -m scripts.measure_sic_fama_french --fetch`.)*
