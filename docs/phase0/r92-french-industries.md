# R92 — les portefeuilles sectoriels de Kenneth French, transcrits

R78 (`#1081`, `docs/phase0/historiques-sectoriels.md`) a mesuré l'archive et
laissé la transcription à faire. Ce lot la fait. **Tout ce que R78 a tranché est
repris tel quel et n'est pas remesuré** :

- **la bibliothèque ne publie AUCUNE condition d'utilisation, seulement un
  copyright** — « Copyright 2026 Eugene F. Fama and Kenneth R. French ». On cite
  la source et ce copyright, et on ne les présente **jamais** comme une licence ;
- **French ne se raccorde pas aux ETF sectoriels** : ce sont des rendements de
  portefeuilles définis par code SIC, pas des cours, et le découpage diffère du
  GICS. Servi **à côté**, un portefeuille à la fois, absences en `null` ;
- **le passé se réécrit à chaque millésime CRSP** : le millésime se sert avec la
  série ;
- profondeur **1926-07** en mensuel, mais **pas pour toutes les colonnes** : dans
  les découpages 38, 48 et 49, `Gold`, `Guns`, `Soda`, `Hlth`, `Softw`, `Garbg`
  et `Water` commencent plus tard.

## Le fait qui dicte la forme, et il est déjà mesuré

R78 a pesé les payloads : **un portefeuille mensuel tient en 21 194 octets au
plus**, mais un découpage entier **ne passe pas** — 10 industries pèsent
**209 338 octets**, 12 en pèsent **251 249**, contre un plafond de 204 800.

> **La route ne peut donc pas servir « le découpage en 12 ».** Ce n'est pas un
> choix de confort, c'est la mesure de R78 qui ferme la porte.

## Critères, posés le 2026-12-27 AVANT toute écriture de code

### C1 — l'archive répond encore, et le millésime a-t-il bougé ?

R78 a lu la base **CRSP 202610** le 11/12/2026, dernière observation
**2026-10**. Une seule archive est relue — le découpage en 12, celui que la
vue sectorielle rapprocherait — et trois choses sont comparées : les octets, le
millésime, la dernière observation.

**Prédiction réfutable : le millésime a changé** (deux mois et demi ont passé, et
R78 mesurait déjà six semaines de retard). Si c'est le cas, c'est la
démonstration du point 4 de R78 — le passé se réécrit — et le millésime servi
n'est pas décoratif. S'il n'a pas bougé, c'est écrit aussi.

### C2 — un portefeuille à la fois, et la borne est dans la ROUTE

La route sert **un** portefeuille, nommé. Demander un découpage entier doit
**échouer avant tout travail**, en 422, avec la mesure de R78 dans le message —
jamais une réponse tronquée, jamais un refus muet.

**Prédiction réfutable : le portefeuille le plus lourd du découpage en 12, servi
seul depuis 1926-07, tient sous 204 800 octets.** La mesure de R78 dit 21 194 au
plus ; si notre enveloppe le fait dépasser, c'est notre enveloppe qui est en
cause et elle est corrigée.

### C3 — les absences sont des `null`, et elles sont COMPTÉES

`-99.99` et `-999` sont les marqueurs d'absence de la bibliothèque. Servis tels
quels, ils seraient lus comme des rendements de **−99,99 %** — un chiffre
plausible pour un portefeuille sectoriel en 1929 ou en 2008, et c'est ce qui le
rend dangereux.

**Chaque marqueur devient `null`**, est compté dans `coverage`, et le début réel
de la colonne — première valeur non marquée — est servi à côté du début du
fichier. **Prédiction réfutable : le début réel du portefeuille le plus tardif du
découpage en 48 n'est PAS 1926-07**, R78 ayant mesuré `Gold`, `Guns` et `Soda` à
1963-07.

### C4 — le copyright est SERVI, et jamais sous le nom d'une licence

La ligne de copyright est dans le payload, dans un champ qui ne s'appelle pas
`license`. Un test vérifie que **le mot « licence » n'apparaît nulle part** dans
la réponse de cette famille — même doctrine que l'absence de « détresse » dans
les scores de qualité, et même raison : un mot sert de garantie dès qu'il est
écrit.

### C5 — ce qui ne doit pas changer

- **Aucune donnée de rendement gelée dans le dépôt.** R78 s'en est tenu aux
  dates et aux comptes ; ce lot aussi. Le gel de test porte des **formes**, pas
  des valeurs.
- **Budget de débit propre.** La bibliothèque de Dartmouth n'est ni la SEC, ni
  FINRA, ni la CFTC : **un limiteur par fournisseur, sans exception de
  commodité**, et aucune limite n'étant documentée, on reste prudent.
- **Dégradation gracieuse** : archive muette → `source: "none"`, jamais un 500.
- **Le compteur d'outils MCP se relit dans `list_tools()`**, jamais ici : **142
  au 2026-12-27** (1 + 54 ticker + 87 data), et le relevé des assertions se fait
  **par valeur courante, sans filtrer**, puis à la lecture — c'est la seule forme
  qui n'a rien perdu, et elle a été payée quatre fois.

## Règle de décision, écrite avant de mesurer

- **Si C2 est réfuté**, la route se borne davantage (une fenêtre de dates) avant
  d'élargir le plafond. **On borne l'appelant, on ne desserre pas le budget.**
- **Si le millésime a changé (C1), on ne compare pas les valeurs** : R78 n'en a
  gelé aucune, et deux millésimes ne se recoupent pas valeur à valeur. On note le
  changement, c'est tout.
- **Aucun rapprochement avec les ETF sectoriels n'est servi**, même en champ
  dérivé. R78 l'a tranché, et un rapprochement « pour information » serait un
  raccordement de fait.
