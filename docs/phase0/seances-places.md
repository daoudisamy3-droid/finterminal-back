# F11-0 — Séances des places : Phase 0

Feuille : « État des séances par région » (Marchés › Indices · Forex ·
Matières), préalable des horloges du front (F13). Rejouable :
`python -m scripts.measure_seances_places` (relit les transcriptions déposées
dans `docs/sources/` et les compare au calendrier installé).

**Ce document est écrit et poussé AVANT toute lecture de valeur.** Les critères
ci-dessous ne bougent plus après ce commit ; un écart se dit au §5, jamais en
réécrivant le §3.

## 1. La question

La route voulue dit, pour chaque place : ouverte ou fermée maintenant, et la
prochaine ouverture ou fermeture. L'Arborescence proposait `yf.Market` (Yahoo),
qui ne rend qu'un état instantané « sans table de jours fériés » : il ne peut
pas dire la prochaine ouverture. Le dépôt sert déjà la séance d'une place pour
la fiche d'ordre (lot 8b-2, `app/services/market_session.py`) à partir de
`exchange_calendars`, sur **cinq places seulement** — celles recoupées en
Phase 0 (`docs/phase0/fiche-ordre.md` §4), parce que servir un calendrier jamais
relu serait affirmer des jours fériés qu'on n'a pas lus.

**La bibliothèque** (crible du 2026-11-18) : `gerrymanoim/exchange_calendars`,
licence **Apache-2.0**, non archivé, dernier commit sur `master` le
2026-11-14, déjà épinglée en 4.13.2 (`requirements.txt`). Le README la dit
fermée hors séance régulière (pré-ouverture, enchères et pause de midi
comprises). GitDiagram ne connaît pas le dépôt (404) ; Gitingest du README et
de `exchange_calendar.py` lu (30,6 k jetons). Aucun service payant, aucune clé.

Avant d'écrire la route, il faut savoir **quelles places** ont un calendrier
conforme à ce que leur opérateur publie.

## 2. Ce qui est figé avant la lecture

**Les dix places candidates** : celles des indices que sert `markets_indices`
et celles du portefeuille.

| place | MIC | opérateur |
|---|---|---|
| New York (NYSE) | XNYS | NYSE |
| New York (Nasdaq) | XNAS | Nasdaq |
| Toronto | XTSE | TMX |
| Londres | XLON | London Stock Exchange |
| Paris | XPAR | Euronext |
| Francfort (Xetra) | XETR | Deutsche Börse |
| Tokyo | XTKS | JPX |
| Hong Kong | XHKG | HKEX |
| Séoul | XKRX | KRX |
| Sydney | XASX | ASX |

**Le témoin** : pour chaque place, la page de l'opérateur qui publie ses jours
de fermeture et ses horaires, téléchargée le jour de la lecture et déposée dans
`docs/sources/` (URL, SHA-256, date de lecture, date que la page se donne,
transcription des seuls passages utilisés). Jamais un résumé de moteur de
recherche, jamais de mémoire.

**La période** : du 2026-01-01 à la fin de la dernière année que l'opérateur
publie, bornée par `last_session` du calendrier installé.

**Ce qui se compare** (jours ouvrés du lundi au vendredi seulement) :

- **fermetures** : l'ensemble des jours de semaine sans séance selon le
  calendrier contre l'ensemble des jours de fermeture complète publiés ;
- **séances spéciales** : clôtures anticipées et ouvertures retardées publiées
  contre celles du calendrier, avec leur heure locale ;
- **horaires réguliers** : ouverture et clôture de la séance continue (et la
  pause de midi pour Tokyo et Hong Kong), heure locale, sur une séance ordinaire
  de la période.

## 3. Les critères

- **C1 — fermetures** : zéro écart sur la période, dans les deux sens (un jour
  fermé que le calendrier ignore, ou un jour ouvert qu'il ferme).
- **C2 — séances spéciales** : zéro écart sur la période, date et heure.
- **C3 — horaires** : ouverture, clôture et pause identiques à la minute.
- **C4 — témoin lisible** : la page rend 200 et porte la liste de la période ;
  sinon la place n'est pas jugée (ni servie, ni dite fausse).

**Décision fixée d'avance** :

- une place sert **si et seulement si** C1 à C4 tiennent ; une place qui tombe
  est nommée avec l'écart, jamais corrigée à la main dans le code (un correctif
  se propose en amont, à la bibliothèque) ;
- si au moins une place par région (Amériques, Europe, Asie-Pacifique) tient,
  **F11-1** code la route à la requête (calcul local, aucune lecture réseau,
  aucune table, donc ni cron ni `/health`) et un outil MCP en lecture ; sinon
  F11 se bloque avec la mesure ;
- les fermetures imprévisibles (typhon à Hong Kong, deuil national) ne sont
  dans aucun calendrier publié d'avance : la route le dira dans sa réponse.

Descriptif, sans critère : nombre de jours de fermeture par place, places à
pause, bornes du calendrier.

## 4. Découpage

F11-0 (cette mesure), F11-1 (la route et l'outil MCP), puis F13 (les horloges
du front) derrière F11-1.

## 5. Résultats

À écrire après la lecture.
