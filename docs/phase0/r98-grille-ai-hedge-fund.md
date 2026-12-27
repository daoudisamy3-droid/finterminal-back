# R98 — `virattt/ai-hedge-fund` et FinRobot à la grille sur 20

Deux dépôts nommés par le lot P8 et jamais mesurés. **La grille et la doctrine
des trois outils ne sont pas rediscutées ici** : elles viennent de R93 et des
quatre fiches déjà notées (`claude-trading-skills` 17/20, `finance-skills`
16/20, `pyvar` 14/20, `claude-equity-research` écarté sur la porte B).

## La commande d'ingestion porte la correction de R93

R93 (`#1400`) a mesuré que `PYTHONIOENCODING=utf-8`, que la doctrine prescrit,
gouverne les **flux standard** et non l'encodage par défaut d'`open()` : sur
Windows, Gitingest remplace alors en silence le contenu de tout fichier portant
un octet absent de cp1252 par un message d'erreur, **à l'intérieur de sa propre
sortie**, en annonçant tous ses fichiers lus. Sur `claude-equity-research`, les
deux fichiers perdus étaient **le README et `docs/installation.md`**.

    PYTHONUTF8=1 PYTHONIOENCODING=utf-8 python -m gitingest <url> -o <repo>.txt
    grep -c "Error reading file with" <repo>.txt   # doit rendre 0

**Le contrôle est obligatoire, pas décoratif** : le compte de fichiers annoncé
est identique dans les deux cas, donc rien ne distingue une ingestion complète
d'une ingestion amputée sans lui. C'est la première application de cette leçon.

## Les deux portes, et elles se ferment AVANT la note

- **Porte A — licence.** Absente = tous droits réservés, **idée seulement**.
  AGPL = **idée seulement**. Dans les deux cas la note est calculée mais aucune
  reprise de code n'est possible, et c'est dit en tête de fiche.
- **Porte B — verdict.** Un dépôt dont le livrable obligatoire est une
  recommandation d'achat ou de vente est **écarté sur ce seul motif**, quelle
  que soit sa note. Deux précédents : `jakeschincariol/day-trader-skill` et
  `trad`. Ce dépôt ne rend aucun verdict d'achat ; la délégation d'arbitrage de
  Daoudi le dit sans ambiguïté.

## Ce qu'on cherche, et ce qu'on ne cherche pas

**La STRUCTURE des personas** — comment un rôle est défini, ce qu'il reçoit en
entrée, ce qu'il doit rendre, comment plusieurs rôles sont arbitrés. **Jamais
leurs verdicts**, jamais leur source de données payante. Notre équipe de fonds
existe déjà (`fund_committee`, `fund_scorecard`, `fund_proposals`) : la question
est ce que ces deux dépôts font autrement, pas ce qu'ils concluent.

## Critères, posés le 2026-12-27 AVANT toute lecture

### C1 — les deux dépôts existent et leur licence est lisible par `gh api`

**Prédiction réfutable : les deux portent une licence permissive explicite** et
aucun n'est archivé. `virattt/ai-hedge-fund` est très visible, FinRobot vient
d'un laboratoire universitaire : l'un et l'autre ont intérêt à une licence
claire. Si l'un n'a **aucune** licence, il passe en « idée seulement » et c'est
écrit en tête de fiche avant toute note.

### C2 — la porte B se referme sur AU MOINS UN des deux

**Prédiction réfutable** : un dépôt nommé « hedge fund » dont les agents
s'appellent comme des investisseurs connus produit un verdict d'achat, et c'est
précisément ce que la porte B refuse. **Si les deux passent la porte B**, la
prédiction tombe et c'est une bonne nouvelle : deux structures réutilisables
plutôt qu'une.

### C3 — l'ingestion complète CHANGE le compte par rapport à l'ingestion amputée

**Prédiction réfutable : au moins un des deux dépôts perd des fichiers sans
`PYTHONUTF8=1`.** C'est la généralisation que R93 appelle : le défaut y a frappé
**deux dépôts sur deux** parmi ceux qui n'avaient jamais été ingérés. Si les deux
rendent 0 erreur dans les deux configurations, le défaut est plus rare que R93 ne
le laissait croire, et **ce sera écrit comme tel** — une leçon transverse dont la
portée se mesure, elle aussi.

### C4 — ce qui ne doit pas changer

- **Aucun code exécuté**, aucune dépendance installée, aucun paquet importé
  depuis un dépôt ingéré. Lecture seule, dans un dossier dédié.
- **Aucun code recopié**, même sous licence permissive : ce lot note, il ne
  reprend pas. **Une formule publiée se transcrit, du code ne se recopie pas.**
- **Aucune note existante révisée.** Les quatre fiches de R93 ne sont pas
  retouchées : rejouer la grille avec plus d'indulgence pour faire entrer un
  cinquième dépôt serait pire que de ne pas la rejouer.
- **Tout produit payant caché est signalé** : clé obligatoire, abonnement, API
  imposée par défaut. R93 a démasqué un abonnement déclaré en clair ; le
  Parallèle en a démasqué **cinq** qui ne l'étaient pas.
- **Une fiche par dépôt** dans `docs/parallele/veille/`, portant les trois outils
  et le commit lu, pour que la lecture se rejoue.

## Règle de décision, écrite avant de mesurer

- **Un écart entre GitDiagram et le code tranche pour le code.** Le schéma est
  généré par une IA ; la doctrine de Daoudi le dit et ce lot ne l'oublie pas.
- **Une note n'autorise rien à elle seule.** Un 18/20 derrière une porte fermée
  reste « idée seulement ». La note mesure l'intérêt, les portes décident.
- **Si un dépôt est écarté, la raison est écrite aussi longuement qu'une
  acceptation.** Écarté compte autant que retenu — c'est déjà la règle des
  quatre fiches existantes, et un test l'épingle depuis R93.


---

# Résultats, mesurés le 2026-12-27 — et le lot s'est trompé deux fois

## D'ABORD : LES DEUX FICHES EXISTAIENT DÉJÀ

**La ligne de la file disait « deux dépôts nommés par le lot P8 et jamais
mesurés ». C'était faux.** `docs/parallele/veille/P8-ai-hedge-fund.md` (20 124
octets, **18/20, retenu**) et `P8-FinRobot.md` (28 191 octets, **17/20, retenu**)
datent du **15/12/2026**, portent la grille P0 complète, les trois portes, la
note critère par critère et la liste de ce qui est repris fichier par fichier.

**C'est mot pour mot le défaut que R93 avait trouvé six jours plus tôt** — ses
quatre fiches de P13 existaient déjà, avec leur note et leur verdict. R98 l'a
répété **au lot suivant**, après l'avoir écrit, documenté et verrouillé par un
test. La leçon n'est donc pas « vérifier avant d'ouvrir un lot de veille »,
qui était déjà écrite noir sur blanc : c'est qu'**une leçon écrite ne protège de
rien tant qu'elle n'est pas un contrôle**. Rien, dans la façon dont un lot de
veille s'ouvre, n'oblige à lister `docs/parallele/veille/` d'abord.

**Conséquence sur ce lot** : les deux fiches rédigées par R98 ont été
**supprimées** plutôt que gardées à côté des anciennes, et leurs apports réels
ont été versés en post-scriptum daté dans les fiches existantes — la forme que
R93 avait employée. **Aucune note n'a été révisée** : 18/20 et 17/20 tiennent.

## ENSUITE : LA PORTE B DE FINROBOT, OÙ LE LOT S'EST TROMPÉ SUR LE FOND

R98 concluait **« FinRobot ÉCARTÉ, porte B fermée »**, au motif que le livrable
obligatoire de son juge est un `BUY` / `HOLD` / `SELL` dont l'abstention est
explicitement interdite. **Le raisonnement est faux**, et la fiche du 15/12
portait déjà la bonne lecture :

> « Le verdict du juge, lui, ne sert pas la case — mais il ne la ferme pas : il
> sert de contre-exemple nommé. »

**La porte B juge l'adéquation à LA CASE QU'ON SERT, pas la nature du produit
fini du dépôt.** La case P8 demande la structure des personas ; ce qu'on en
reprend, ce sont huit fichiers de consigne et un patron de fabrique de vingt
lignes. Le juge est la pièce qu'on **laisse**. Le précédent invoqué ne
s'appliquait pas : `claude-equity-research` a été écarté parce que le verdict
**était** la chose à reprendre.

**Le 17/20 et le « retenu » tiennent.** Ce que la relecture apporte sur ce point
est une formulation, pas un verdict : **la contradiction est interne au dépôt**,
son agent taureau ayant le droit de rendre une liste d'arguments vide quand son
juge n'a pas le droit de ne pas trancher. C'est exactement la ligne de partage
entre ce qu'on reprend et ce qu'on laisse.

## CE QUE LE LOT APPORTE RÉELLEMENT : LE DÉFAUT D'INGESTION, MESURÉ DES DEUX CÔTÉS

C1 et C3 ont été tenues, et C3 est le seul apport de fond de ce lot.

### C1 — tenue

| Dépôt | Licence | Archivé | Dernier commit | Étoiles |
|---|---|---|---|---|
| `virattt/ai-hedge-fund` | **MIT** | non | 2026-12-08 (`4b9a91e472ba`) | 65 290 |
| `AI4Finance-Foundation/FinRobot` | **Apache-2.0** | non | 2026-12-24 (`6b1a4f7588b9`) | 8 649 |

### C3 — tenue sur les deux, et le pire cas est ici

| Dépôt | fichiers annoncés, sans | avec | **erreurs cp1252, sans** | avec | octets, sans → avec |
|---|---:|---:|---:|---:|---|
| `ai-hedge-fund` | 136 | 136 | **6** | 0 | 990 080 → **1 070 944** |
| `FinRobot` | 649 | 649 | **111** | 0 | 5 001 028 → **8 186 700** |

**Le compte annoncé est identique des deux côtés.** Sans le
`grep -c "Error reading file with"`, rien ne distingue une ingestion complète
d'une ingestion amputée de 111 fichiers et de 58 % de son contenu.

Les six fichiers perdus sur `ai-hedge-fund` : `hedge_fund/README.md`,
`hedge_fund/tui/home.py`, `paper_view.py`, `shared.py`, `test_paper.py`,
`test_paper_view.py`. **Un README, une fois de plus** — R93 avait mesuré le même
défaut sur `claude-equity-research`, où les deux fichiers perdus étaient le
README et `docs/installation.md`.

**Quatre dépôts sur quatre** : ce n'est pas un cas particulier, c'est le
comportement par défaut de l'outil sur cette machine, et **la commande de la
doctrine le déclenche**.

### Et un second défaut de gitingest, que le drapeau NE corrige PAS

La fiche du 15/12 notait que `VISION.md` sort en `[Binary file]`. La relecture a
vérifié ce point précis, parce qu'il ressemblait au même défaut : **ce n'en est
pas un.** Le fichier sort en `[Binary file]` avec `PYTHONUTF8=1` **comme sans**,
à l'identique. **Les deux marqueurs de gitingest ont des causes distinctes**, et
le drapeau ne corrige que le second. Un correctif qui aurait été annoncé comme
réparant « les fichiers perdus » aurait donc été faux d'un cas sur deux.

### C2 — la prédiction était juste sur les faits, fausse sur sa conséquence

La prédiction disait qu'« au moins un des deux produit un verdict d'achat ».
**Les deux en produisent**, c'est mesuré, et ils se séparent là où ce terminal se
juge lui-même :

| | `ai-hedge-fund` | `FinRobot` |
|---|---|---|
| Vocabulaire de sortie | `bullish` / `neutral` / `bearish`, conviction `[-1, +1]` | `BUY` / `HOLD` / `SELL`, conviction `[0, 1]` |
| L'abstention est-elle permise ? | **OUI, de première classe** : `Signal(value=0.0, metadata.abstained=True)` | **NON, interdite** : « Never refuse to call » |

**Mais la conséquence que R98 en tirait — fermer la porte B — ne suivait pas**,
pour la raison dite plus haut. Un fait juste et une conséquence fausse : c'est
la forme la plus coûteuse d'erreur, parce que la mesure donne confiance dans la
conclusion.

### C4 — tenue

Aucun code exécuté, aucune dépendance installée, aucun code recopié, dans un
dossier dédié en lecture seule. Les dépendances payantes sont signalées : pour
`ai-hedge-fund`, l'unique client de données est `api.financialdatasets.ai`,
**payant à l'appel** (« Pay Financial Datasets per call with x402 instead of an
API key », `pyproject.toml`) ; pour `FinRobot`, les quatre clés de fournisseurs
vivent dans un trousseau **optionnel**, la donnée par défaut étant `yfinance` et
`edgartools`.

## Le schéma contre le code

La règle « un écart entre GitDiagram et le code tranche pour le code » a mordu
sur `FinRobot`, et la fiche du 15/12 l'avait déjà relevé — « les 8 consignes de
poste n'apparaissent nulle part ». La relecture le **chiffre** : le mot `judge`
apparaît **47 fois dans le code et zéro fois dans le schéma**, lequel est daté du
**2026-11-03** pour un dernier commit du **2026-12-24**, soit sept semaines de
retard. Le schéma d'`ai-hedge-fund`, lui, est produit depuis `4b9a91e` — le
commit même qui a été ingéré — et ses 28 arêtes sont justes.

## Bilan honnête de ce lot

Les trois critères ont été écrits et poussés au commit `888a2b4d` **avant toute
lecture** : c'est la seule chose que ce lot a faite dans le bon ordre, et c'est
ce qui rend l'aveu ci-dessus vérifiable plutôt que gracieux.

**Ce qu'il apporte** : le défaut d'ingestion mesuré sur deux dépôts de plus, la
distinction entre les deux marqueurs de gitingest, le chiffrage de l'écart
schéma/code, et la formulation de la contradiction interne de FinRobot.

**Ce qu'il a coûté** : deux fiches écrites en doublon de fiches existantes, et un
verdict erroné sur la porte B, l'un et l'autre corrigés avant publication.

**Et les deux défauts ont la même racine** : *une contrainte citée n'est pas une
contrainte mesurée.* Le protocole a nommé ses propres portes de mémoire
(« A = licence, B = verdict ») au lieu de relire la grille en service, et c'est
cette lecture de mémoire qui a produit le verdict faux. La même phrase a été
écrite en R91, puis en R93, puis ici. **Tant qu'elle reste une phrase et non un
contrôle, elle se répétera** — et la garde qui manque est nommée : refuser
d'ouvrir un lot de veille sans avoir listé `docs/parallele/veille/`.
