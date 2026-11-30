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

## 5. Résultats

À remplir après la lecture.
