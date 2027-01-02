# EIA — le calendrier des sorties du Weekly Petroleum Status Report

Lu le **2027-01-02** depuis le pilote local pour R166 (`docs/phase0/p22-eia-agenda.md`),
transcrit pour R169 (`PETROLEUM_SCHEDULE_EXCEPTIONS`, `app/services/eia_energy.py`).

| fichier | URL | SHA-256 | date que le document se donne |
|---|---|---|---|
| (non déposé, 13 Ko, gzip) copie de la Wayback Machine | https://www.eia.gov/petroleum/supply/weekly/schedule.php, lue via `web.archive.org/web/2026id_/…` | `a24acb74780b88384340e529622b8453c27da7eb120c2db59b23ca63c4921ac1` | aucune ; la copie est datée du **2026-12-19** par l'archive |

**La page vivante n'a pas été lue** : `www.eia.gov/petroleum/supply/weekly/schedule.php` et
`ir.eia.gov/wpsr/` rendent **403** (Akamai) depuis le pilote, avec ou sans en-tête de navigateur,
relu le 2027-01-02 à 10:47 UTC. Ce qui suit est donc la page **telle qu'archivée le 2026-12-19** :
elle ne dit pas si une ligne a été mise à jour depuis (la page du gaz marque ses lignes
`Updated`, trois sur douze l'ont été).

Domaine public (œuvre du gouvernement fédéral des États-Unis).

## Passage utilisé (transcrit)

« Release Schedule. The standard release time and day of the week will be at 10:30 a.m. eastern
time on Wednesday with the following exceptions. All times are eastern. »

| Data for the week ending | Alternate release date | Release day | Release time | Holiday |
|---|---|---|---|---|
| January 16, 2026 | January 22, 2026 | Thursday | 12:00 p.m. | Martin Luther King Jr. Day |
| February 13, 2026 | February 19, 2026 | Thursday | 12:00 p.m. | President's Day |
| May 22, 2026 | May 28, 2026 | Thursday | 12:00 p.m. | Memorial Day |
| September 4, 2026 | September 10, 2026 | Thursday | 12:00 p.m. | Labor Day |
| October 9, 2026 | October 15, 2026 | Thursday | 12:00 p.m. | Columbus Day |
| November 6, 2026 | November 12, 2026 | Thursday | 12:00 p.m. | Veterans Day |
| January 15, 2027 | January 21, 2027 | Thursday | 12:00 p.m. | Martin Luther King Jr. Day |
| February 12, 2027 | February 18, 2027 | Thursday | 12:00 p.m. | President's Day |
| May 28, 2027 | June 3, 2027 | Thursday | 12:00 p.m. | Memorial Day |
| July 2, 2027 | July 8, 2027 | Thursday | 12:00 p.m. | Independence Day |
| September 3, 2027 | September 9, 2027 | Thursday | 12:00 p.m. | Labor Day |
| October 8, 2027 | October 14, 2027 | Thursday | 12:00 p.m. | Columbus Day |
| January 14, 2028 | January 20, 2028 | Thursday | 12:00 p.m. | Martin Luther King Jr. Day |

## À relire

Chaque automne, et dès que la page vivante répond : la liste s'arrête au **2028-01-20**, et au-delà
la date servie sort `null` (`schedule_not_transcribed`), jamais prolongée.
