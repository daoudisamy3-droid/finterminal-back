# R94 — la méthode de deux skills retenus, portée sur nos outils

Lot **P13-2**. `anthropics/financial-services` est **déjà mesuré et RETENU**
(Apache-2.0, fiche du 12/12 dans `docs/parallele/veille/`). **Ce lot ne rejoue
pas sa grille** — R98 a montré ce que coûte de rouvrir une grille déjà jouée. Il
ouvre les deux skills que la fiche nomme comme « reste à analyser » :
**`thesis-tracker`** et **`catalyst-calendar`**.

**Règle du lot P13 : on garde la méthode, on remplace la source de données par
nos outils.** Le code ne se recopie pas ; l'**attribution** se porte
(`anthropics/financial-services`, Apache-2.0).

Et la contrainte de la ligne, répétée ici parce qu'elle est facile à enfreindre
sans y penser : **ne rien installer dans l'environnement du back**, aucun
connecteur de données du dépôt lu.

## Ce que la fiche a DÉJÀ établi, et qu'on ne remesure pas

- **La valeur de ces skills est la FORME du livrable**, pas la donnée : le
  terminal sert des payloads, jamais une note.
- **`morning-note` est livré** (R66), et un seul de ses besoins n'était pas
  servi : la **révision de guidance** de la direction.
- **La ligne qui ne passe pas** : « Be opinionated — morning notes that just
  summarize news without a view are useless. » C'est l'inverse exact de la
  doctrine, qui interdit tout verdict maison. **La forme se reprend ;
  l'injonction d'opiner, non.**

## Critères, posés le 2026-12-27 AVANT d'ouvrir les deux skills

### C1 — `catalyst-calendar` doit être servi, à un trou près au plus

**Prédiction réfutable : tous les besoins de données de `catalyst-calendar` sont
servis par l'agenda unifié (R71) et les outils existants, à AU PLUS UN trou
près** — par symétrie avec `morning-note`, qui n'en avait qu'un. Si j'en trouve
deux ou plus, la prédiction tombe et le lot doit dire lesquels.

### C2 — `thesis-tracker` doit buter sur quelque chose que nous n'avons PAS

**Prédiction réfutable : `thesis-tracker` exige au moins un élément que le dépôt
ne sait pas servir, et ce sera de la PERSISTANCE** — suivre une thèse dans le
temps suppose de la stocker, or le terminal sert des payloads et ne garde un état
que pour le portefeuille, le livre fictif et les captures d'estimations. Si le
skill se contente de recalculer à la demande, la prédiction tombe.

### C3 — l'injonction d'opiner se retrouve dans les deux

**Prédiction réfutable : les deux skills portent la même injonction à prendre
parti que `morning-note`.** Si elle est propre à `morning-note`, alors la ligne
rouge est moins large que la fiche ne le laisse croire, et il faut le dire.

## La règle de décision, écrite avant de lire

**UNE MÉTHODE QUI SUPPOSE UN AVIS N'EST PAS UNE MÉTHODE QU'ON PEUT « ADAPTER ».**

C'est le piège de ce lot. Reprendre un gabarit en retirant simplement la colonne
« notre avis » produit parfois un livrable cohérent — `morning-note` l'a montré —
et parfois un livrable **vide de sens**, si tout le reste de la méthode n'existait
que pour soutenir cet avis. Les deux cas doivent être distingués par la lecture,
et le second doit être nommé comme un refus, pas maquillé en adaptation.

Donc la sortie du lot est, pour chaque skill : **méthode gardée**, **données
requises**, **outil FinTerminal qui les remplace**, **décision** — et la décision
a le droit d'être « on n'en reprend rien », à condition de dire pourquoi.

---

# Résultats, mesurés le 2026-12-27 — et MES DEUX PRÉDICTIONS SONT FAUSSES, EN SENS OPPOSÉS

Ingestion ciblée : `gitingest … -i "*thesis-tracker*" -i "*catalyst-calendar*"`,
commit `18162e3e891f`, **2 fichiers, 6 758 octets, 0 erreur de lecture**. Les
deux skills sont un `SKILL.md` chacun — aucun code, donc rien à ne pas recopier.

## C1 — RÉFUTÉE, et pas de peu : **3 besoins servis sur 19**

La prédiction annonçait « tout servi, à un trou près ». La ligne de la file est
du même avis : « l'agenda unifié de R71 sert déjà les six calendriers dont
`catalyst-calendar` a besoin ».

`catalyst-calendar` énumère **dix-neuf** types d'événements. Voici la mesure.

| besoin du skill | chez nous |
|---|---|
| date de publication des résultats | **servi** — `agenda` famille `resultats`, `ticker_earnings_calendar`, `watchlist_calendar` |
| réunions de la Fed | **servi** — `macro_fomc_meetings`, `agenda` famille `fomc` |
| emploi, inflation, PIB | **servi** — `macro_calendar`, `agenda` famille `macro` |
| **heure** de publication (avant / après séance) | **non servi** — aucun champ d'heure dans la chaîne des résultats |
| assemblée générale | **non servi** |
| journée investisseurs / journée analystes | **non servi** |
| journée des marchés de capitaux | **non servi** |
| échéance ou refinancement de dette | **non servi** |
| lancements de produits | non servi |
| décisions réglementaires, autorisations | non servi |
| renouvellements et expirations de contrats | non servi |
| jalons de fusion-acquisition | non servi |
| changements de direction | non servi |
| fin de période de blocage (*lockup*) | **non servi** |
| conférences sectorielles | **non servi** — les deux occurrences de « conference » dans `app/` sont l'URL de la conférence de presse du FOMC |
| salons professionnels | non servi |
| périodes de commentaire réglementaire | **partiel** — `ticker_comment_letters` sert les lettres **passées**, pas un calendrier |
| données sectorielles mensuelles | **partiel** — `macro_calendar` sert les publications officielles US, pas les séries privées |
| décisions BCE, Banque du Japon | **non servi** |
| événements géopolitiques | non servi — `macro_geopolitical_risk` est un **indice**, pas un calendrier |

**Trois servis, deux partiels, quatorze absents.**

Et l'asymétrie est l'inverse de ce que la ligne laissait croire : **nos six
familles d'agenda en servent TROIS que le skill ne demande pas** — dividendes,
introductions en bourse, divisions d'actions. Les deux listes se recouvrent sur
trois cases, pas sur six.

## C2 — RÉFUTÉE AUSSI, et dans l'autre sens : nous l'avons DÉJÀ, et mieux

La prédiction annonçait que `thesis-tracker` buterait sur de la **persistance**
que nous n'avons pas. C'est faux.

Son idée centrale est dans ses notes finales :

> « A thesis should be falsifiable — if nothing could disprove it, it's not a
> thesis » et « Track disconfirming evidence as rigorously as confirming
> evidence ».

**`app/services/committee_claims.py` fait exactement cela, et l'IMPOSE au lieu de
le conseiller.** Sa docstring porte la règle : « ce qu'une affirmation du haussier
ou du baissier doit porter pour être jugeable plus tard, et ce qu'elle n'a pas le
droit de porter ». Chaque argument devient une affirmation **falsifiable** —
variable, seuil, horizon, et l'outil FinTerminal qui la tranchera — inscrite en
**ajout seul** et **résolue par le code à l'échéance**.

Et la différence est de nature, pas de degré :

- **Le skill conseille** la falsifiabilité dans une note de bas de page, à un
  humain qui peut l'ignorer. **Le code la refuse en entrée** : une affirmation
  n'est inscrite que si le code sait **aujourd'hui** la trancher sans dépendre du
  jour où il la relit. Sept familles de variables sur huit sont **fermées, chacune
  avec sa raison mesurée**, et deux ne s'ouvriront jamais.
- **Notre solde compte les deux sens** (`hit_rate`, `COUNTED_STATE = "frozen"`), et
  sert sa propre limite d'indépendance dans le payload. Le scorecard du skill est
  un tableau que l'analyste remplit lui-même.

C'est le même constat que la fiche du 12/12 faisait déjà sur les trois règles
financières du dépôt : **« nous les appliquons DÉJÀ — deux fois mieux »**. Deux
passages indépendants, même conclusion, sur deux parties différentes du dépôt.

## La cause commune des deux erreurs, et c'est elle qui compte

**J'ai jugé les deux skills sur leur TITRE, pas sur ce qu'ils énumèrent.**

« catalyst-calendar » sonne comme notre agenda, donc je l'ai prédit couvert.
« thesis-tracker » sonne comme un état que nous ne gardons pas, donc je l'ai
prédit hors de portée. **Le contenu renverse les deux.** C'est la troisième
variante en trois lots du même défaut — après les 89 fichiers de R105 et les 81
outils de R109 : **une ressemblance de surface tenue pour une mesure.**

## C3 — réfutée dans la LETTRE, confirmée dans la SUBSTANCE

« Be opinionated […] without a view are useless » **n'apparaît dans aucun des
deux skills** : la phrase est propre à `morning-note`. La prédiction tombe donc.

Mais l'avis est là, sous forme de **colonnes** :

| skill | la colonne d'avis |
|---|---|
| `catalyst-calendar` | « **Our Positioning** — Long/Short/Neutral », « Impact (H/M/L) », « Any **pre-positioning recommended** », « **Risk management** ahead of binary events » |
| `thesis-tracker` | « **Action** : No change / Increase position / Trim / Exit », « **Target price** », « **Stop-loss trigger** », « Updated conviction » |

**Et la distinction a une conséquence pratique, c'est pour cela qu'elle est
écrite** : une **injonction** à opiner contamine toute la méthode et oblige à la
refuser en bloc ; une **colonne** d'avis se retire, et ce qui reste tient debout.
C'est précisément ce qui a permis de livrer `morning-note` sans sa colonne
« notre avis » (R66).

## Un troisième barème de conviction, trois lots de suite

`thesis-tracker` note la conviction **High / Medium / Low**. Après le **0 à 100**
des deux dépôts de R105 et notre **1 à 5**, cela fait **trois échelles en trois
lots**. La règle posée à R105 s'applique sans changement : l'échelle du dépôt est
1 à 5, et aucune reprise n'en introduit une seconde.

## Limites

- **Deux fichiers lus, pas le dépôt** : les autres skills d'`equity-research`
  (`sector-overview`, `initiating-coverage`) restent non ouverts, et la fiche du
  12/12 nomme toujours `financial-analysis`, les *cookbooks* et
  `scripts/orchestrate.py` comme non analysés.
- **Aucune ligne de code n'a été reprise, et il n'y en avait pas** : ces deux
  skills sont du texte. L'attribution reste due si leur **forme de livrable** est
  reprise, et elle est portée dans `docs/skills-portes.md`.
- **La table des dix-neuf besoins est une mesure datée.** Un test en relit la
  partie vérifiable — les outils nommés « servi » existent, l'heure de
  publication reste absente — mais il ne peut pas prouver qu'un besoin « non
  servi » le reste : il n'y a pas de façon fiable de chercher l'absence d'une
  famille de calendrier dans le code.

## Les défis — quinze, et celui qui a changé un test

**Quinze défis, quinze tombent** après correction (octets restaurés et vérifiés).

**Un défi n'est pas tombé du premier coup, et il avait raison.** Le test vérifiait
les six familles de l'agenda en cherchant leur nom **dans le texte du module** :
renommer `"introductions"` dans le dictionnaire `FAMILIES` n'a rien fait tomber,
parce que la chaîne subsistait ailleurs dans le fichier.

**Un test qui cherche un mot dans un source teste la rédaction ; un test qui lit
la structure teste le registre.** Corrigé en important `FAMILIES` et en comparant
le tuple de ses clés. Les trois défis rejoués tombent alors tous : renommer une
famille, en ajouter une septième, et effacer le verdict de la décision.

C'est la même leçon que D269 avait tirée d'un test qui lisait le code source et
cassait parce que la phrase avait changé alors que le contrat s'était renforcé —
ici dans l'autre sens : le source avait changé et le test ne l'a pas vu.
