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
