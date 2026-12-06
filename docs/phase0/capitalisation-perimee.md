# D110 — une capitalisation calculée sur un cours ou des actions périmés

## 1. Relevé

En D109-0 (2026-12-06 vers 05:10 UTC, MCP `screener`, `sic=6159`) :
`SWKHL` (SWK Holdings, « 9.00% Senior Notes due 2027 ») sort à **305 M$
`computed`**, cours du **2026-11-02**, actions de la page de garde au
**2026-03-16**, pour un passage `market` du **2026-12-04**. SWK n'a déposé ni
8-K, ni 10-Q, ni 10-K d'août à novembre (jeux SEC de D109-0).

Vu aussi AVANT d'écrire ce protocole (une ligne, en vérifiant la forme du
payload : `screener` `min_market_cap=1`, tri croissant) : `CTNT` à
**1 700 $** `computed`, cours du 2026-12-04, actions au **2026-03-19** —
alors que CTNT a déposé un 10-Q le 2026-11-13 (gel de D109-0). Le payload
porte `price_date`, `shares_as_of` et `shares_basis` par ligne, pas le CIK.

Lu dans le code (`scripts/refresh_discovery_metrics.py`) : le cours est le
dernier de `yf.download(period="1y")`, donc un cours vieux de onze mois passe ;
les actions de la page de garde viennent des cadres SEC
`dei/EntityCommonStockSharesOutstanding` des trimestres civils **clos**
(`quarters_before`) ; `qualify_market_cap` ne lit aucune date.

## 2. Protocole (écrit et poussé AVANT toute lecture)

`scripts/measure_capitalisation_perimee.py`.

**Population P.** Toutes les lignes que `screener` sert `computed`
(`min_market_cap=1`, défauts de l'outil, pages de 200), relevées au MCP le
2026-12-06 et figées dans `docs/phase0/capitalisation-perimee-gel.json`
(symbole, nom servi, cours et sa date, actions, leur date et leur base,
montant). Date de référence `R` : `market_snapshot_date` servie.

**Grandeurs, par ligne.**

- `a_p` = `R` − `price_date`, en jours civils ;
- `a_s` = `R` − `shares_as_of`, en jours civils ;
- **déposant** : le CIK a déposé un `10-K` ou un `10-Q` (formes commençant
  ainsi) dans les jeux SEC « Financial Statement and Notes » 2026_08 à
  2026_11 déjà téléchargés en D109-0 (`sub.tsv`, colonnes `cik` et
  `aciks`) ; CIK pris dans `company_tickers.json` du jour ; un symbole sans
  CIK est compté à part, jamais deviné ;
- **autre papier** : le nom servi rangé par `classify` de D109-0, inchangé.

**Règles candidates.**

- **Rp** : `a_p` > **7** jours → montant `null`, raison `price_stale`. Sept
  jours civils couvrent un week-end, un jour férié et un passage manqué ;
  une action cotée sur une place américaine traite à chaque séance.
- **Rs** : `a_s` > **200** jours → montant `null`, raison
  `share_count_stale`. Deux cents jours : un déposant à jour sort au plus
  environ 105 jours entre deux pages de garde (10-K à 90 jours de la
  clôture, puis 10-Q à 45 jours du trimestre), et les cadres clos ajoutent
  au plus un trimestre (92 jours) de retard.

**Critères.**

- **C0** : `SWKHL` est dans P et Rp OU Rs le touche. Sinon la sonde ne voit
  pas le cas relevé : rien de concluant.
- **C1** (Rp) : Rp touche au plus **5 %** de P. Retenue si C1 passe ; au-delà,
  le défaut est notre lecture des cours, pas l'émetteur, et la ligne se
  découpe au lieu de nullifier en masse.
- **C2** (Rs) : parmi les lignes de P dont l'émetteur est **déposant**, Rs
  en touche au plus **2 %**. Retenue si C2 passe. Sinon l'âge vient de NOTRE
  lecture des actions (un émetteur qui dépose a des actions fraîches que nous
  ne lisons pas) : on ne nullifie pas des milliers de lignes justes à un
  facteur près, la règle n'est pas retenue et la source des actions devient
  la dette suivante, mesure à l'appui.
- **C3** : toute règle retenue sert `null` avec sa raison, jamais un montant
  sur une date périmée ; les lignes du portefeuille et de la liste suivie
  qu'elle touche sont listées.

Mesuré aussi, sans critère : la distribution de `a_p` et `a_s`, combien des
lignes touchées sont des émetteurs non déposants, et combien portent un nom
d'autre papier.
