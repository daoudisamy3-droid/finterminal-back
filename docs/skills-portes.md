# Deux skills portés sur nos outils — décision

> `CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
> la décision. Mesures : `docs/phase0/r94-deux-skills-portes.md`.

Lot **R94** (P13-2). Source : **`anthropics/financial-services`**, licence
**Apache-2.0**, commit `18162e3e891f` — dépôt déjà mesuré et **retenu** le
12/12/2026. **Aucune ligne de code n'a été reprise** : ces deux skills sont du
texte, pas du code. **Attribution portée ici**, comme la licence le demande.

Règle du lot P13 : **on garde la méthode, on remplace la source de données par
nos outils.** Et la règle posée avant de lire : **une méthode qui suppose un avis
n'est pas une méthode qu'on peut « adapter »** — la décision a le droit d'être
« on n'en reprend rien », à condition de dire pourquoi.

---

## `catalyst-calendar` — **méthode reprise en partie, périmètre réduit et dit**

### Méthode gardée

1. **L'aperçu glissant « cette semaine / la semaine prochaine »**, et non une
   simple liste triée par date. C'est ce que notre `agenda` ne fait pas : il rend
   90 jours à plat.
2. **L'archive des événements passés avec leur issue réelle** — « builds pattern
   recognition over time ». Chez nous ce n'est pas une idée neuve : c'est ce que
   `ticker_event_study` mesure déjà, et de façon plus stricte.

### Données requises, et ce qui les remplace

**Mesuré : 3 besoins servis sur 19**, deux partiels, quatorze absents (table
complète dans la Phase 0).

| servi | par |
|---|---|
| date de publication des résultats | `agenda` famille `resultats`, `watchlist_calendar` |
| réunions de la Fed | `macro_fomc_meetings`, `agenda` famille `fomc` |
| emploi, inflation, PIB | `macro_calendar`, `agenda` famille `macro` |

**Absents et nommés** : heure de publication, assemblée générale, journée
investisseurs, échéance de dette, fin de blocage, conférences, décisions BCE et
Banque du Japon, et neuf autres.

### Décision

**On reprend l'aperçu hebdomadaire, sur les trois familles qui se recouvrent, et
on écrit le périmètre dans le livrable.** Un « calendrier des catalyseurs » qui
n'en couvre que trois sur dix-neuf, servi sous ce nom, promettrait ce qu'il ne
tient pas — le même défaut que `DXY` nommant un indice qui n'est pas l'ICE DXY.

**Refusé** : les colonnes « Our Positioning », « Impact (H/M/L) », « pre-positioning
recommended ». Ce sont des avis, et la doctrine n'en rend aucun.

**Et l'écart avec la ligne de la file est à noter** : elle annonçait que l'agenda
unifié « sert déjà les six calendriers dont `catalyst-calendar` a besoin ». Nos
six familles en servent **trois** que le skill demande, et **trois qu'il ne
demande pas** (dividendes, introductions, divisions).

---

## `thesis-tracker` — **rien à reprendre : c'est DÉJÀ fait, et imposé au lieu d'être conseillé**

### Méthode gardée

Son idée centrale : **« A thesis should be falsifiable — if nothing could
disprove it, it's not a thesis »**, et **« track disconfirming evidence as
rigorously as confirming evidence »**.

### Ce qui la remplace — et pourquoi il n'y a rien à porter

`app/services/committee_claims.py` **l'applique déjà, et à l'entrée** : chaque
argument devient une affirmation falsifiable — **variable, seuil, horizon, et
l'outil FinTerminal qui la tranchera** — inscrite en **ajout seul** et **résolue
par le code à l'échéance**. `committee_scoring.py` compte les deux sens
(`hit_rate` sur l'état `frozen` seul) et sert sa propre limite d'indépendance.

La différence est de nature :

| | le skill | chez nous |
|---|---|---|
| falsifiabilité | **conseillée** en note de bas de page | **refusée en entrée** : sept familles de variables sur huit sont fermées, chacune avec sa raison mesurée |
| preuve contraire | « à suivre avec rigueur » | **comptée** : le solde porte les deux sens |
| issue | l'analyste remplit le tableau | **le code tranche à l'échéance** |

### Décision

**On n'en reprend rien, et c'est la bonne décision.** Porter ce skill
ajouterait un second registre de thèses à côté d'un registre qui fait la même
chose en mieux — exactement le doublon que R105 a évité sur l'échelle de
conviction.

**Trois choses sont écartées nommément** : « Action : Increase / Trim / Exit »
(conseil), « Stop-loss trigger » et « Target price » (conseil), et l'échelle de
conviction **High / Medium / Low** — **troisième barème rencontré en trois lots**,
après le 0 à 100 des dépôts de R105 et notre 1 à 5. L'échelle du dépôt reste
**1 à 5**, et aucune reprise n'en introduit une seconde.

---

## Ce que le lot laisse ouvert

- Les autres skills d'`equity-research` — `sector-overview`,
  `initiating-coverage` — ne sont **pas ouverts**.
- La fiche du 12/12 nomme toujours `financial-analysis` (13 skills, 12
  connecteurs), les *managed-agent-cookbooks* et `scripts/orchestrate.py` comme
  non analysés.
- **L'aperçu hebdomadaire n'est pas codé ici** : ce lot est une mesure et une
  décision. Le coder est un lot à part, et son périmètre est désormais écrit.
