# Lot 25-0 — Phase 0 : un chiffre écrit se retrouve-t-il dans le dossier ?

Lot 25 (texte entier donné par Daoudi sur `#749`, recopié dans
`docs/lots-14-29.md`) : `extract_numbers(text)` au format français,
`flatten(body)`, rapprochement à une demi-unité de la dernière décimale
affichée (×100 pour un pourcentage, k / M / Md), tampon « N chiffres, M
rappelés, K écarts » ; puis le rappel (outil, paramètres) contre le corps
stocké. Découpé le 2026-12-01 : **25-0** (cette mesure), 25-1 (le vérificateur
et le tampon), 25-2 (le rappel). Rien dans `app/` ici.

Rejouer : `python -m scripts.measure_verif_chiffres` (sur le poste : lit
`~/.claude/projects/*/*.jsonl`, aucun réseau, aucune base) →
`docs/phase0/verif-chiffres.json`. **Ce protocole, la sonde et ses tests sont
poussés (premier commit de `lot-25-0-verif-chiffres`) avant la première
lecture du panel.**

## 1. La source nommée par le lot : `extract_numbers.py`

Fiche d'identité (`gh api`, 2026-12-01 vers 00:15 UTC) :
`anthropics/financial-services`, **Apache-2.0**, non archivé, dernier commit
sur `main` le 2026-11-30 17:11 UTC (`18162e3`). Gitingest ciblé
(`*ib-check-deck*`) : 8 fichiers, 8,8 k jetons ; le script existe en deux
copies identiques (`plugins/agent-plugins/pitch-agent/…` et
`plugins/vertical-plugins/financial-analysis/…/ib-check-deck/scripts/`).

Ce qu'il fait, lu dans le code :

- il compare les chiffres **d'une présentation entre eux** (même catégorie,
  diapositives différentes, tolérance **5 %**), jamais à une source : ce
  n'est pas le contrôle du lot 25 ;
- son motif lit la virgule comme **séparateur de milliers**
  (`[\d,]+(?:\.\d+)?`, puis `re.sub(r'[,\s]', '', …)`) : « 1,5 % » y vaut
  **15**, « 4,7 Md€ » y vaut 47 milliards ;
- il ne connaît ni l'espace insécable, ni `Md`, ni `pb`, ni le signe `−`
  (U+2212), et une valeur illisible devient `0.0` — un défaut fabriqué ;
- il saute les nombres à un chiffre sans unité et les années 1900-2099 sans
  unité : deux exclusions implicites, non comptées.

**Rien n'est repris du code.** Seules deux idées le sont, nommées : la liste
des multiplicateurs d'unité, et l'exclusion des années — ici comptée et
servie, pas silencieuse. Pas de dépôt dans `docs/sources/` : aucun passage
n'est transcrit.

## 2. Le panel, fixé par une règle

Les sessions `claude` du poste qui portent au moins un appel FinTerminal
(inventaire du 2026-12-01 : 526 sessions du pilote, 3 075 appels ; 4 sessions
d'analyse dans le dossier personnel, 74 appels ; 2 d'essai, écartées). Pour
chaque texte, la **source** est l'ensemble des corps FinTerminal reçus
**avant** lui dans la même session — exactement ce qu'un dossier 24-1 en
contiendrait.

- **Strate A — « Exemple : » du pilote.** Chaque ligne qui commence par
  `Exemple :` (section `## Pour Daoudi`, règle 8 du pilote : « un cas concret
  et chiffré sur une vraie valeur, lue via le MCP, jamais inventée »), dans un
  texte du modèle ou un fichier qu'il écrit. Dédoublonnée sur le texte. C'est
  la strate où **chaque chiffre est censé venir du MCP**.
- **Strate B — analyses.** Chaque bloc de texte du modèle dans les sessions du
  dossier personnel, après au moins un corps reçu.
- **Strate C — tout texte du pilote.** Chaque bloc de texte du modèle des
  sessions du pilote, après au moins un corps reçu. Comptée pour les
  exclusions seulement (numéros de PR, lots, dates : le bruit qu'un rapport
  portera aussi).

Rien du texte des strates B et C n'est commité : seulement des comptes. Pour la
strate A, les jetons (chiffre, unité, issue) sans phrase autour.

## 3. Les règles mesurées (celles que 25-1 codera)

- **Extraction** (`extract_numbers`) : d'abord on **masque et compte** les
  exclusions — date ISO, date `jj/mm[/aaaa]`, heure, jour + mois en lettres,
  référence (`#123`, `front#12`, `lot 25`, `R18-0`, `24-1b`), ordinal
  (`1ᵉʳ`, `3e`), année seule 1900-2100 sans unité ; puis on lit les nombres :
  signe `−`/`-`/`+`, groupes de trois séparés par espace, espace insécable ou
  fine, virgule décimale ; **le point décimal est lu aussi et compté à part**.
  Unité : `%`, `pb`, `pts`, `x`/`×`, `k`, `M`, `Md`/`Mds`, `millions`,
  `milliards`, `€`, `$`, codes de devise.
- **Aplatissement** (`flatten`) : chaque feuille numérique du corps reçu
  (booléens exclus) ; les chaînes qui sont un nombre sont comptées à part.
- **Rapprochement** : tolérance = ½ × 10^(−décimales affichées) × multiplicateur.
  Variantes, dans l'ordre : `brut` ; `pourcent` (corps × 100, si l'unité est
  `%`) ; `points_de_base` (corps × 10 000, si `pb`) ; `chaine` (une chaîne
  numérique du corps) ; `signe` (même chose en valeur absolue — « une baisse
  de 3 % » pour −3).
- **Témoin** : chaque chiffre est **faussé de ±10 %** puis réarrondi au même
  nombre de décimales (inapplicable s'il redonne la même valeur, compté), et
  rapproché des mêmes corps. Un chiffre faux qui se « rappelle » est une
  fausse preuve. Mesuré par classe de chiffres significatifs (1, 2, 3, ≥ 4).

## 4. Les critères, et ce que chaque issue décide — écrits avant la lecture

- **C1 (porte)** : l'extracteur rend la table de vecteurs de
  `tests/test_measure_verif_chiffres.py` (format français, exclusions). Sans
  elle, aucune mesure n'est lue.
- **C2 — rappel** : dans les strates A et B, au moins **80 %** des chiffres
  non exclus sont rappelés. Passe → la règle du texte suffit telle quelle.
  Échoue → les chiffres non rappelés de A sont relus un par un et rangés par
  cause (calcul, arrondi, unité, source absente du dossier, inventé) ; une
  cause « calcul » majoritaire confirme le « calcul nommé » du texte.
- **C3 — le témoin** : pour une classe de chiffres significatifs, le rappel
  des chiffres faussés reste **≤ 10 %**. Passe → « rappelé » est une preuve
  pour cette classe. Échoue → 25-1 **compte ces chiffres à part** dans le
  tampon (« rappelés sans preuve ») au lieu de les mêler aux rappelés.
- **C4 — exclusions** (descriptif) : la part de chaque catégorie dans la
  strate C fixe la liste d'exclusions de 25-1.

## 5. Résultats — lus le 2026-12-01 vers 00:40 UTC

Panel lu : strate A **447 lignes « Exemple : »** dans 403 sessions, strate B
**835 blocs** dans 4 sessions, strate C **4 212 blocs** dans 524 sessions.

**Un défaut de la sonde, trouvé en relisant A, corrigé avant les chiffres
ci-dessous** : une date suivie d'une virgule (« au 13/11, un État… ») n'était
pas masquée, et « 13 » et « 11 » passaient pour des chiffres non rappelés.
Correction d'extraction (porte C1 : un vecteur ajouté), pas de règle de
rapprochement changée. Avant : A 1 211 chiffres, 66,9 % ; après : 1 139, 68,1 %.

| | A « Exemple : » | B analyses | C tout le pilote |
|---|---|---|---|
| chiffres lus | 1 139 | 1 712 | 5 285 |
| rappelés | **776 (68,1 %)** | **939 (54,8 %)** | 2 678 (50,7 %) |
| dont `brut` / `pourcent` / `signe` / `chaine` | 666 / 55 / 54 / 1 | 836 / 7 / 96 / 0 | 2 247 / 80 / 313 / 38 |
| point décimal lu | 1 | 1 | 15 |

**C1 passe** (34 vecteurs).

**C2 échoue** : 68,1 % en A, 54,8 % en B, sous 80 %. Les chiffres non
rappelés de A ont été relus ligne par ligne sur les **58 premières lignes
fautives** (sur 181 ; ordre = nom du fichier de session, un UUID, donc non
choisi), environ 110 chiffres, rangés à la lecture :

| cause | part | exemples (jetons) |
|---|---|---|
| **hors dossier** : lu dans un fichier du dépôt, un dépôt SEC, ou hypothétique | ~55 % | « 79 463 € » (simulateur), « 737–757 » (communiqué), « confiance 4 / 5 » |
| **calcul** : somme, écart, produit, arrondi « environ » | ~15 % | « 1,14 $ » = 2,11 × 0,54 ; « +1,93 » = écart de deux clôtures ; « 42 % » = 24,9 + 16,8 |
| **échelle ou unité** | ~14 % | « +172 000 » emplois contre un corps en milliers ; « 6 365 milliards » contre des millions ; « +18,8 points » (de pourcentage) |
| **nom ou quantité du texte** | ~9 % | « S&P 500 », « vote 12 à 0 », « 6 h », la borne « 3,75-4 % » |
| **comptage** d'éléments du corps | ~6 % | « 20 articles », « 25 communiqués » |

La strate A n'est donc pas « chaque chiffre vient du MCP » comme la règle 8 du
pilote le dit : **plus de la moitié de ses manques sont des chiffres qui ne
sortent d'aucun corps reçu**. C'est exactement ce que le tampon doit montrer,
pas un défaut de la règle. Le « calcul nommé » du texte est confirmé (~15 %).

**C3 ne passe que pour les chiffres à 4 significatifs ou plus** :

| chiffres significatifs | 1 | 2 | 3 | ≥ 4 |
|---|---|---|---|---|
| A : rappel vrai | 125/165 | 254/348 | 189/295 | 208/331 |
| A : rappel du chiffre **faussé de ±10 %** | **66,0 %** | **45,8 %** | **10,2 %** | 3,6 % |
| B : faussé | 72,1 % | 41,1 % | 13,5 % | 5,3 % |
| C : faussé | 67,2 % | 41,7 % | 11,7 % | 2,6 % |

Un dossier porte des dizaines de milliers de nombres : un chiffre à un ou deux
significatifs y trouve presque toujours un voisin à une demi-unité, **juste ou
faux**. En A, 513 chiffres sur 1 139 (45 %) sont dans ces deux classes. La
classe à trois significatifs échoue de peu (10,2 % pour 10 %), sur les trois
strates.

**C4** (strate C, exclusions masquées) : références 6 340 (numéros de PR, de
lot, de ligne), heures 689, dates `jj/mm` 615, années 243, jours en lettres
114, ordinaux 40, dates ISO 31 — plus que les 5 285 chiffres lus. Le point
décimal ne coûte rien : 17 sur 8 136 chiffres lus.

## 6. Ce que ça décide pour 25-1 et 25-2

Par les règles écrites au §4, avant la lecture :

1. **Le tampon sépare les preuves des coïncidences** (C3) : « N chiffres, M
   rappelés, dont P sans preuve (moins de 4 chiffres significatifs), K
   écarts », avec la liste des K et des P. Un rappel à 1-3 significatifs n'est
   jamais compté comme une preuve.
2. **Le calcul nommé est requis** (C2, cause « calcul ») : un chiffre calculé
   doit figurer dans le dossier comme calcul (termes, opération, résultat),
   sinon il est un écart.
3. **L'extracteur de cette sonde est celui de 25-1**, avec ses exclusions
   comptées (C4) et le vecteur de la virgule après une date.

Nommé, non tranché ici, à mesurer en 25-1 avec cette même sonde avant de
l'adopter : (a) lire « points » comme `%` et rapprocher « milliers / millions /
milliards » d'un corps écrit dans l'unité inférieure — ~14 % des manques, mais
chaque variante ajoutée **augmente** la coïncidence du témoin ; (b) chercher un
chiffre dans le seul corps de l'appel qu'il cite (outil, symbole) plutôt que
dans tout le dossier — la voie pour rendre une preuve aux petits chiffres.

**25-2** (le rappel) n'est pas touché par cette mesure : il compare des corps
(empreinte canonique d'abord), pas des chiffres écrits.

## 7. 25-1 — le vérificateur livré (2026-12-01)

```
python -m scripts.verify_report_figures <rapport.md> --dossier <dossier.json> [--calculs <calculs.json>]
```

Écrit `<rapport>.tampon.md` et `.tampon.json` à côté du rapport. Codes : 0
aucun écart, 1 au moins un, 2 fichier illisible, 3 dossier sans aucun corps.
Extraction, aplatissement et rapprochement sont **importés de la sonde**, aucune
variante ajoutée (ni « points », ni milliers, ni corps cité seul).

Quatre issues : `rappele` (≥ 4 significatifs), `sans_preuve` (moins de 4),
`calcul`, `ecart`. Dans le tampon, les rappelés comprennent les sans-preuve et
les calculs ; N = rappelés + écarts.

**Le calcul nommé** — ce que 24-2 doit demander au rédacteur :

```json
[{"nom": "ecart au plus haut", "operation": "ecart", "termes": [112.58, 77.29], "resultat": 35.29},
 {"nom": "part sous le plus haut", "operation": "quotient",
  "termes": [{"calcul": "ecart au plus haut"}, 112.58], "resultat": 0.3135}]
```

`somme`, `ecart`, `produit`, `quotient`. Chaque terme est au dossier **à
l'identique** (ou reprend un calcul précédent), le résultat déclaré est
recalculé à une demi-unité de sa dernière décimale ; sinon le calcul est refusé,
nommé, et ne couvre rien.

**Défaut de la sonde corrigé** (trouvé en la relisant pour 25-1) : le motif
« référence » mangeait les fourchettes. « 3,75-4 % » masquait « 75-4 » et
rendait **« 3 »** ; « 55-60 $ » disparaissait. Trois vecteurs ajoutés à la porte
C1. Sonde rejouée avant/après sur le même panel : A 1 144 → 1 145 chiffres
(68,1 % → 68,0 %), B 1 712 → 1 714, C inchangée, témoin inchangé (trois
significatifs 10,17 % → 10,14 %) : aucune décision du §6 ne bouge.
`verif-chiffres.json` garde la lecture du §5.

**Essai réel** (session du pilote, 2 appels `ticker_quote`) : 9 chiffres, 8
rappelés dont 2 sans preuve, 1 écart — le chiffre inventé exprès, et lui seul ;
une part calculée en deux pas reconnue.

Limites :

- un **nombre écrit dans un texte** du corps (titre d'actualité, extrait d'un
  dépôt) n'est pas lu : il sort en écart ;
- un **numéro de liste** (« 1. ») est compté comme un chiffre ;
- la borne basse d'une fourchette perd son unité (« 3,75-4 % » : « 3,75 » sans
  `%`), donc pas de variante `pourcent` pour elle ;
- un petit entier est presque toujours au dossier : un calcul sur « 2 » ou
  « 100 » est peu contraint.
