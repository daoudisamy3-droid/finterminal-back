# R115 / S3-1 — décomposer le P&L du fonds fictif en effet PRIX et effet CHANGE

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
la décision.

**Critères écrits AVANT toute lecture.** Le premier commit de la branche
`lot/r115-pnl-decomposition` les fige ; ce qui suit la section « Résultat » est
écrit après, et tout écart entre ce qui était annoncé et ce qui a été fait est
déclaré là plutôt que corrigé ici.

## Ce que le lot demande

La variation de valeur d'une ligne entre deux séances se décompose en un effet
de **prix** et un effet de **change**, dont la somme doit refermer la variation
totale. `residual` est servi **comme un champ** et doit être **nul par
construction** sur ce livre, qui ne détient que des actions au comptant : un
résidu non nul est un défaut de code ou de données, pas une subtilité de
marché.

## LE PIÈGE EST DANS LA SPÉCIFICATION, ET IL EST RELEVÉ AVANT DE CODER

S3 écrit la décomposition ainsi :

```
effet_prix   = q × (P(t) − P(t−1)) / X(t−1)
effet_change = q × P(t) × (1/X(t) − 1/X(t−1))
```

Cette écriture suppose `X` = **unités de devise étrangère par euro** (1,08 USD
pour un euro). **Le dépôt stocke l'inverse.** Mesuré dans le code, sans aucune
lecture réseau — `app/services/fund_book.py:701` :

```python
value_eur = float(quantity) * close * fx_rate
```

`fund_valuation.fx_rate_to_eur` **multiplie** : c'est un nombre d'euros par
unité de devise (0,92 € pour un dollar). Appliquer la formule de S3 à la lettre
sur la colonne stockée **inverserait le signe de l'effet de change sur toute
ligne non-euro**, et refermerait quand même la variation totale à peu près —
donc le défaut passerait les contrôles les plus évidents.

La décomposition retenue, en notant `R = fx_rate_to_eur` :

```
V(t)          = q × P(t) × R(t)
effet_prix    = q × (P(t) − P(t−1)) × R(t−1)
effet_change  = q × P(t)   × (R(t)   − R(t−1))
résidu        = ΔV − effet_prix − effet_change
```

La somme vaut `q × [P(t)·R(t) − P(t−1)·R(t−1)]`, c'est-à-dire `ΔV`
**exactement** : le résidu est nul par construction, et non par chance
numérique.

**L'asymétrie est un CHOIX, pas un oubli.** L'effet prix est pris à l'ancien
change, l'effet change au nouveau prix. L'autre répartition — prix au nouveau
change, change à l'ancien prix — referme tout aussi exactement, et place le
terme croisé `q × ΔP × ΔR` dans l'autre effet. S3 tranche, et c'est sa
répartition qui est implémentée. Le terme croisé est **servi** (`cross_term`)
pour que l'arbitrage soit lisible plutôt qu'enfoui.

## Critères, et ce qui compte comme échec

- **C1 — l'identité referme sur des données RÉELLES.** Sur chaque couple de
  séances consécutives du panel, `|résidu| ≤ 1e-9 €`. Au-dessus, le lot
  échoue : ce n'est pas une tolérance de marché mais une tolérance de flottant.
- **C2 — un résidu non nul est DÉTECTÉ.** Trois erreurs plantées doivent sortir
  en résidu non nul : le change inversé (`1/R` au lieu de `R`), le terme croisé
  attribué deux fois, et un prix reporté de la veille. Une décomposition qui
  referme quoi qu'on lui donne ne contrôle rien.
- **C3 — les trois cas limites de S3 sont traités, sur des dates RÉELLES.**
  Place fermée (`P(t) = P(t−1)`, effet prix nul, effet change possible),
  division d'actions (quantité et prix ajustés **avant** calcul, effet nul), et
  ligne achetée à la clôture de `t`, qui ne contribue **qu'à partir de** `t+1`.
- **C4 — aucune source neuve, aucune table neuve.** La décomposition doit se
  calculer depuis les seules colonnes que `fund_valuation` porte déjà
  (`close_native`, `fx_rate_to_eur`, la quantité de la position). Si elle exige
  une colonne ou un appel de plus, le lot est mal découpé et on le dit.

## Ce que ce lot ne fait PAS

- **Aucun verdict.** La décomposition dit d'où vient la variation, jamais si
  elle est bonne.
- **Aucun prix reporté.** Une séance sans clôture reste une séance sans
  décomposition, comme `fund_valuation` lui-même refuse de reporter.
- **`null` n'est pas `0`.** Un effet non calculable est `null` ; un effet
  réellement nul est `0`. Une place fermée produit un effet prix **nul**, pas
  absent — c'est une mesure.
- **Pas de dépendance à R114 ni à P11.** Ni le capital contesté, ni la charte
  n'entrent dans une identité arithmétique.

## Deux faits établis AVANT de mesurer

1. **Le livre du fonds est VIDE** (0 proposition, 0 ligne, 0 valorisation),
   relevé en production le 2026-12-21 pendant R116. Il n'existe donc **aucune
   ligne `fund_valuation` réelle** à décomposer, et le panel sera construit : de
   **vraies** clôtures et de **vrais** taux de change, sur de **vraies**
   séances, avec une quantité fictive. La quantité est le seul terme inventé, et
   elle se simplifie dans le résidu — c'est pourquoi le panel reste une mesure.
2. **`fx_rate_to_eur` multiplie**, mesuré dans le code (ci-dessus). Ce fait est
   posé ici avant la première lecture parce qu'il décide du signe.

## Résultat

**Lu le 2026-12-21. C1 passe, C3 ÉCHOUE — et son échec est le plus instructif
des deux.**

### C1 — l'identité referme sur du réel

| symbole | séances décomposées | referme | résidu max |
|---|---:|:---:|---:|
| `AIXA.DE` (EUR) | 44 | oui | **0,00** |
| `EOG` (USD) | 44 | oui | 1,26e-12 |
| `RIO` (USD) | 44 | oui | 8,67e-13 |
| `NVDA` (USD) | 44 | oui | **3,03e-12** |
| **total** | **176** | **oui** | **3,03e-12** |

Pour une tolérance de **1e-9 €**, soit trois cents fois le pire résidu observé.
Le résidu ne vaut pas zéro par chance numérique : l'identité est algébrique,
et ce qui reste est l'arrondi du flottant, rien d'autre.

**L'effet de change de la ligne en euros est EXACTEMENT 0,00 €**, pas « proche
de zéro ». C'est le contrôle qui prouve que l'effet de change ne capte que le
change : si la répartition fuyait, une ligne dont le taux vaut 1,0 aux deux
séances en porterait la trace.

### C1 a d'abord ÉCHOUÉ, et le seuil n'a pas bougé

Première lecture : **92 séances sur les 100 exigées**. Le réflexe aurait été de
ramener le seuil à 90, puisque tout refermait déjà. Il n'a pas bougé, et la
cause a été cherchée.

Elle n'était pas celle qu'on croyait. **La BCE sert 7 jours en 23 s et expire
au-delà de 60** (timeout client 30 s), avec des HTTP 504 ; le découpage en
fenêtres de dix jours a donc été ajouté. Mais le découpage n'a pas suffi : les
lignes en dollars s'arrêtaient au **18/11**, un mois avant la dernière séance,
ce qui ressemblait trait pour trait à une **source périmée**.

Interrogée seule, la BCE sert pourtant le **2026-12-18 à 1,0704** et **22 taux**
sur la fenêtre qui manquait. La source n'est pas périmée : elle est capricieuse
ce jour-là. Avec quatre essais par fenêtre, le panel est passé à **176
séances** et C1 est satisfait **tel qu'écrit**.

Les fenêtres perdues sont **servies** dans le gel (`fx_windows_lost`) plutôt
que tues : `2026-09-14` a résisté aux quatre essais, `2026-10-28` et
`2026-12-11` ont cédé au second. Un trou de change tu ressemble à un jour férié
TARGET, et le fixing n'existant réellement pas certains jours, rien ne les
distinguerait.

**Le job, lui, ne rencontre jamais ce mur** : `_fx_to_eur` demande **un seul
jour**. C'est la sonde, qui demande une fenêtre, qui l'a trouvé — et c'est ce
qui a mené aux deux dettes ci-dessous.

### C3 — le cas « place fermée » N'EXISTE PAS sur ce chemin

**Zéro couple de clôtures identiques consécutives sur 1 007 séances réelles**,
quatre cotations, un an. Le critère est donc **en échec tel qu'écrit**, et c'est
une mesure et non un raté.

La raison est structurelle, et elle corrige la façon dont S3 pose le problème :
**une place fermée ne produit pas un prix figé, elle produit un TROU.** yfinance
n'émet pas de barre pour une séance non cotée, et `fund_valuation` refuse de
reporter la veille (`no_close`). La séance manque donc, et la décomposition la
compare à la dernière séance **réellement cotée** — ce qu'un test épingle : un
lundi se compare au vendredi, pas à un dimanche qui n'existe pas.

Le cas `P(t) = P(t−1)` reste traité par le module, et c'est voulu : l'effet prix
y vaut **0 et non `null`** (`null ≠ 0` — un prix inchangé est une mesure), et
l'effet de change reste non nul puisque l'euro, lui, cote. Mais il faut dire
franchement ce qu'on sait : **ce cas n'a pas été rencontré en un an de données**,
et le test qui le couvre est construit, pas observé.

### La division d'actions : le prix est déjà ajusté, la QUANTITÉ ne l'est pas

Sonde sur `NVDA` autour de son 10:1 du 2024-06-10, lue avec `auto_adjust=False`
comme le fait le livre :

| séance | clôture servie |
|---|---:|
| 2024-06-07 (avant) | 120,888 |
| 2024-06-10 (le jour) | 121,790 |
| 2024-06-11 (après) | 120,910 |

**Aucune marche.** `auto_adjust=False` retire l'ajustement des dividendes, pas
celui des splits : la série est déjà rétro-ajustée. L'« effet nul » que S3
demande pour une division est donc **acquis côté prix, sans rien faire**.

**Et c'est précisément ce qui rend l'autre moitié dangereuse.** La quantité du
livre est figée à l'entrée, dans la base de ce jour-là. `cost_eur` croise cette
quantité avec `entry_price`, figé lui aussi : juste. `value_eur` croise la
**même quantité ancienne** avec une clôture **rétro-ajustée** : fausse du ratio
de division. Le livre fictif n'a **aucune** gestion de split, là où le
portefeuille réel en a une complète. Inscrit en dette plutôt que corrigé ici —
ce n'est pas le périmètre de R115, et le livre étant vide, c'est le bon moment
pour le poser.

### Ce qui est livré

- `app/services/pnl_attribution.py` — logique pure, ni réseau ni base.
- `GET /api/v1/fund/attribution`, via `build_attribution_payload` dans
  `fund_book.py` — l'enveloppe vit là pour la même raison que
  `build_scorecard_payload` : les helpers de typage sont privés à ce module, et
  une couche qui emprunte le privé d'une autre finit par diverger de lui sans
  qu'aucun test ne casse.
- **La convention est SERVIE** (`convention.fx_rate_meaning`), parce que c'est
  elle qui décide du signe : un consommateur qui lirait la formule dans S3 et le
  taux dans la base appliquerait une division à un nombre qui multiplie.
- **Aucune table neuve, aucune source neuve** : C4 tenu. Les trois termes
  étaient déjà dans `fund_valuation`.

Livre vide ⇒ `lines: []` et `max_abs_residual_eur: null`. **Pas `0`** : un zéro
dirait que tout referme là où rien n'a été calculé.

### Rejouer

```bash
python -m scripts.measure_pnl_decomposition --fetch   # ~275 s, la BCE est lente
python -m scripts.measure_pnl_decomposition           # relit le gel
```

Gels : `pnl-decomposition-brut.json`, `pnl-decomposition.json`.

### Une maladresse à mon compte

L'insertion de l'import dans `fund_book.py` a visé une ancre à parenthèse qui
n'existait pas sous cette forme ; le `replace` n'a **rien fait, en silence**,
faute d'assertion sur celui-là — et le défaut n'est sorti qu'à l'exécution, en
`NameError`. C'est le même oubli que le `&&` manquant de R117. Une substitution
sans assertion n'est pas une substitution, c'est un pari. Et dans la foulée,
j'ai réintroduit **50 LF nus** dans un fichier pur CRLF, le piège que la
première section de `CLAUDE.md` décrit — pour la seconde fois de la session,
toujours en joignant un bloc avec `\n`.
