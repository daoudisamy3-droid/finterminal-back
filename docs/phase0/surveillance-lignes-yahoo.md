# D236-4 — une surveillance qui dit qu'une ligne de Yahoo disparaît chez tous les titres à la fois

## La question

En décembre 2026, Yahoo a cessé de servir six lignes du compte de résultat
(`Total Revenue`, `EBITDA`, `Basic EPS`, `Diluted EPS`, les deux moyennes
d'actions) sur tous les titres à la fois (D236). Personne ne l'a vu venir : la
panne a été trouvée par hasard pendant F159, et la date où elle a commencé
n'est pas connue. Depuis D236-3, `/fundamentals` NOMME ces six lignes quand
elles manquent, mais titre par titre, à la demande : rien ne dit « cette ligne
a disparu partout », et rien ne surveille les autres lignes que le dépôt lit
chez Yahoo.

Avant d'écrire une surveillance, trois choses se mesurent : sur quel panel, à
quelle cadence, et avec quelle règle elle crie sans crier pour rien.

## Ce qui existe déjà

- Le job planifié `estimates` (`0 22 * * *`, service `cron-estimates`) lit déjà
  Yahoo CHAQUE JOUR pour les positions ouvertes et les titres suivis
  (`scripts/snapshot_estimates.py`, `portfolio_symbols` + `watchlist_symbols`).
  Un `Job` porte une SÉQUENCE d'étapes (`fails_to_deliver` y a ajouté le 13F) :
  une étape de plus n'exige aucun service Railway neuf.
- Des états Yahoo d'AVANT la panne, gelés dans le dépôt :
  `tests/fixtures/yf_fundamentals/` (`7203.T`, `8306.T`, `AIXA.DE`, `RIO.L`,
  `TSCO.L`, annuels) ; les six lignes y sont servies.

## Protocole — écrit et commité AVANT la lecture

**Panel, choisi par une règle.** Les positions ouvertes et les titres suivis
tels que le MCP les sert le 2026-12-20 vers 23:15 UTC (`portfolio_summary`,
`watchlist`), dédoublonnés par cotation lue chez Yahoo (`AIXA` → `AIXA.DE`) :
`RIO`, `AIXA.DE`, `EOG`, `TMDX`, `TTAN`, `BSX`, `ADBE`, `PODD`, `NAVN`, `RS`,
`MPWR` — **11 titres**. C'est exactement le panel que lit déjà `estimates`.

**Lignes surveillées.** Toutes celles que le dépôt lit chez Yahoo : chaque
libellé de chaque chaîne de `yf_fundamentals.YF_LINES` (trois états), plus
`yf_fundamentals.WATCHED_INCOME_LINES` (dont `EBITDA`, lu par l'écran).

**Lectures.** Par titre, comme l'application : `yfinance.Ticker(s)`, comptes
annuels (`income_stmt`, `balance_sheet`, `cashflow`) et compte de résultat
trimestriel (`quarterly_income_stmt`). Une ligne est SERVIE sur un titre si
elle porte au moins une valeur non nulle et non `NaN` (un `0` est une valeur).
Un titre dont la lecture lève est compté à part, jamais comme « ligne absente ».
Durée de la lecture du panel chronométrée.

**Règle de la surveillance (celle qu'on juge).** Pour un état et une
fréquence, une ligne est **absente partout** quand elle n'est servie sur aucun
des titres lus sans erreur, à condition qu'au moins 5 titres l'aient été (sinon
`panel_insuffisant`, aucun verdict). Elle **a disparu** quand elle était servie
sur au moins un titre à la lecture de référence et qu'elle est absente partout
à celle-ci. Référence de cette mesure : les fixtures d'avant la panne, pour les
deux titres qu'elles partagent avec le panel ET pour les cinq titres qu'elles
portent (une ligne y est « attendue » si au moins un d'eux la sert).

**Critères.**

- **C1 — la règle crie sur la panne connue.** Parmi les six lignes de D236,
  chacune encore absente des 11 titres est signalée « absente partout ». (Si
  Yahoo les a rétablies, C1 n'est pas jugé et la règle se juge sur C2 seul.)
- **C2 — la règle ne crie pas pour rien.** Hors des six, aucune ligne attendue
  n'est signalée « absente partout ». Toute ligne signalée en plus est relue
  titre par titre : une disparition réelle est une trouvaille (inscrite comme
  dette), pas un faux cri ; un faux cri fait échouer C2.
- **C3 — la marge.** Hors des six, au plus 3 lignes attendues sont servies par
  un SEUL titre du panel (une ligne portée par un seul titre crie dès que ce
  titre change, sans que la source ait rien perdu). Les lignes à un seul
  porteur sont nommées.
- **C4 — le coût.** La lecture des 11 titres tient en moins de 120 s.

**Décision, écrite avant.**

- C1, C2, C3 et C4 passent : la surveillance s'écrit (D236-5) comme une
  **seconde étape du job `estimates`** — même panel, même cadence quotidienne,
  aucun service Railway neuf. Elle écrit une ligne par (jour, état, fréquence,
  ligne) avec le nombre de titres lus et de titres qui la servent ; `/health`
  sert un bloc qui nomme les lignes absentes partout et celles qui ont disparu
  depuis la veille, avec son seuil d'âge ; `cron-watchdog` sort en 1 sur une
  disparition NOUVELLE seulement (une panne de plusieurs semaines ne doit pas
  le laisser rouge chaque matin et noyer ses autres alertes — piège déjà payé
  par le surveillant, lot 26-2a). Une étape qui lit Yahoo en échec fait sortir
  le job en échec, étape nommée ; une ligne absente n'est PAS un échec du job.
- C3 échoue : les lignes à un seul porteur ne sont pas surveillées, et le bloc
  les nomme comme telles.
- C2 échoue : la règle ne s'écrit pas ; la ligne reste ouverte avec le faux cri
  nommé.
- C4 échoue : la surveillance devient hebdomadaire.

Aucun critère ne se réécrit après lecture sans le dire.

## Résultat — lu le 2026-12-20 à 23:13 UTC, critères inchangés

Gel : `docs/phase0/surveillance-lignes-yahoo.json` (11 titres, 69 libellés sur
quatre cadres). Protocole commité et poussé avant la lecture (`c6e712fa`,
premier commit de la branche `dette/d236-4-surveillance-yahoo`).

| critère | mesuré | seuil | verdict |
|---|---|---|---|
| C1 — les six de D236 signalées | 6 / 6 en annuel, 6 / 6 en trimestriel, chacune servie sur 0 titre sur 11 | toutes | **passe** |
| C2 — aucune autre ligne attendue signalée | 0 sur 57 (annuel : 11 + 21 + 14 ; trimestriel : 11) | 0 | **passe** |
| C3 — lignes attendues à un seul porteur | 0 ; le moins porté : `Depreciation` et `Common Stock Dividend Paid` (4 / 11), `Income Tax Payable` (5 / 11) | ≤ 3 | **passe** |
| C4 — durée de lecture du panel | 12,0 s (0,6 à 0,9 s par titre, 4,6 s pour le premier) | < 120 s | **passe** |

**Lu en plus, et qui compte pour la suite.**

- La panne dure au 2026-12-20 à 23:13 UTC : les six lignes, sur les 11 titres,
  en annuel comme en trimestriel. Toutes les autres lignes lues par le dépôt
  sont servies.
- `RIO` n'a aucun compte de résultat trimestriel chez Yahoo (Rio Tinto publie
  par semestre) : 10 titres lus en trimestriel, sans erreur. Une surveillance
  trimestrielle compte donc sur 10 titres, au-dessus du minimum de 5.
- Le panel de 11 titres est celui du jour : un titre ajouté ou retiré de la
  liste suivie le change. Le minimum de 5 titres lus est ce qui garde la
  règle d'un panel trop mince ; le bloc servi doit dire combien de titres ont
  été lus.

## Décision appliquée (celle écrite avant : les quatre critères passent)

La surveillance s'écrit en D236-5, comme une seconde étape du job `estimates`,
avec la règle mesurée ici : une ligne est « absente partout » quand aucun des
titres lus (au moins 5) ne la sert ; elle « a disparu » quand elle était servie
au passage précédent. Le bloc de `/health` nomme les deux, avec le nombre de
titres lus et la date du passage ; `cron-watchdog` ne sort en 1 que sur une
disparition nouvelle.

**Le premier passage ne verra pas la panne de décembre comme une
« disparition »** : sans passage précédent, rien n'a disparu. Il la verra comme
six lignes « absentes partout », ce qui est exact. D236-5 décide s'il faut
amorcer la référence avec les fixtures d'avant la panne ; cette mesure montre
que ce serait juste (les 69 libellés y sont servis par au moins un titre, et
aucune ligne hors des six n'est signalée aujourd'hui).

Ce que ça ne fait pas : aucune ligne de code dans `app/`, aucun job planifié.

Rejouer : `python -m scripts.measure_surveillance_lignes_yahoo --fetch`
(réseau : Yahoo, depuis le poste) puis
`python -m scripts.measure_surveillance_lignes_yahoo` (relit le gel
`docs/phase0/surveillance-lignes-yahoo.json`).
