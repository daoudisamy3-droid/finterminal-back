# R106 — le référentiel d'instruments hors ligne, depuis FinanceDatabase

Lot **P15-3**, section R12. La mesure de la source est **déjà faite** par R105
(`docs/parallele/veille/P15-FinanceDatabase.md`) : MIT, 19/20, données
rafraîchies le 2026-12-13, cron hebdomadaire vérifié sur trois dimanches,
**305 969 lignes** sur sept classes, **ISIN sur 79,6 % des actions**, les six
symboles du portefeuille trouvés avec le bon ISIN.

**Ce lot-ci ne remesure pas la source. Il la BRANCHE.**

## Ce que le dépôt lit déjà, et ce qu'il ne lit pas

`scripts/refresh_universe.py` lit **`database/equities/` en CSV**, par
`raw.githubusercontent.com`, et le paquet pip n'est pas une dépendance — cette
partie-là est déjà juste. Ce qu'il ne lit pas : **les six autres classes**, et
**l'ISIN**.

## Critères, posés le 2026-12-27 AVANT toute lecture des fichiers

### C1 — les `compression/*.bz2` se lisent avec la bibliothèque STANDARD seule

**Prédiction réfutable : `bz2` + `csv` suffisent, zéro paquet ajouté.** C'est la
consigne de la ligne de file, et elle est réfutable : un encodage non-UTF-8, un
dialecte CSV exotique, ou un format qui ne serait pas du CSV compressé la
casseraient. **Le paquet pip reste interdit** — 32 paquets, Polars, et un
conflit `yfinance>=1.6` contre notre épingle `yfinance<0.3`.

### C2 — le poids compressé décide de l'architecture, et je ne le suppose pas

**Prédiction réfutable : le total compressé des sept classes tient sous 50 Mo**,
donc le référentiel peut être téléchargé en une fois par un script de
rafraîchissement, comme l'univers. Réfutable par la mesure : au-delà, il faut
soit filtrer à la source, soit renoncer aux classes les plus lourdes.

**Et la règle que ce lot ne doit pas enfreindre : rien n'est versionné dans le
dépôt.** Le dépôt ne porte pas de données ; il porte des scripts qui vont les
chercher. Un fichier de 300 000 lignes commité serait périmé au premier dimanche.

### C3 — l'ISIN n'existe PAS dans les sept classes

**Prédiction réfutable : l'ISIN est présent sur les actions (79,6 % mesurés par
R105) et ABSENT de la plupart des six autres classes** — un indice n'a pas
d'ISIN, une devise non plus. Réfutable en comptant la colonne dans chaque
fichier. **Ce compte décide de ce que le référentiel peut promettre.**

### C4 — les DEUX corrections de la ligne de file se vérifient avant d'être écrites

1. **`quote_type` est déjà servi.** La page du Parallèle affirme que la
   recherche « n'affiche aucune classe d'actifs ». Prédiction : **inexact.**
   Réfutable en lisant la route et son payload.
2. **Ni contrats à terme ni obligations.** Prédiction : FinanceDatabase n'a pas
   ces deux classes, donc **deux des six classes de R12 restent ouvertes après
   ce lot**, et il faut l'écrire plutôt que de laisser croire que R12 est close.

## La règle de méthode, écrite avant de mesurer

**UN RÉFÉRENTIEL HORS LIGNE PROMET CE QU'IL CONTIENT, PAS CE QU'IL COUVRE.**

305 969 lignes est un nombre flatteur ; il ne dit pas si le titre qu'on cherche
y est, ni si son ISIN y est. Donc :

- **l'ISIN absent sort en `null` avec sa raison nommée**, jamais en chaîne vide —
  c'est la doctrine `null ≠ 0` du dépôt, appliquée à un identifiant ;
- **les classes absentes sont NOMMÉES** dans la réponse, pas tues ;
- **aucun ISIN n'est calculé, deviné ni complété** depuis une autre source : un
  ISIN faux ressemble trait pour trait à un ISIN juste, et sa clé de contrôle ne
  dit que la cohérence, jamais l'identité.

Et les limites, posées d'avance : **aucune installation dans l'environnement du
back**, **aucun `ALTER TABLE` sur une table peuplée sans le go de Daoudi**, et
**la source est interrogée une fois, pas martelée** — on ne mesure pas un
fournisseur en le bombardant.
