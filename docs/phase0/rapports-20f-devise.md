# R65-0 — Rapports 20-F et conversion de devise : Phase 0

Rejouer : `.venv/Scripts/python -m scripts.measure_rapports_20f_devise`
(relit `rapports-20f-devise-brut.json`, fige depuis le MCP le 2026-11-20 ; sortie 3 si le gel manque).

## Question

La feuille de l'Arborescence (« TwentyF, SixK, CurrencyConverter — couvre RIO et
les emetteurs etrangers ») ajoute-t-elle quelque chose a ce qui est servi ?
Le 6-K est R45 (bloque par `#339`) : hors de cette ligne.

## Criteres, ecrits avant la lecture

- **C1** : chaque point annuel d'un emetteur 20-F vient d'un `20-F` ou `20-F/A`.
- **C2** : la devise de publication n'est pas l'euro ET un `eur_equivalent` est servi
  (taux, `indicative`, devise dans `applies_to_units`).
- **C3** : au moins 8 exercices.
- **C4** : au moins 30 concepts sur 37.

Verdict : les quatre tenus sur tout le panel → la feuille est deja livree en pieces,
on clot sans code (comme R4, R6, R20). Un critere qui tombe → ligne de code a decrire.

## Panel et limite

**RIO et NVO seulement.** Chaque reponse `ticker_fundamentals_long` pese environ 50 Ko :
SAP, ASML, AZN et SNY n'ont pas ete lus dans ce reveil. Le verdict vaut pour ces deux
emetteurs, pas pour le panel de six annonce par la ligne ; l'elargir ne couterait que
quatre appels. Pour NVO, les formulaires sont transcrits de la reponse (tous `20-F`),
non comptes.

## Resultat

| | RIO (USD, IFRS) | NVO (DKK, IFRS) |
|---|---|---|
| C1 formulaires | 212 `20-F`, 90 `20-F/A` | tous `20-F` |
| C2 taux euro | 0,9099 EUR/USD, spot Yahoo | 0,1338 EUR/DKK, spot Yahoo |
| C3 exercices | 12 (2014-2025) | 8 (2018-2025) |
| C4 concepts | 30 / 37 | 34 / 37 |

**C1 a C4 tenus : rien a coder pour les 20-F et la conversion.** Ils sont lus
(`ANNUAL_REPORT_FORMS`), servis dans la devise publiee, avec le taux euro a cote (R8).

## Ce que la mesure a vu en passant (hors de cette feuille)

- NVO : `ppe_net` s'arrete a 2023, `goodwill` ne commence qu'en 2024 : un changement
  de balise, pas un probleme de formulaire.
- RIO : sept concepts absents (`gross_profit`, `interest_expense`, ...).
  Absences nommees par le service, jamais comblees.
- Un BPA IFRS est par action ordinaire, pas par ADR : le ratio d'ADR n'est servi nulle part.
  Non mesure ici ; candidat a une feuille separee si Daoudi le veut.
