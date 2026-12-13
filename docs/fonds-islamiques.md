# Présence dans les fonds islamiques US — un signal, jamais un verdict

Fichiers : `app/services/islamic_funds.py`, `app/routes/islamic_funds.py`
(`GET /api/v1/ticker/{symbol}/islamic-funds`). Mesures :
`docs/phase0/fonds-islamiques.md` (R14), `fonds-islamiques-fenetre.md` (D48).

Positions lues sur le dernier rapport trimestriel (N-PORT) de SPUS, HLAL, UMMA
et des séries Amana. Rapprochement **par ISIN seul**, jamais par le nom ni le
symbole. Un titre absent se dit « non détenu au rapport du … », jamais « non
conforme » ; sans ISIN connu, ou pour une série qui ne détient que des sukuk,
`held` est `null` avec sa raison.

La date est celle du rapport, pas la fin d'exercice du fonds. Lecture à la
demande, mise en cache un jour. Le dernier dépôt se trouve par la recherche
plein texte de la SEC ; le délai avant qu'un dépôt y apparaisse n'est pas
mesuré.
