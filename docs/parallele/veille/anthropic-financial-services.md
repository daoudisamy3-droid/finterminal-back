# `anthropics/financial-services` — fiche de veille

Première fiche du dossier. Analysée le 12/12/2026 selon la doctrine locale :
**Gitingest en ligne de commande, GitDiagram, et la fiche d'identité par
`gh api`** — les trois, et dans cet ordre. Aucun code du dépôt n'a été exécuté.

**Classement : RETENU.** Licence permissive, contenu lisible, aucune dépendance
payante dans la partie qui nous intéresse.

---

## 1. Fiche d'identité

| | mesure du 12/12/2026 |
| --- | --- |
| Licence | **Apache-2.0** — permissive, reprise autorisée avec attribution |
| Archivé | non |
| Étoiles | 41 799 |
| Créé / dernier commit | 23/02/2026 → **30/11/2026** (`18162e3e8`) |
| Taille | 936 Ko, 361 fichiers |

Pas de licence absente, pas d'AGPL : les deux drapeaux que la doctrine impose de
lever ne se lèvent pas ici. **On peut reprendre le texte des skills**, pas
seulement s'en inspirer — à condition de porter l'attribution et la licence.

## 2. Ce que contient vraiment le dépôt — et le README ne le dit pas

| | mesuré |
| --- | ---: |
| Fichiers `SKILL.md` | **112** |
| Noms de skills **distincts** | **64** |
| Plugins | **18** |
| `.md` / `yaml` / `json` / `.py` / `.sh` | 241 / 40 / 39 / **17** / 5 |

**Le README annonce « 41 skills ».** Ce n'est ni le nombre de fichiers (112) ni
le nombre de noms distincts (64) : les skills sont **dupliqués d'un plugin à
l'autre** — `xlsx-author` existe en **neuf** exemplaires, `audit-xls` en
**sept**, `comps-analysis` et `pptx-author` en quatre. Un
compte annoncé dans un README ne dit pas ce qu'on va trouver dans l'arbre ;
c'est la même leçon que les compteurs d'outils MCP de ce dépôt-ci.

Les 18 plugins se rangent en trois familles, et **l'artefact Parallèle n'en
connaissait pas la structure** (il décrivait une liste plate) :

| Famille | Plugins |
| --- | --- |
| `agent-plugins` (10) | earnings-reviewer, gl-reconciler, kyc-screener, market-researcher, meeting-prep-agent, model-builder, month-end-closer, pitch-agent, statement-auditor, valuation-reviewer |
| `vertical-plugins` (6) | **equity-research (9)**, financial-analysis (13), fund-admin (6), investment-banking (9), operations (2), private-equity (10) |
| `partner-built` (2) | lseg (8), spglobal (3) |

Les comptes par plugin que l'artefact donnait sont **justes** là où il comptait
(equity-research 9, private-equity 10, investment-banking 9, earnings-reviewer
6). Il sous-comptait seulement `financial-analysis`, et il le disait.

## 3. Les connecteurs payants — où ils sont, et où ils ne sont PAS

C'est la mesure qui décide de tout, parce que la règle posée dans l'artefact est
« on garde la méthode du skill, on remplace sa source par nos outils MCP ».

| Manifeste `.mcp.json` | serveurs déclarés |
| --- | --- |
| `vertical-plugins/financial-analysis` | **12** : aiera, box, chronograph, daloopa, egnyte, factset, lseg, moodys, morningstar, mtnewswire, pitchbook, sp-global |
| `partner-built/lseg` | lseg |
| `partner-built/spglobal` | spglobal |
| `vertical-plugins/investment-banking` | **`{}` — vide, exprès** |
| `vertical-plugins/private-equity` | **`{}` — vide, exprès** |

**`equity-research` n'a AUCUN manifeste**, et c'est le plugin qui nous concerne.
Ses neuf skills ne citent un fournisseur payant que **trois fois en tout** (deux
« Bloomberg », un « FactSet »), en prose, comme exemples. Ce sont des fichiers
d'instructions purs.

> **Le piège de méthode, et il vaut au-delà de ce dépôt.** Les skills LSEG ne
> nomment **aucun** fournisseur dans leur texte, alors que leur manifeste en
> déclare un. À l'inverse, `market-researcher` n'a pas de manifeste mais cite
> Bloomberg six fois et FactSet cinq fois dans sa prose. **Le manifeste et le
> texte attrapent chacun ce que l'autre manque** : chercher la dépendance par un
> seul des deux chemins la rate une fois sur deux. Même forme que le compteur
> d'outils MCP perdu par un balayage filtré.

Et un défaut de mon propre relevé, corrigé par la mesure : un `grep` sur
`\.(py|sh|js|ts)` m'a rendu une vingtaine de fichiers `.js` **qui n'existent
pas** — il tronquait `plugin.json` en `plugin.js`. L'histogramme par extension
le dément : **zéro JavaScript**. Un motif qui matche un préfixe invente des
fichiers.

## 4. Ce que le dépôt apporte au FinTerminal — et ce qu'il n'apporte PAS

### Le seul code substantiel ne nous sert pas

`validate_dcf.py` (11 638 octets, **identique à l'octet près dans trois
plugins**) ne calcule pas un DCF : il **ouvre un classeur Excel avec `openpyxl`**
et y cherche des `#REF!`, des feuilles manquantes et trois incohérences. Le
FinTerminal ne produit aucun classeur. Le code est donc inutilisable tel quel,
et c'est un chantier évité.

### Et ses trois règles financières, nous les appliquons DÉJÀ — deux fois mieux

| Contrôle du script | État dans le dépôt FinTerminal |
| --- | --- |
| croissance terminale **<** WACC | **déjà gardé**, `app/services/dcf.py` — `discount <= terminal_growth` rend `None`, avec un code de raison nommé `terminal_growth_at_or_above_wacc`. Le script, lui, se contente d'un message dans une liste d'erreurs. |
| WACC dans une fourchette plausible | couvert par les bornes et la traçabilité de `dcf.py` |
| **part de la valeur terminale** | **déjà servie**, `app/services/equity_models.py` — `present_value_stage_one`, `present_value_terminal` et `terminal_share`, en nombres, sur `/ticker/{s}/equity-valuation` |

J'ai d'abord cru tenir un trou sur la part de la valeur terminale, parce que
`dcf.py` la calcule et ne la rend pas. **C'était faux** : elle est servie par
l'autre modèle, celui qui valorise. Vérifier avant d'annoncer un manque, pas
après.

### Ce qui reste réellement utile : des FORMATS, pas des données

Les skills de `equity-research` sont des gabarits de sortie — `morning-note`
(3 091 octets), `catalyst-calendar`, `thesis-tracker`, `sector-overview`,
`initiating-coverage`. Leur valeur est la **forme du livrable**, et le
FinTerminal n'en a aucune : il sert des payloads, jamais une note.

`morning-note` demande exactement ce que le terminal sait déjà rendre —
résultats de la nuit et surprises (`ticker_earnings_surprises`,
`watchlist_calendar`), relèvements et abaissements (`ticker_analyst_actions`),
publications macro du jour (`macro_calendar`), performance sectorielle
(`markets_sector_performance`), matières et devises (`markets_commodities`,
`markets_forex`), objectifs de cours (`ticker_price_target`). **Un seul de ses
besoins n'est pas servi : la révision de GUIDANCE de la direction.**

## 5. LA LIGNE QUI NE PASSE PAS, et il faut la nommer avant d'adopter quoi que ce soit

`morning-note` écrit, dans ses notes finales :

> « Be opinionated — morning notes that just summarize news without a view are
> useless. »

C'est **l'inverse exact de la doctrine du FinTerminal**, qui interdit tout
verdict maison : pas de charia rendue par moi, pas de « zone de détresse » sur
un Altman, pas de « extrême » sur un positionnement CFTC, pas de conseil
d'achat. Le dépôt est écrit pour un analyste **salarié qui engage sa
responsabilité** ; le terminal est écrit pour servir des faits à Daoudi, qui
tranche.

**Reprendre ce skill tel quel installerait un générateur d'avis au cœur d'un
outil bâti pour n'en donner aucun.** La forme se reprend ; l'injonction
d'opiner, non.

## 6. Proposition — un lot, pas une feuille

Un lot **« note du matin, faits seuls »** : une route qui compose, pour une
liste suivie, ce que les outils existants servent déjà — publications de la
nuit, surprises, actions d'analystes, agenda macro du jour, mouvements
sectoriels — **dans l'ordre de lecture du gabarit d'Anthropic, et sans la
colonne « notre avis »**.

Coût : aucune source neuve, aucune clé, aucune dépendance. Tout existe ; il
manque la composition et la mise en forme.

**Attribution à porter si le gabarit est repris** : `anthropics/financial-services`,
Apache-2.0.

## 7. Ce qui reste à analyser dans ce dépôt

- `financial-analysis` (13 skills) : c'est là que vivent les 12 connecteurs,
  mais aussi `skill-creator` et ses trois scripts Python.
- `managed-agent-cookbooks` et `scripts/orchestrate.py` : une boucle de
  passation entre agents, à rapprocher du pilote local.
- Les **10** `steering-examples.json` des `managed-agent-cookbooks` — mon
  premier relevé les avait nommés `.js`, cf. le défaut de motif du §3.

## 8. Note sur GitDiagram

Le schéma existe (généré le 25/11/2026) et il est **globalement juste sur les
répertoires de premier niveau**. Deux écarts relevés en le recoupant avec
l'ingestion : il **omet entièrement `plugins/partner-built/`** — donc les deux
seuls plugins qui portent des connecteurs partenaires — et il dessine « Data
connectors » comme un répertoire plutôt que comme les cinq manifestes. Sa page
porte elle-même l'avertissement qu'il est généré par IA. **Il a servi de
contre-épreuve, pas de source.**

## 9. Deux trouvailles de la seconde passe

### La duplication est EXPLIQUEE, pas seulement constatee

`scripts/sync-agent-skills.py` dit pourquoi 112 fichiers portent 64 noms : les
skills des `agent-plugins` sont des **copies vendorisees** de celles des
`vertical-plugins`, et son docstring nomme la source de verite — « The vertical
copy is the source of truth ». Le script efface puis recopie chaque dossier
bundle depuis sa source verticale.

Consequence pour nous, et elle change la cible : **ne jamais lire un skill dans
`agent-plugins`**. C'est une copie, qui peut etre en retard d'une
synchronisation sur l'original. Toute reprise part de `vertical-plugins`.

### `scripts/orchestrate.py` porte un avertissement d'injection qui VAUT pour le pilote

Le script est donne comme reference, pas comme implementation. Son interet est
son avertissement de securite, qui decrit exactement la forme du risque d'un
moteur autonome : une demande de passation entre agents est **rendue dans la
sortie texte**, laquelle est en aval de lecteurs de documents non fiables. Un
attaquant maitrisant un document traite peut y glisser un bloc de passation
litteral qui, s'il est reemis, sera reparse comme une instruction.

Ses deux parades, et elles sont bonnes : une **liste blanche dure** des cibles
(dix slugs figes, jamais une cible lue dans le texte) et une **validation de
schema** avant d'agir. Et sa propre preference, ecrite : faire passer une
passation par un appel d'outil dedie ou un evenement type, « que le modele ne
peut pas produire en citant du texte de document ».

**Verifie sur le pilote local de FinTerminal le 12/12/2026 : la surface
n'existe pas.** Ses scripts propres (`attendre_ci.py`, `attente_ci_247.py`,
`maj_etat.py`, `verrou.py`, `compteurs.py`) ne parsent que la sortie JSON de
`gh`, c'est-a-dire d'un outil local, et sa file de travail est faite des
fichiers du depot. Aucun `eval`, aucun `exec`, aucune extraction d'action depuis
un document externe. Releve par motif sur `json.loads`, les expressions
regulieres sur accolade, `eval` et `exec`.

C'est un resultat **negatif, et il est tout l'interet de la verification** : la
regle est a garder le jour ou le pilote lira une consigne ailleurs que dans ses
propres fichiers — une cible d'action ne se lit jamais dans un texte recu.

## 10. Note de methode : mon propre releve de fins de ligne s'est trompe

`grep -c $'\r'` sur cette fiche a rendu **174**, soit une ligne sur une : le
motif s'est reduit a une chaine vide et a matche tout. Python a tranche en une
ligne — **0 CRLF, 174 LF**. C'est exactement ce que le `CLAUDE.md` du depot
impose depuis le 11/12 : compter les octets en Python est le seul controle
fiable, et `cat -A` comme `grep` ne suffisent pas a trancher.
