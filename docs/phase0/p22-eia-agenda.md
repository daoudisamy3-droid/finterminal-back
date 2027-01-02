# R166 (P22-16) — l'agenda des rapports hebdomadaires de l'EIA : Phase 0

Rejouable : `python -m scripts.measure_p22_eia_agenda` (sans réseau, lit deux copies dans
`mesures/`) puis `--freeze` → `docs/phase0/p22-eia-agenda.json`. Critères A1 à A4 fixés dans
l'en-tête du script. Lecture du 2027-01-02. **Aucun code dans `app/`.**

## A1 — ce que les trois outils servent déjà

| outil | date de la dernière publication | date de la PROCHAINE | heure |
|---|---|---|---|
| `energy_gas_storage` | `released_date` = **2026-12-31** (écrite par l'EIA) | `next_release_date` = **2027-01-07** (écrite par l'EIA) | `released_time_et` = 10:30 a.m. |
| `energy_petroleum_status` | **aucune** : `published_at` = `null` (« l'API v2 ne sert pas d'heure de sortie ») | **aucune** | seulement la règle `wednesday 10:30` |
| `macro_calendar` (90 j) | — | **aucune ligne EIA** : FRED, onze publications suivies, aucune de l'EIA ; 16 lignes rendues sur 90 jours (13 chômage, 3 Michigan) | aucune heure |

Le gaz a donc déjà ce que la case demande, **la prochaine date comprise**. Le pétrole a
seulement une règle (`release.weekday`), sans date de la semaine : c'est lui qui manque.
`macro_calendar` n'est pas le bon endroit (filtre FRED explicite).

## A2 — lu ou déduit

- **Gaz** : la prochaine date est **lue** (écrite dans le fichier de l'EIA). Rien à déduire.
- **Pétrole** : la date de la semaine est **déduite** d'une règle. Elle ne se lit nulle part
  dans le payload servi.

## A3 — une règle contre le calendrier publié des exceptions

Les deux pages de calendrier de l'EIA ne listent que les **exceptions** aux jours habituels.
Leurs lignes ont été lues, puis comparées semaine par semaine à une règle de jours fériés
fédéraux américains (observés le vendredi ou le lundi quand le jour tombe un week-end).

| page | exceptions publiées | retrouvées par la règle | inventées par la règle | publiées mais non prévues |
|---|---|---|---|---|
| pétrole (2026-2027) | 12 | **12** | 0 | 0 |
| gaz (2025-2027) | 12 | 9 | 1 (`2025-12-24`) | 3 (`2025-01-08`, `2025-12-29`, `2026-12-23`) |

- **Pétrole** : la règle « mercredi 10 h 30 ; un férié du lundi au mercredi de la semaine →
  jeudi midi » retrouve les 12 exceptions, sans une de trop. Réserve : la règle a été écrite
  **après** avoir lu la page, sur 12 lignes ; et la page lue est une copie d'archive.
- **Gaz** : la règle « jeudi 10 h 30 ; férié le jeudi → mercredi midi ; férié le mardi ou le
  mercredi → vendredi » fait 9 sur 12, et **les trois ratés sont exactement les trois lignes
  que la page marque `Updated`** : un deuil national le 9 janvier 2025, Noël 2025 (report au
  lundi 29 décembre, pas au mercredi 24), et le 23 décembre 2026 (« Christmas Eve and Christmas
  Day », veille de Noël décrétée fermée, pas un férié du calendrier). **Une règle n'est pas un
  calendrier** : elle se tromperait sur les jours de deuil et de fermeture décidés par décret.
  C'est pour ça que le gaz se LIT (champ de l'EIA) et ne se déduit pas.

## A4 — horizon et fraîcheur des sources

- Gaz : page `ir.eia.gov/ngs/schedule.html` lisible directement (200), dernière exception
  publiée **2027-11-24** (Thanksgiving) ; il n'y a donc **aucune exception publiée** pour
  janvier à octobre 2027, ce qui veut dire « rien de prévu à ce jour », pas « rien ne changera »
  (trois lignes ont été mises à jour après coup).
- Pétrole : `www.eia.gov/petroleum/supply/weekly/schedule.php` et `ir.eia.gov/wpsr/` sortent en
  **403** depuis le pilote (Akamai, même avec un en-tête de navigateur). Seule la **copie de la
  Wayback Machine du 2026-12-19** se lit. Dernière exception : **2028-01-20**. Cette copie a
  dix-sept jours et ne dit pas si la page vivante a été « Updated » depuis : **un calendrier
  servi au pétrole doit dire d'où il vient et à quelle date il a été lu**.
- Non mesuré : si Railway (où tourne un job planifié) atteint ces deux pages. Le 403 du pétrole
  vient du pilote ; une lecture automatique serait à mesurer avant d'être promise.

## Ce que la mesure tranche pour la suite (R166 n'écrit aucun code)

1. **Gaz** : rien à ajouter côté serveur, `released_date` et `next_release_date` sont déjà
   servis. Reste le badge (front) : lire ces deux champs, afficher l'âge (`data_age_days`).
2. **Pétrole** : deux options, au choix du lot suivant.
   - *a)* servir la date **déduite** par la règle `mercredi 10 h 30` décalée aux jeudis
     listés, étiquetée `origine: "regle"` (jamais présentée comme publiée), avec la liste des
     exceptions transcrite depuis la page de l'EIA (citée avec son URL et sa date de lecture,
     dans `docs/sources/`). Coût : une liste à rafraîchir chaque automne.
   - *b)* ne servir **que** l'âge et la règle, sans date (état actuel) et afficher « prochain
     rapport : mercredi, sauf jour férié ». Coût nul, moins utile.
   La 12/12 du pétrole plaide pour *a)* ; le 9/12 du gaz rappelle qu'on ne déduit pas ce qu'on
   peut lire.
3. Aucun ticket `arbitrage` : rien ne demande une clé, un compte ni une dépense.
