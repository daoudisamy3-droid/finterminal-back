# R111 — les quatorze notions du tri : CRITÈRES, figés avant toute lecture

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de la
décision. **Écrit et poussé le 2026-12-21 AVANT d'avoir téléchargé, ouvert ou
transcrit la moindre vidéo.** R112 a dû avouer l'ordre inverse ; ici l'ordre est
vérifiable dans l'historique du dépôt.

## Le périmètre, relevé avant de commencer

`veille.md` donne **dix-sept** liens pour les quatorze notions annoncées par
R102 — douze *reels* Instagram et cinq vidéos YouTube :

| | liens | ce que la file en attend |
|---|---|---|
| Instagram | IG-4, IG-5, IG-7, IG-8, IG-10, IG-11, IG-56, IG-65, IG-68, IG-82, IG-86, IG-90 | des notions : bêta instable, risque de base, surajustement, carnet d'ordres, *footprint* |
| YouTube | YT-1 à YT-4 (tutoriels **officiels** du terminal Bloomberg), YT-12 (présentation d'Anthropic) | ce qu'un terminal professionnel fait vraiment ; `PORT` recoupe l'attribution de Brinson |

## LES DEUX PORTES QUI PEUVENT TOUT ARRÊTER, écrites d'avance

1. **Aucun contournement d'accès, et ce lot y est exposé plus que les autres.**
   Si Instagram exige une connexion, des témoins de session, ou refuse notre
   client, **on s'arrête et on l'écrit**. Pas de compte, pas de témoins
   empruntés, pas d'en-tête maquillé pour passer un contrôle. Le tri avait déjà
   relevé que **quatre liens sont refusés par Instagram** et les avait comptés
   comme *inconnus* plutôt que comme écartés : c'est la bonne convention et
   elle est reprise ici.
2. **Rien de payant.** `claude-watch` transcrit par les sous-titres, et retombe
   sinon sur l'API Whisper — **qui exige une clé payante**. Donc : **une vidéo
   sans sous-titres n'est PAS transcrite**, le trou est compté, et il n'est
   jamais comblé par un appel payant. Un *reel* vertical sans sous-titres est
   le cas le plus probable du lot.

## Ce qu'une notion doit produire pour être dite « passée »

Trois éléments, et l'absence du troisième rend le lot inutile :

1. **ce que la vidéo affirme**, en une phrase, avec son horodatage ;
2. **si le terminal le sert déjà** — vérifié dans le code ou par un appel, pas
   de mémoire ;
3. **une décision** : retenue (et pour quel lot), écartée (et pourquoi), ou
   **déjà servie**.

## Les deux recoupements à faire, nommés avant de regarder

- **IG-86** est soupçonné d'être un **doublon de `ticker_implied_volatility`**,
  déjà servi. S'il l'est, la conclusion est « déjà servi » et non « à faire » —
  et c'est un résultat, pas un échec.
- **IG-68**, après R112 (`#1311`), ne pose plus qu'une question étroite :
  `ffn` fournit deux diagnostics de surajustement (PBO et Sharpe dégonflé),
  mais **aucun ne rebat l'ORDRE de transactions existantes**. La seule chose
  que cette vidéo peut encore apporter est **cette méthode-là**. Si elle décrit
  en réalité le PBO, la conclusion est « déjà couvert par `ffn` ».

## Critères de réussite, chiffrés d'avance

- **C1** — le nombre de liens réellement lisibles est **mesuré et publié**, y
  compris s'il vaut zéro. Un lot qui ne lirait rien reste un lot livré, à
  condition de dire pourquoi.
- **C2** — toute notion lue porte ses trois éléments ci-dessus. Une notion sans
  sa vérification dans le code est **non traitée**, pas « probablement déjà
  servie ».
- **C3** — aucune décision d'achat, aucun palmarès, aucun seuil présenté comme
  un verdict : ces vidéos sont des légendes de réseau social, et le terminal
  n'en sert aucune conclusion.
- **C4** — les tutoriels Bloomberg (YT-1 à YT-4) ne servent qu'à **lister des
  fonctions**, jamais à copier une interface ni un contenu sous droits. Le
  terminal n'imite pas Bloomberg, il mesure ce qu'un professionnel attend.
- **C5** — si une vidéo contredit une mesure déjà faite dans le dépôt, **c'est
  la mesure du dépôt qui gagne**, et la contradiction est écrite.

## Ce qui serait un échec de méthode

Conclure qu'une notion est « déjà servie » **sans l'avoir cherchée dans le
code**. C'est le défaut que le Parallèle a vu quatre fois en un mois — la
conclusion écrite avant la mesure — et ce lot y est particulièrement exposé,
puisque chaque notion ressemble à quelque chose que le terminal fait déjà.

---

# RÉSULTATS — mesurés le 2026-12-21, après les critères ci-dessus

## C1 : combien de liens sont réellement lisibles

**Dix-sept sur dix-sept.** Et les deux portes du préambule se sont ouvertes de
façon INVERSE à ce qu'on attendait :

| | attendu | **mesuré** |
|---|---|---|
| Instagram refuse l'accès | redouté (le tri comptait 4 liens refusés) | **0 refus sur 11** — tous servis publiquement, sans compte ni témoin |
| sous-titres disponibles | espérés | **aucun sur Instagram**, automatiques sur YouTube |

Le chemin gratuit n'est donc **pas** la transcription mais **l'image** :
`yt-dlp` télécharge le *reel* public, `ffmpeg` en tire une vue toutes les cinq
secondes, et ces *reels* sont des cartes de texte et de graphiques — ils se
**lisent**. **L'API Whisper payante n'a jamais été appelée**, et ne l'a pas
été parce qu'elle était inutile, pas parce qu'on s'est contenté de moins.

## Les quatre notions RETENUES, et ce que le code dit de chacune

### IG-10 — le risque de base, et il vise NOTRE PROPRE TABLE

Couvrir une exposition WTI avec du Brent laisse la base `W_t − C_t` exposée :
**52,90 $ par baril** le 17 avril 2020, sur les relevés quotidiens de l'EIA.

**Le coup porte chez nous.** `app/config_portfolio.py` :

```python
PORTFOLIO_COMMODITY_MAPPING = {
    "EOG": ["CL=F", "BZ=F", "NG=F"],   # WTI, Brent, gaz
}
```

Nous rattachons EOG **au WTI ET au Brent** — exactement la paire dont IG-10
montre qu'elle a divergé. Le commentaire dit « matières corrélées », et rien
dans le payload ne dit que deux matières corrélées peuvent s'écarter de
cinquante dollars. **C'est le meilleur apport du lot** : une notion qui ne
demande aucune source neuve, seulement de dire ce que la table tait.

### IG-68 — trois techniques, les trois absentes du dépôt

Le *reel* en porte trois, et non une : **Monte-Carlo sur l'ORDRE des
transactions** (160 transactions, 57 % de gagnantes, graine publiée),
***walk-forward* à 5 fenêtres** avec hors-échantillon recousu, et **surface de
sensibilité aux paramètres** (*profit factor* sur une grille `lookback` ×
`stop × ATR`, où l'on cherche un plateau et non un pic).

Vérifié dans le code, et non supposé :

| technique | dans le dépôt ? |
|---|---|
| rebattage de l'ordre des transactions | **non** — `shuffle`/`permutation` n'existent que dans des `scripts/measure_*`, jamais dans `backtest_family` |
| *walk-forward* | **non** — les occurrences sont des faux positifs (`SLOOS`, `sample_weekly_last`) |
| surface de sensibilité d'une stratégie | **non** — `sensitivity` existe pour la projection DCA, autre objet |

`backtest_family.py` n'offre que `spa_test` (Hansen), qui corrige les **tests
multiples** : autre garde-fou, autre question. **Et R112 avait déjà mesuré que
`bt` et `ffn` ne fournissent pas le rebattage d'ordre.** La boucle se ferme :
cette méthode n'existe ni chez nous, ni dans les deux bibliothèques retenues.

### IG-86 — le doublon soupçonné N'EN EST PAS UN

La file soupçonnait un doublon de `ticker_implied_volatility`. **Mesuré,
c'est faux.** Le *reel* sert un **cône de mouvement implicite** sur une
semaine. Or :

- `volatility_cones.py` écrit noir sur blanc qu'il **« ne projette un
  horizon »** — il sert des percentiles de volatilité RÉALISÉE, descriptifs ;
- `option_chain.py` sert la volatilité implicite **sans aucun mouvement
  attendu** (`expected_move`, `implied_move` : absents).

**Et l'arbitrage doctrinal est plus subtil qu'il n'y paraît.** Le terminal ne
sert aucune valeur future. Un cône de mouvement implicite ressemble à une
prévision — **il n'en est pas une** : c'est une lecture du PRIX DES OPTIONS
AUJOURD'HUI, une observation, au même titre qu'un cours. Servi comme « ce que
le marché optionnel chiffre à cette date », il respecte la doctrine ; servi
comme « ce que le titre va faire », il la viole. **La différence est dans le
libellé, et c'est pour cela qu'elle doit être écrite avant de coder.**

### IG-4 — un bêta unique ment, et nous servons déjà son incertitude

Bêta ajusté de l'énergie américaine passant de **0,57 à 1,37** selon la
pondération post-rupture (63 séances glissantes, octobre 2008), sur la
**bibliothèque de données de Kenneth French** — source académique, gratuite et
citable.

`risk_metrics.py` sert déjà `beta` **avec `beta_se`**, son erreur type : le
dépôt dit donc déjà qu'un bêta est incertain. Ce qu'il ne sert pas, c'est un
bêta **par régime** ou glissant, qui est le point du *reel*. **Le vrai gain
n'est peut-être pas la notion mais le POINTEUR** : la bibliothèque de French
est une source de rendements de facteurs gratuite que le dépôt n'utilise pas.

## Les notions ÉCARTÉES, et chacune pour un motif différent

| | ce que la vidéo montre vraiment | motif |
|---|---|---|
| **IG-5** | « comment trois cycles s'accrochent en deux rythmes opposés » — une surface d'énergie | **aucun contenu financier.** La limite du tri par légende, constatée |
| **IG-11** | le point chaud d'un livre d'options delta-couvert à l'échéance | **hors périmètre** : nous ne tenons aucun livre d'options |
| **IG-65** | « une machine qui devine le mot d'après » | vulgarisation d'un LLM, **hors sujet** |
| **IG-56** | « 3 projets quant », et l'écran dit **« read caption »** | la notion est **dans la légende**, que le tri avait déjà lue : regarder la vidéo n'ajoute rien |

**IG-56 est le cas le plus instructif des quatre** : l'auteur a mis le contenu
dans la légende et le dit à l'écran. Pour ce lien, l'étape vidéo était
structurellement sans apport — et on ne pouvait le savoir qu'en regardant.

## IG-7 — DÉJÀ SERVI, et c'est le contrôle C2 qui l'a dit

« Le décalage de 15 jours que le VIX ne voit pas » : le VIX étant une moyenne
de variance à 30 jours, un pic au jour 7 et un pic au jour 22 donnent les
**mêmes** clôtures VIX et VIX3M (5 février 2018, Cboe).

**Le dépôt sert déjà la structure par terme** : `app/services/cboe.py` et
`app/services/vix_structure.py`, mesurés dans `docs/phase0/vix-structure.md`
(R23-1, D53). Sans le contrôle dans le code, cette notion aurait été inscrite
comme « à faire » — c'est exactement l'échec de méthode que les critères
nommaient.

## IG-8 — informative, mais SANS OBJET aujourd'hui

Le portefeuille à variance minimale touche sa **borne à zéro** sur la
technologie : sous contrainte long-only, c'est la CONTRAINTE qui fixe le poids,
pas la donnée.

Or **le dépôt n'optimise rien** : vérifié, aucune optimisation quadratique,
aucun solveur. `backtest_family` dimensionne en `equal` et `inverse_vol`. La
notion est donc juste et **sans objet tant qu'aucun optimiseur n'existe** — à
ressortir le jour où l'on en écrit un, le fonds étant long-only par
construction halal, donc exposé à ce défaut par nature.

## IG-82 et IG-90 — la notion est claire, les DONNÉES sont payantes

IG-82 est « Quant Finance From Scratch, partie 36 » : un carnet d'ordres
**simulé en Python**, pédagogique. IG-90 est un ***footprint*** bid × ask par
niveau de prix sur une bougie d'une minute du Nasdaq 100 (984 / 1 726,
delta +742, volume 2 710).

**Verdict commun, et il tranche P21** : les deux expliquent bien la notion et
**aucun n'ouvre une voie de données**. Un carnet d'ordres réel et un
*footprint* exigent le tick par tick **avec le sens agresseur**, c'est-à-dire
un flux de marché payant. Le lot P21 ne bute donc pas sur la compréhension
mais sur la donnée, et aucune de ces deux vidéos ne la fournit.

## Les cinq liens YouTube

### YT-1 à YT-3 : la liste de fonctions, et nous en servons l'essentiel

Chaîne **officielle Bloomberg**, série *Terminal Essentials*. Codes relevés
dans les sous-titres : `WEI`, `IMAP`, `EQS`, `FA`, `EE`, `RV`, `ANR`, `DSCO`,
`EEO`, `BI`, `DES`, `GP`, `IB`, `BLP`, `WSL`.

Le recoupement avec nos outils est serré — indices mondiaux, carte sectorielle,
*screener*, fondamentaux, estimations, valorisation relative, recommandations
sont tous servis. Ce qui n'a **aucun équivalent** est `BI` (la recherche
propriétaire de Bloomberg), et c'est normal : **le terminal ne cherche pas à
imiter Bloomberg, il mesure ce qu'un professionnel attend.**

### YT-4 : le seul vrai manque, et le code le déclarait DÉJÀ

**Correction à la file** : YT-4 n'est **pas** un tutoriel officiel. C'est une
chaîne tierce, *Campus Macro*. La file l'annonçait parmi « les tutoriels
OFFICIELS ».

La fonction `PORT` fait une **attribution de Brinson-Fachler** : par secteur,
l'effet d'allocation et l'effet de sélection, **y compris les titres NON
détenus**.

Et `app/mcp_tools_data.py:401` écrit déjà : **« Brinson par secteur : non
servi. »** Le terminal sert la contribution à l'écart actif **par LIGNE**, avec
deux liens comparés (Carino et Menchero, dont le choix déplace une ligne d'un
point). **La cause du manque est précise, et elle n'est pas la paresse** :

- les **poids sectoriels** de l'indice existent (`benchmark_composition.py`) ;
- le **rendement de l'indice PAR SECTEUR** n'existe pas — vérifié, aucune
  occurrence. C'est le terme qui manque à Brinson.

Substituer `markets_sector_performance` serait servir un **autre univers** sous
le même nom, ce que le dépôt proscrit depuis l'arbitrage `ECB_MAIN_RATE`.

### YT-12 : aucun apport gratuit

Keynote Anthropic, 62 minutes, 56 017 caractères de sous-titres. Les
intégrations nommées sont **FactSet** et **PitchBook** — des fournisseurs
**payants**. Le dépôt avait déjà retenu `anthropics/financial-services`
(16/20) ; cette vidéo le confirme et **n'ouvre aucune source gratuite**.

## Ce que ce lot aura appris sur la méthode

1. **Les deux portes redoutées n'étaient pas les bonnes.** On craignait le
   refus d'Instagram : zéro refus. On n'avait pas prévu l'absence totale de
   sous-titres, qui condamnait la transcription — et c'est **l'image**, pas le
   texte, qui a sauvé le lot.
2. **Le contrôle dans le code a changé deux verdicts sur dix-sept**, dans les
   deux sens : IG-7 passait pour neuf et était **déjà servi** ; IG-86 passait
   pour un doublon et est un **vrai manque**. Sans C2, le lot se serait trompé
   deux fois, et personne ne l'aurait vu.
3. **Une vidéo peut n'avoir aucun contenu** (IG-5, IG-65) ou le mettre ailleurs
   (IG-56). Trois des dix-sept ne valaient pas l'étape — et cela ne se savait
   qu'après.
