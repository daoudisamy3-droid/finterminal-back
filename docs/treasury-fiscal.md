# Trésor américain, Fiscal Data — dette et charge d'intérêts (P25, ligne R127)

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de la décision.
Mesure : `docs/parallele/vague1/mesure-treasury-fiscal-data.md` (28/12/2026).

## Ce qui est branché

| Jeu | Séries | Fréquence | Depuis |
|---|---|---|---|
| `debt_to_penny` | `debt_total`, `debt_held_public`, `debt_intragov` | jours ouvrés | 1993-04-01 |
| `interest_expense` | une par ligne publiée (`interest_expense|<catégorie>|<groupe>|<type>`), ~38 par mois, 47 libellés sur l'historique | mensuelle | 2010-05-31 |

- Client : `app/services/treasury.py` (sans clé, limiteur propre, cache Redis, pages de 10 000).
- Table neuve : `treasury_fiscal_values`, une ligne par (série, date de la valeur).
- Job : `scripts/refresh_treasury.py`, planifié `treasury_fiscal` (`30 10 * * *`), seuil d'âge 7 jours sur `captured_on`.
- Route : `GET /api/v1/macro/us/treasury/{debt|interest}` (`app/routes/treasury.py`), outil MCP `macro_us_treasury_fiscal`.

## Décisions

- **`captured_on` n'avance que sur une valeur neuve ou changée.** Le seuil de `/health` mesure donc la source, pas seulement le cron.
- **Absence ≠ zéro.** La source publie `"null"` (chaîne) : rien n'est écrit, et la route sert `value: null` + `absent_reason: published_null_by_source`.
  Mesuré sur l'historique complet : les parts public / intragouvernemental manquent sur 2 958 dates, toutes celles d'avant le 1997-09-30 **puis par intermittence jusqu'au 2005-03-30** (la mesure disait « jusqu'au 1997-09-30 » : c'est faux).
- **Le total mensuel des intérêts n'est pas publié.** La route le calcule (`computed_totals`, `computed_by: "finterminal"`) : somme brute des lignes du mois, comptes intragouvernementaux compris. Novembre 2026 : 129 743 755 154,42 $ sur 38 lignes.
- **Écartés** : le TGA (FRED le sert déjà, `WDTGAL`) ; les adjudications (117 champs, rien publié depuis le 2026-10-15 à la mesure) — à reprendre dans un lot à part, avec un seuil d'âge qui rougit.
