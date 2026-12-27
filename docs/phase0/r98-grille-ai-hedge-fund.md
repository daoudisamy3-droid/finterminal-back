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

# Résultats, mesurés le 2026-12-27

## Les critères, un par un

### C1 — TENUE

Les deux licences sont explicites et permissives, aucun dépôt n'est archivé :

| Dépôt | Licence | Archivé | Dernier commit | Étoiles |
|---|---|---|---|---|
| `virattt/ai-hedge-fund` | **MIT** | non | 2026-12-08 (`4b9a91e472ba`) | 65 290 |
| `AI4Finance-Foundation/FinRobot` | **Apache-2.0** | non | 2026-12-24 (`6b1a4f7588b9`) | 8 649 |

Aucun des deux ne tombe dans « idée seulement » pour motif de licence.

### C2 — TENUE, et plus nettement que prévu

La prédiction était qu'**au moins un des deux** produit un verdict d'achat.
**Les deux en produisent**, et l'un l'écrit comme une interdiction de s'abstenir.

| | `ai-hedge-fund` | `FinRobot` |
|---|---|---|
| Vocabulaire de sortie | `bullish` / `neutral` / `bearish`, conviction `[-1, +1]` | **`BUY` / `HOLD` / `SELL`**, conviction `[0, 1]` |
| L'abstention est-elle permise ? | **OUI, de première classe** : `Signal(value=0.0, metadata.abstained=True)` | **NON, interdite** : « There is no "review" / "abstain" option », « **Never refuse to call** » |
| Exécution | courtier simulé, « does **not** actually make any trades » | rapport d'analyste |

**C'est la mesure centrale du lot.** Les deux dépôts produisent un verdict, donc
les deux sont hors doctrine quant au livrable ; mais ils se séparent exactement
là où ce terminal se juge lui-même : l'un fait de l'abstention un résultat, et
l'autre l'interdit par écrit.

**Et la contradiction est interne à FinRobot** : son agent taureau a le droit de
rendre une liste d'arguments **vide** (« there is no lower bound »), tandis que
son juge n'a pas le droit de ne pas trancher. La couche qui rassemble la preuve
peut s'abstenir ; la couche qui conclut ne peut pas.

### C3 — TENUE, sur les deux, et le pire cas est ici

La prédiction était qu'**au moins un** des deux perd des fichiers sans
`PYTHONUTF8=1`. Les deux en perdent.

| Dépôt | fichiers annoncés, sans | fichiers annoncés, avec | **erreurs cp1252, sans** | avec | jetons, sans → avec |
|---|---:|---:|---:|---:|---|
| `ai-hedge-fund` | 136 | 136 | **6** | 0 | 242,7k → **262,7k** |
| `FinRobot` | 649 | 649 | **111** | 0 | 1,2 M → **1,9 M** |

**Le compte annoncé est identique des deux côtés.** Sans le `grep`, rien ne
distingue une ingestion complète d'une ingestion amputée de 111 fichiers et de
58 % de son contenu.

**Quatre dépôts sur quatre, maintenant** : R93 avait mesuré le défaut sur
`pyvar` et `claude-equity-research`, R98 le mesure sur ces deux-là. La leçon de
R93 n'était pas un cas particulier — **c'est le comportement par défaut de
l'outil sur cette machine**, et la commande de la doctrine le déclenche.

### C4 — TENUE

Aucun code exécuté, aucune dépendance installée, aucun code recopié. Les deux
ingestions ont été faites dans un dossier dédié (`ingest98/`), lecture seule.
Aucune des quatre notes de R93 n'a été retouchée. Les dépendances payantes sont
signalées en tête de chaque porte A.

## Ce que la règle de décision a changé

**« Un écart entre GitDiagram et le code tranche pour le code. »** Elle a mordu,
et elle a sauvé la conclusion du lot.

Le schéma de FinRobot est daté du **2026-11-03**, soit **sept semaines avant le
dernier commit**. Il voit les trois générations et `engine/orchestrator.py`
existe là où il l'annonce — mais il s'arrête à « Lead agent → Research
pipelines » et **ne nomme aucun des huit agents du moteur**. Le mot `judge`
apparaît **47 fois dans le code** et **zéro fois dans le schéma**.

Autrement dit : **le schéma manque précisément ce que ce lot cherchait.** S'en
tenir à lui aurait rendu une fiche disant que FinRobot est un pipeline de
recherche, sans voir ni le débat contradictoire, ni l'interdiction de
s'abstenir, c'est-à-dire sans voir le motif qui l'écarte.

Le schéma de `ai-hedge-fund`, lui, est produit depuis `4b9a91e` — **le commit
même qui a été lu ici** — et il est juste sur ses 28 arêtes.

## Les deux notes

| Dépôt | Note | Porte A | Porte B | Porte C | Décision |
|---|---|---|---|---|---|
| `virattt/ai-hedge-fund` | **15 / 20** | fermée sur la donnée | fermée sur le livrable | MIT | **RETENU — structure seulement** |
| `AI4Finance-Foundation/FinRobot` | **15 / 20** | **ouverte** | **FERMÉE** | Apache-2.0 | **ÉCARTÉ** |

**Deux notes identiques, deux décisions opposées.** C'est exactement ce que la
règle écrite avant la mesure annonçait : *une note mesure l'intérêt, les portes
décident.* FinRobot a la meilleure porte A des deux — données gratuites par
défaut, `yfinance` et `edgartools`, les clés payantes reléguées à un trousseau
optionnel — et c'est pourtant lui qui est écarté.

## Ce que le lot rapporte, et ce qu'il refuse

**Quatre règles retenues, par transcription** :

1. **Un modèle n'écrit aucun chiffre lui-même** ; il cite un identifiant de
   preuve et la couche de rendu remplit la valeur (FinRobot). La garantie la plus
   forte contre un nombre inventé que la veille ait produite.
2. **Un avis déclare son horizon, et il est jugé à cet horizon-là**
   (`ai-hedge-fund`). Nouveau : notre `fund_committee` n'attache aucun horizon à
   un avis, donc rien ne dit à quelle échéance il serait jugé.
3. **Une affirmation de valorisation nomme l'hypothèse porteuse** derrière son
   chiffre, faute de quoi elle est tautologique (FinRobot). Nouveau : `/dcf` sert
   ses hypothèses, mais rien n'oblige un commentaire à les nommer.
4. **Une donnée cassée ne devient jamais un avis neutre** (`ai-hedge-fund`).
   Confirmation d'une règle que nous avons déjà sur quatre chemins.

**Et refuse** : la donnée de `ai-hedge-fund` (payante à l'appel, option de
paiement crypto), le livrable des deux (un verdict d'achat), et tout code de
l'un comme de l'autre.

## Le défaut que ce lot n'a pas commis, et pourquoi il faut le dire

Le défaut récurrent de ce chantier est **la conclusion écrite avant la mesure**.
Ici, trois prédictions ont été écrites et poussées (`888a2b4d`) avant la moindre
lecture, et les trois sont tombées du bon côté — mais **deux ont été plus
sévères que prévu** (les deux dépôts produisent un verdict, les deux perdent des
fichiers), et aucune n'a été relâchée après coup.

En revanche, **le protocole s'est trompé sur le nom de ses propres portes** : il
annonçait « porte A = licence, porte B = verdict », alors que la grille en
service depuis les quatre fiches de R93 est **A = clé et coût, B = adéquation au
cas, C = licence**. La grille réelle a été reprise telle quelle et le protocole
n'a pas été réécrit pour masquer l'écart. **C'est la cinquième fois qu'un
protocole de ce chantier décrit de mémoire un état qu'il n'a pas relu** — et la
leçon est la même qu'en R91 : *une contrainte citée n'est pas une contrainte
mesurée*, y compris quand la contrainte est la sienne.
