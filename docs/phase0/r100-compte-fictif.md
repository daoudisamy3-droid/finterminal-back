# R100 — le compte fictif à 10 000 € : ce qui existe déjà

Lot **P10-1**. **Phase 0 seule : aucun code, aucun compte créé.**

**Capital tranché par Daoudi le 2026-12-15 (ticket `#1160`) : 10 000 €.** Le titre
de la ligne annonçait 100 000 € avant la correction de l'artefact (`#1162`) — le
chiffre qui fait foi est celui du ticket.

## Ce qui est décidé, et que ce lot ne rediscute pas

- **L'option B (Alpaca) est écartée** : elle suppose de **créer un compte**, donc
  l'accord de Daoudi, et elle ne couvre ni `AIXA.DE` ni `RIO.L`. L'option A — le
  registre maison étendu — est la seule praticable.
- **Les frais se prennent sur le compte RÉEL, jamais sur le barème.** Le barème
  XTB déposé **contredit le compte** (ticket `#209`) : 0 % annoncé, 1 € payé sur
  14 ordres sur 19.

## Critères, posés le 2026-12-27 AVANT toute mesure

### C1 — le livre fictif ne porte aucun frais

**Prédiction réfutable : `fund_journal` / le livre fictif ne modélise AUCUN frais
de transaction.** Il porte une taille notionnelle par défaut (`DEFAULT_NOTIONAL_EUR`)
égale pour tous les postes, ce qui est une convention de notation et non un
compte. Un compte à 10 000 € qui se réconcilie **au centime** a besoin des frais ;
si le livre les porte déjà, le lot rétrécit d'autant.

### C2 — le calcul de frais servi vient du BARÈME, pas des frais mesurés

**Prédiction réfutable : le calcul de frais du dépôt (fiche d'ordre, coût complet
d'un ordre) part du barème XTB et non des 19 ordres réellement payés.** Si c'est
le cas, un compte fictif qui l'emploierait hériterait d'un barème que le compte
réel dément — et la contradiction du ticket `#209` deviendrait structurelle.
Réfutable : le dépôt peut déjà partir des frais observés.

### C3 — il n'existe aucun SOLDE DE TRÉSORERIE pour le livre fictif

**Prédiction réfutable : rien dans le dépôt ne tient un solde d'espèces pour le
livre fictif.** Le portefeuille réel a `DEPOSIT` et `WITHDRAWAL` depuis le lot des
mouvements de trésorerie ; le livre fictif, lui, enregistre des lignes
notionnelles. Or « tenir vingt séances à 10 000 € » est exactement une question de
solde : on ne peut pas acheter ce qu'on n'a plus. Si un solde existe déjà, la
mesure doit le dire.

## La règle de décision, écrite avant de mesurer

**« SE RÉCONCILIER AU CENTIME » EST UNE EXIGENCE PLUS FORTE QUE « SERVIR LES BONS
CHIFFRES », ET C'EST ELLE QUI DÉCIDE DU PÉRIMÈTRE.**

Un payload juste à 1 % près est utile pour analyser ; il est **inutilisable** pour
tenir un compte, parce que l'erreur ne se voit qu'au bout de vingt séances, sous
la forme d'un solde qui ne tombe pas juste et dont on ne sait plus quelle ligne
l'a décalé. Donc la mesure doit distinguer, pour chaque brique existante :
**servie et exacte au centime**, **servie mais approchée**, **absente**.

Et la limite de méthode, posée d'avance : **ce lot ne touche à aucune donnée de
production et n'émet aucun ordre.** Il lit le code et les mesures déjà déposées.
