# Mesure — le coût complet d'un ordre (lot 8c)

`python -m scripts.measure_cout_complet_ordre`, sans réseau ni base. Taux recopiés de `docs/sources/xtb-table-frais-commissions-2026-05-29.md`.

## 1. Le palier de commission applicable au compte

| mois | chiffre d'affaires | part du seuil de 100 000 EUR | palier |
|---|---:|---:|---|
| 2026-03 | 289.51 EUR | 0.289 % | under |
| 2026-04 | 41.57 EUR | 0.042 % | under |
| 2026-05 | 25.61 EUR | 0.026 % | under |
| 2026-06 | 17.36 EUR | 0.017 % | under |
| 2026-08 | 102.90 EUR | 0.103 % | under |
| 2026-09 | 91.44 EUR | 0.091 % | under |

**Mois au-dessus du seuil : 0.** Chiffre d'affaires mensuel maximal : **289.51 EUR**. La commission du barème est donc **0 %, minimum 0 EUR**, sur chaque ordre du compte.

## 2. Le barème contre ce qui a été payé

19 ordres, du 2026-03-03 au 2026-09-09. **5 d'accord avec le barème, 14 en désaccord**, pour 13.99 EUR au total. Écarts observés : 0.99 EUR, 1.00 EUR, 1.01 EUR.

**Désaccords POSTÉRIEURS à la date du barème (2026-05-29) : 5** (ordres 16, 21, 22, 30, 31). Un barème périmé n'explique donc pas le désaccord.

| ordre | date | titre | nominal | barème | payé | écart |
|---|---|---|---:|---:|---:|---:|
| 1 | 2026-03-03 | CRWD | 21.37 | 0.00 | 0.00 | 0.00 |
| 2 | 2026-03-03 | NVO | 49.38 | 0.00 | 0.99 | 0.99 |
| 3 | 2026-03-05 | CRWD | 23.33 | 0.00 | 1.01 | 1.01 |
| 4 | 2026-03-05 | NVO | 34.27 | 0.00 | 1.00 | 1.00 |
| 5 | 2026-03-05 | RIO | 21.33 | 0.00 | 1.00 | 1.00 |
| 6 | 2026-03-06 | RIO | 21.54 | 0.00 | 0.00 | 0.00 |
| 7 | 2026-03-10 | AIXA | 16.00 | 0.00 | 1.00 | 1.00 |
| 8 | 2026-03-12 | AIXA | 10.99 | 0.00 | 1.00 | 1.00 |
| 9 | 2026-03-12 | AIXA | 4.50 | 0.00 | 1.00 | 1.00 |
| 10 | 2026-03-16 | NVO | 86.79 | 0.00 | 1.01 | 1.01 |
| 12 | 2026-04-20 | EOG | 21.29 | 0.00 | 0.00 | 0.00 |
| 13 | 2026-04-20 | EOG | 20.28 | 0.00 | 1.00 | 1.00 |
| 14 | 2026-05-06 | VOXR | 25.61 | 0.00 | 0.00 | 0.00 |
| 18 | 2026-06-08 | VOXR | 17.36 | 0.00 | 0.00 | 0.00 |
| 16 | 2026-08-05 | TMDX | 64.02 | 0.00 | 1.00 | 1.00 |
| 21 | 2026-08-06 | VOXR | 38.86 | 0.00 | 0.99 | 0.99 |
| 22 | 2026-08-06 | VOXR | 0.03 | 0.00 | 0.99 | 0.99 |
| 30 | 2026-09-01 | AIXA.DE | 35.60 | 0.00 | 1.00 | 1.00 |
| 31 | 2026-09-09 | TTAN | 55.84 | 0.00 | 1.00 | 1.00 |

## 3. La jambe de conversion, et le montant d'équilibre

Majoration publiée : **0.5 %** en semaine, **0.8 %** le week-end et les jours fériés. Ordres par devise : EUR 4, USD 15.

| frais d'ordre pris seul | avec conversion en semaine | avec conversion de week-end |
|---:|---:|---:|
| 99.71 EUR | 199.41 EUR | 498.53 |

Montant d'équilibre = frais médian (0.997063 EUR) divisé par ce qui reste du 1 % une fois la majoration retirée. Le plus gros ordre du compte vaut **86.79 EUR**.

- `account_eur_every_non_eur_order_converts` : 15 ordres convertis, 2.51 EUR de change, coût complet 16.49 EUR, **14/19 au-dessus de 1 %**.
- `account_holds_the_quote_currency_no_conversion` : 0 ordres convertis, 0.00 EUR de change, coût complet 13.99 EUR, **14/19 au-dessus de 1 %**.

## 4. Les taxes locales, par place DÉCLARÉE

Ordre médian du compte : 21.54 EUR. La place n'est jamais déduite d'un symbole.

| place | taux à l'achat | sur l'ordre médian |
|---|---|---:|
| XETR | aucune ligne au barème | — |
| XLON | 0.50 % | 0.1077 EUR |
| XNAS | 0.00 % | 0.0000 EUR |
| XNYS | 0.00 % | 0.0000 EUR |
| XTSE | aucune ligne au barème | — |

**2 places sur 5 n'ont aucune ligne dans le barème** — ce qui n'est pas « taxe nulle mesurée ». Et trois taux dépendent d'une liste nominative publiée par l'administration, pas d'une capitalisation calculée : France (seuil 1 000 000 000 EUR), Espagne (seuil 1 000 000 000 EUR), Italie (seuil 500 000 000 EUR).
