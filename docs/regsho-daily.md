# Volume short quotidien FINRA — décision

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
la décision. Mesures : `docs/phase0/parallele-regsho-daily.md`.

Chantier **Parallèle, lot P7**, livré le 11/12/2026. Route
`GET /api/v1/ticker/{symbol}/short-volume`, outil MCP `ticker_short_volume`,
logique pure dans `app/services/reg_sho_daily.py`, client dans
`FinraService.get_reg_sho_daily`.

## Pourquoi cette famille existe à côté des deux autres

Le dépôt servait déjà deux données hors bourse, et **les deux sont en retard** :

| Famille | Granularité | Âge de la donnée servie |
| --- | --- | --- |
| `ticker_off_exchange_volume` (ATS) | hebdomadaire | 17 j (Tier 1) à 31 j (Tier 2) |
| `ticker_short_interest` (Rule 4560) | bimensuelle | 11 à 25 j |
| **`ticker_short_volume` (Reg SHO)** | **quotidienne** | **le jour de la séance** |

Publication mesurée à **22:18 UTC le jour même**, à douze secondes près sur
trois séances consécutives, soit environ 17 h 18 à New York. C'est la seule
donnée de flux hors bourse du terminal qui ne soit pas en retard d'une semaine
ou d'un mois, et c'est la justification entière du lot.

**Trois données différentes, jamais interchangeables** : un volume échangé, une
position ouverte, un volume de ventes à découvert déclaré. Les additionner ou
les comparer terme à terme n'aurait aucun sens.

## À la demande, et pas d'ingestion — l'arbitrage du short interest, pas celui du 13F

L'API expose un filtre **centré titre**
(`securitiesInformationProcessorSymbolIdentifier`), donc la prémisse qui
justifiait le pré-calcul en base de `refresh_13f.py` — aucune API ne répond
« qui détient ce titre » — n'a pas d'équivalent ici. Mesuré : **un mois en
0,52 à 0,62 s, l'année glissante entière en 2,68 s**, 47 Ko servis.

Ingérer le CDN coûterait **545 Ko par séance, environ 136 Mo par an**, pour
supprimer deux secondes. C'est le même calcul que celui qui a écarté les
133 Mo de séries du screener, et il tombe du même côté.

## L'API et pas le CDN, alors que le CDN est quatre fois plus profond

Les deux voies servent **le même chiffre** : sur AAPL, RIO et EOG, la somme des
lignes de l'API égale le fichier consolidé à **0,0** près, champ par champ
(short, total, exempt). Et le consolidé est lui-même la somme exacte de ses
trois fichiers de place, vérifiée sur **12 324 symboles, 0 écart**.

L'API filtre par titre, le CDN non. L'API garde **une année glissante**, le CDN
remonte à **août 2018**. Le choix est donc : à la demande sur un an, et le CDN
nommé comme la seule voie plus profonde — un chantier d'ingestion à part,
chiffré, non fait. `coverage.archive_beyond_api` le porte dans le payload
plutôt que dans ce fichier seul.

**La troncature est servie, pas tue.** Demander trois ans rend un an, et une
requête sans aucune borne de date rend les mêmes 252 séances : la profondeur
est silencieusement coupée côté FINRA. `coverage.window_truncated` et
`coverage.oldest_available` le disent. C'est le défaut de la licence ICE sur
les séries de spread, qui répondent sans dire qu'elles ne portent que 3 ans — la
seule différence est qu'ici, le payload le dit.

## Quatre règles du dépôt appliquées sans adaptation

1. **Aucun verdict.** Un volume short déclaré n'est ni un pari baissier ni une
   vente : FINRA ne publie pas le sens des échanges, et un teneur de marché
   déclare du short en tenant son carnet. Ce serait un **cinquième
   vocabulaire** après `ACCUMULATION`/`DISTRIBUTION`, `BREADTH_UP`/`BREADTH_DOWN`,
   la position courte bimensuelle et le positionnement CFTC. `short_ratio` est
   la division `short / total`, servie à six décimales. Un test vérifie qu'aucun
   mot de jugement n'entre dans les valeurs servies — **et pas dans `notes`**,
   dont le rôle est précisément de nier ces mots.
2. **`null ≠ 0`, dans les deux sens.** Mesuré : 0 ligne à zéro sur les 12 325
   du consolidé, donc une séance absente n'est jamais une séance nulle. Un
   `total_volume` absent ou nul rend `short_ratio: null`, jamais une division
   protégée ; un `short_volume` réellement nul reste `0.0`.
3. **Les trous sont nommés, jamais comblés.** `coverage.gaps` liste les jours
   ouvrés sans ligne pour que la courbe s'interrompe. **Aucun calendrier de
   fêtes n'est tabulé** : Thanksgiving 2026 n'a pas de fichier et le lendemain,
   demi-séance, en a un. Un calendrier à entretenir tombe en panne en silence
   l'année où personne ne le prolonge ; un trou nommé reste honnête.
4. **Le budget de débit est celui de FINRA**, `FINRA_LIMITER`, jamais celui
   d'un autre régulateur. Le CDN et l'API sont le même émetteur de règles, donc
   le même budget — la règle « un limiteur par régulateur » n'impose pas un
   limiteur par nom d'hôte.

## Le TTL est de 3 h, et pas des 24 h de ses deux voisines

C'est la seule des trois familles FINRA qui change tous les jours, et elle
change à 22 h 18 UTC. Un TTL de 24 h écrit à 20 h servirait la veille pendant
les vingt heures suivant la publication — le défaut que `governance` et
`short_interest` documentent déjà, sur une donnée vingt-quatre fois plus
rapide. 3 h borne le retard à 3 h, au prix de huit requêtes de 0,5 s par titre
consulté et par jour, contre les 1 200 par minute que FINRA autorise.

La fenêtre demandée entre dans la clé, et sa borne basse est relative à
aujourd'hui : **la clé change donc de toute façon à chaque jour civil**, et deux
fenêtres ne partagent jamais une entrée.

## Deux pièges à ne pas réintroduire

**Les volumes sont fractionnaires, et rien ne les arrondit.** 61,8 % des lignes
du consolidé portent un volume non entier (AAPL : 5 853 520,655614). Un nombre
d'actions à virgule invite au `round()` ; la cause n'a pas été mesurée, donc
elle n'est ni expliquée ni corrigée. Les volumes de gré à gré, eux, sont
entiers : la virgule naît dans les fichiers des places de marché, pas dans le
format.

**Une classe d'actions s'écrit ici avec une barre** (D155, corrige la mesure
du lot P7). Berkshire B est sous `BRK/B`, Brown-Forman B sous `BF/B` : la
première lecture avait essayé `BRK-B`, `BRK.B`, `BRKB` et `BRK B`, jamais la
barre. `consolidatedShortInterest`, lui, le sert sous `BRKB`. La porte reste
`^[A-Z]{1,5}$`, ouverte en plus à la classe à tiret d'une lettre.

**Le filtre de l'API ignore la casse.** `BCPC` (Balchem) ramène aussi les
lignes de `BCpC`, un autre titre, et elles s'additionnaient : 51 284 titres
vendus à découvert servis le 11/12/2026 contre 49 112 au consolidé. Seul le
symbole exact est sommé. Deux collisions ce jour-là (`BCPC`, `TPC`). Le short
interest et les volumes ATS, lus sur les mêmes deux titres, ne mélangent pas.

Rejouer : `python -m scripts.measure_regsho_classes 20261209 20261210 20261211`
(le verdict y sort `tombe` à cause de `BCPC`, dont la somme brute de l'API est
justement fausse).

## Vérifié sur la route servie, pas seulement en test

Bout en bout contre la vraie API, pile ASGI complète, le 11/12/2026 :

| Appel | Réponse |
| --- | --- |
| `AAPL?days=5` | 200, `source: finra`, 5 séances, dernière 2026-12-10, **633 ms**, 2 636 octets |
| `RIO?days=3` | 200, 3 séances |
| `ZZZZQ?days=5` (inconnu, 5 lettres) | 200, **`no_rows`**, série vide, `gaps: []` — jamais un zéro |
| `BRK-B` | 404 `out_of_coverage` |
| `AIXA.DE` | 404 `out_of_coverage` |
| `ZZZZQQ` (6 lettres) | 404 `out_of_coverage` |

**Les deux derniers 404 n'ont pas la même cause, et la raison servie le dit
maintenant.** `AIXA.DE` porte un suffixe de place ; `ZZZZQQ` est simplement
trop long pour `^[A-Z]{1,5}$`. La première version de cette route affirmait
« porte une classe d'actions ou un suffixe de place » dans les deux cas —
faux pour le second, et c'est le genre d'affirmation fausse dans un corps
d'API que la doctrine du `reason` existe pour éviter. La raison nomme
désormais les trois causes : classe d'actions, suffixe de place, longueur
hors bornes.

## Ce qui n'est pas servi

- **Le pourcentage du flottant** : pas plus ici qu'au short interest, et pour
  la même raison déjà mesurée — la seule source de substitution rendait 1 009 %
  sur BRK-B.
- **Les cinq autres fichiers du CDN** (places de marché, gré à gré). Leur somme
  est déjà servie et vérifiable par `facilities`; les servir séparément
  ajouterait cinq appels pour la même information.
- **Tout rapprochement avec le volume consolidé de Yahoo.** Ce serait la part
  du volume total traitée à découvert, et elle buterait sur le même piège que
  `share_of_consolidated` des volumes ATS : FINRA ne rétro-ajuste pas un
  fractionnement, Yahoo si. Candidat v2, avec la garde `split_in_window` déjà
  écrite pour l'autre famille.
