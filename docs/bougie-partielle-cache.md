# La bougie partielle vit dans la CLÉ DE CACHE, pas dans une garde absente

**Périmètre livré** : la date de la dernière séance close entre dans le
namespace de cache de la série historique yfinance, au point UNIQUE où cette
série est mise en cache (`YFinanceService.get_history`). Douze sites d'appel
dans huit modules en bénéficient d'un coup, sans que la sémantique d'aucun
change. Aucun outil MCP ajouté, aucun TTL modifié, aucune version de forme
bumpée, aucune route touchée.
**Branche** : `fix/history-cache-key-session`. **Base** : `main` = `d83c28f`.
**Rapport de mesures** : `docs/phase0/bougie-partielle-cache.md` (2026-10-11).
**Sonde** : `scripts/measure_history_cache_session.py`, mode positionnel.
**Tests** : `tests/test_history_cache_session.py`.

> `CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence
> de la décision.

---

## 0. Le défaut n'est pas celui qu'on croyait

Le « 3ᵉ bord de la bougie partielle » a d'abord été lu comme une **garde
absente**. Il ne l'est pas : la garde existe, écrite et bornée. C'est la **clé
de cache qui est incomplète**.

La clé de la série quotidienne valait :

    yfinance:HISTORY_1Y_1D_RAW:RS

**Ni date de séance, ni horloge**, sous `CACHE_TTL["ohlcv_daily"] = 86400`.
Un défaut de cache à 09:31 ET y gèle le prix d'**une minute de séance** et le
sert **1 440 minutes** : toute la séance du jour et la quasi totalité de la
suivante. Les **390 minutes** d'exposition d'une séance US en deviennent
**1 440**.

C'est ce mécanisme, et lui seul, qui explique le cas du 10/10 :
`/portfolio/risk` a servi **37,73 €** pour la clôture AIXA.DE du 2026-10-09 que
la source donne à **36,41 €** (**−3,50 %**), alors que `risk.parse_closes`
**borne déjà**. La bordure n'y pouvait rien : au 10/10 son `cutoff` valait
10-09, donc elle a **gardé** la bougie du 10-09 — qui était la bougie partielle
capturée pendant la séance XETRA du 10-09 et conservée par le cache.

**Une bordure au parse ne protège pas d'une bougie partielle d'HIER. Seule la
clé peut.** C'est la phrase qui résume tout le lot, et elle vaut comme règle :
une garde qui filtre à la lecture ne peut rien contre une donnée fausse que le
cache fait traverser la nuit.

---

## 1. LA DISTINCTION QUI AUTORISE CE LOT — et elle n'était écrite nulle part

**`last_closed_session_date` employée en BORDURE DÉTRUIT DE LA DONNÉE ;
employée en CLÉ DE CACHE elle ne fait que PLANIFIER UN RE-FETCH.**

Mesuré. Une place **non tabulée** dans `_MARKET_CLOSE_LOCAL` (`Asia/Tokyo`,
`Europe/Paris`) retombe sur `now_local.date() - timedelta(days=1)`
(`app/services/risk.py:318`) :

- **en bordure**, ce repli coûterait un jour de retard **permanent** à
  `6525.T`, l'une des six lignes servies de la watchlist. La séance de Tokyo
  serait systématiquement retirée du jour où elle se clôt ;
- **en clé**, le même repli signifie seulement « cette série se
  re-télécharge à minuit local au lieu de 15:00 ». **Aucune donnée perdue.**

C'est pour cette raison que ce lot peut réutiliser une fonction qu'une PR de
bordure ne pourrait pas. Les deux usages portent le même nom et n'ont pas le
même risque : l'un filtre, l'autre planifie.

---

## 2. Le motif existait DÉJÀ QUATRE FOIS, et manquait exactement là

Le dépôt met déjà la séance dans ses clés de cache, **quatre fois**, toutes
écrites avant ce lot :

| clé | où | ce qu'elle protège |
|---|---|---|
| `portfolio:risk:{version}:{cutoff}:{empreinte}` | `risk.py:369-375` | le payload `/portfolio/risk` |
| `ticker:volatility_cones:{version}:{symbole}:{cutoff}` | `risk.py:395-400` | les cônes de volatilité |
| `ticker:volatility:{version}:{symbole}:{cutoff}` | `risk.py:404-417` | `/ticker/{s}/volatility` |
| `valuation:{kind}:{version}:{symbole}:{session}:{signature}` | `valuation.py:228-238` via `current_session()` | `/cost-of-capital` et `/dcf` |

Quatre payloads **dérivés** portent la séance. La **série dont ils dérivent**
ne la portait pas. Le motif manquait exactement là où la bougie partielle
**entre** dans le système : au point unique de mise en cache de la série.

Le dépôt dit déjà, en deux endroits, ce que ce lot applique :

- « L'invalidation est portée par la CLÉ, pas par le TTL — une séance close ou
  une transaction produit une clé neuve ; le TTL ne fait que récupérer la
  mémoire » (`risk.build_cache_key`) ;
- « `auto_adjust` entre dans la clé, jamais dans un paramètre lu après coup :
  deux séries de sens opposé ne peuvent pas partager une entrée »
  (`CLAUDE.md`, section Cache).

La séance est au temps ce qu'`auto_adjust` est au sens : un **discriminant de
contenu**, donc elle appartient à la clé.

---

## 3. CE QUE LA CLÉ FERME, ET CE QU'ELLE NE FERME PAS

Dit avant les chiffres, parce que c'est ce qu'un relecteur doit retenir.

**Elle ne ferme PAS** le fait qu'une bougie partielle soit servie **pendant sa
propre séance**. Une série lue à 11:00 contient la barre de 11:00, et c'est
honnête : la date servie est la bonne.

**Elle ferme** la **contamination inter-séance** : une bougie partielle d'hier
servie aujourd'hui. Mesuré sur 65 couples (profil de lecture, symbole,
sensibilité) :

| grandeur | avant | après |
|---|---|---|
| partielle servie **après la clôture de sa séance** | 1 760 lectures, retard max 1 260 min | **78** lectures, retard max 780 min |
| **contamination inter-séance** | 128 lectures | **0** |

Zéro, partout, sur les onze symboles et les quatre fuseaux servis. C'est
l'invariant, et c'est lui que la preuve par mutation attrape.

**La régression, parce qu'un bilan global la cacherait.** Deux couples sur 65
dégradent sur la première grandeur, tous deux sur `6525.T` (Tokyo) et sur le
seul profil `matin_et_soir` : 0 → 19 lectures. La rotation à 16:00 ET tombe à
05:00 JST, donc la première lecture qui la suit peut tomber à **l'ouverture**
de Tokyo (09:00 JST = 20:00 ET) et y capturer une bougie d'une minute. Avec la
clé constante, la même lecture tombait après la clôture de Tokyo. **Aucun
couple ne dégrade sur la contamination inter-séance.** Le seul remède serait le
fuseau du symbole dans la clé, qui coûte un appel réseau avant le cache :
cf. §5.

---

## 4. LE COÛT RÉSEAU — la mesure qui pouvait tuer ce lot

Simulé sur **28 jours civils** (14/09 → 11/10/2026, 4 semaines pleines lundi →
dimanche) et **cinq profils de lecture injectés**, sur les 11 symboles
réellement servis :

| profil | AVANT | APRÈS | surcoût |
|---|---|---|---|
| `horaire_24_7` | 28 | 29 | **+1** |
| `horaire_eveille` (06:00–22:00 ET) | 28 | 29 | **+1** |
| `ouverture_ouvres` (09:31 ET, jours ouvrés) | 20 | 20 | **0** |
| `matin_et_soir` (09:31 + 20:00 ET) | 28 | 29 | **+1** |
| `apres_cloture` (16:05 ET) | 28 | 28 | **0** |

**Surcoût maximal : +1 fetch par symbole sur 28 jours.** Sur tout le périmètre
servi (11 symboles × 2 formes de namespace) : **+22 fetchs sur 28 jours, soit
+0,8 par jour.**

**Pourquoi c'est aussi peu**, et c'est le cœur de l'arbitrage :
`last_closed_session_date` est une fonction d'**horloge** — ni calendrier de
bourse, ni férié, ni week-end. Elle prend **exactement une valeur nouvelle par
jour civil** (mesuré : 29 valeurs distinctes pour 28 jours), c'est-à-dire la
cadence que le TTL de 86 400 s imposait **déjà**. Le nombre de fetchs ne monte
pas ; **c'est son MOMENT qui change** — d'un instant dépendant du premier
défaut de cache vers un instant aligné sur la clôture.

**Le week-end, et l'intuition est fausse.** On croit que « la clé ne tourne pas
samedi/dimanche puisqu'aucune séance ne se clôt ». **Faux** :

    last_closed_session_date(samedi 2026-10-10, 15:00 ET) = 2026-10-09
    last_closed_session_date(samedi 2026-10-10, 17:00 ET) = 2026-10-10

La clé posée un dimanche porte d'ailleurs une date de **samedi** —
`yfinance:HISTORY_1Y_1D_RAW_SESSION_2026-10-10:RS`, relevée telle quelle. Deux
rotations pour zéro séance close. **Surcoût de week-end : nul**, parce que le
TTL les faisait déjà (8 → 8 fetchs sur les quatre week-ends).

Conséquence assumée et nommée : **la clé porte parfois une date qui n'est pas
une séance.** Ce n'est pas un chiffre faux — c'est un libellé de clé, invisible
d'un consommateur, et la série qu'il protège contient bien la dernière clôture
réelle. Le même comportement vit déjà dans l'`as_of` de `/portfolio/risk`.

---

## 5. Le fuseau par DÉFAUT, justifié par la mesure et non par commodité

`get_history(symbol, period, interval, auto_adjust)` ne reçoit **aucun**
fuseau. Celui de la place vit dans `exchangeTimezoneName`, servi par
`get_info` — donc un **appel réseau**. L'exiger pour bâtir la clé coûterait
**un appel avant même de regarder le cache**, exactement le raccourci que
`valuation.current_session` refuse déjà en prose : « demander son fuseau à la
source pour retrouver New York coûterait un appel avant même de regarder le
cache — et c'est le cache qui doit trancher en premier ».

La clé prend donc `_DEFAULT_TIMEZONE = "America/New_York"`, seuil 16:00. **Ce
que ça coûte est mesuré, place par place**, sur les bornes de séance
réellement observées dans les barres horaires des 5 séances du 05 au
09/10/2026 :

| fuseau | rotation locale | séance observée | la séance tient dans UNE fenêtre de clé |
|---|---|---|---|
| Asia/Tokyo | **05:00 JST** | 09:00 → 15:00 | OUI (4,0 h avant l'ouverture) |
| Europe/Berlin | **22:00 CEST** | 09:00 → 17:00 | OUI (5,0 h après la dernière barre) |
| Europe/London | **21:00 BST** | 08:00 → 16:00 | OUI (5,0 h après) |
| America/New_York | **16:00 EDT** | 09:30 → 15:30 | OUI (0,5 h après) |

**11 symboles sur 11 : la séance locale tient entièrement dans une fenêtre de
clé. 0 sur 11 : la rotation tombe dans une barre de séance observée.** Le
fuseau est faux pour trois lignes sur onze ; l'instant qu'il choisit n'est
mid-séance pour aucune.

---

## 6. Ce qui N'est PAS touché, et pourquoi chaque abstention a une raison

### `_MARKET_CLOSE_LOCAL` n'est PAS élargie

Deux entrées, inchangées : `America/New_York → 16:00` et
`Europe/Berlin → 18:00`. Une place non tabulée retombe sur « hier » — plus
tard, jamais faux. Ce lot n'a pas besoin de plus : employée en clé, la
prudence ne coûte aucune donnée (§1).

**Les deux asymétries de la table sont nommées, pas réparées :**

- **New York est à 16:00 PILE, 0 seconde de marge**, quand Berlin a
  **1 800 secondes** de marge sur une clôture à 17:30. Et le commentaire du
  dépôt (`risk.py:272-276`) mesure lui-même que « le dernier print régulier
  servi par yfinance vaut **16:00:03** sur EOG » — soit **3 secondes APRÈS** le
  seuil.
- Un fuseau **invalide** retombe sur New York (seuil 16:00) alors qu'un fuseau
  **valide mais non tabulé** retombe sur « hier ». **Le nom cassé est donc
  traité MOINS prudemment que le nom correct inconnu.** Constaté, pas corrigé.

### Aucun TTL ne baisse, et le mécanisme l'interdit

Le TTL de 86 400 s n'est **pas** redondant avec la clé : il est ce qui fait
**vivre** l'entrée écrite à l'heure calme (après la clôture) jusqu'à la
rotation suivante. Un TTL plus court la laisserait expirer **en séance** ; la
relecture rechargerait alors la série **sous la même clé** et y figerait la
bougie partielle du jour. **Un TTL court RÉINTRODUIRAIT le défaut que la clé
referme.** Les deux leviers sont complémentaires, pas interchangeables —
et c'est un raisonnement de mécanisme, pas un compteur, parce que le compteur
de fetchs ne distingue pas les TTL sur une grille de lecture journalière.

**Amendé par D54-1 (2026-12-01), sans contredire ce qui précède.** Le TTL
de 86 400 s reste celui de toute série **close** — celle qu'on écrit à l'heure
calme et qui doit vivre jusqu'à la rotation. Une série quotidienne dont la
DERNIÈRE ligne n'est pas une séance close à l'horloge de la clé (clôture en
`NaN`, ou séance datée après celle de la clé, donc encore ouverte) vit
`ohlcv_daily_open`, 600 s. Ce n'est pas le TTL court que ce paragraphe
interdit : celui-là expirait aussi les séries closes et les relisait en
séance ; celui-ci ne touche que les entrées qui portent DÉJÀ une bougie ouverte
ou un trou, et les remplace par plus frais. Mesures :
`docs/phase0/courbe-derniere-seance.md` §6.

Empreinte mesurée : le pic d'entrées simultanées passe de **1 à 2** et jamais
plus (la séance ne prend qu'une valeur nouvelle par jour civil, le TTL vaut
exactement 24 h). Sur les onze symboles servis : **577,8 Kio → 1 155,5 Kio au
pic**, forme brute seule. `CACHE_TTL` n'est touché par aucune ligne.

### AUCUNE version de forme n'est bumpée, et voici la raison écrite

Le dépôt a déjà payé l'inverse (back #158 → #159 : un texte changé sans bump
est resté sept jours en cache). Ici, trois faits se recoupent :

1. **aucun payload ne change de forme** — pas un champ ajouté, pas un champ
   renommé, pas un texte servi modifié ;
2. **l'invalidation est STRUCTURELLE** : toutes les anciennes entrées
   `history_…` deviennent **inatteignables dès le déploiement**, par
   construction, sans attendre aucun TTL. Un bump de version n'aurait rien à
   invalider de plus ;
3. le payload `/watchlist` **n'est de toute façon pas caché** (reconstruit à
   chaque appel) et `shape_version` **n'entre dans aucune clé de cache** côté
   watchlist.

Vérifié sur les payloads en aval qui, eux, **sont** cachés :
`portfolio:risk` (TTL `risk`, 604 800 s) et les deux clés de `ticker:volatility*`
portent **déjà** `cutoff` dans leur clé. Une séance close les invalide seule.
Donc rien à bumper, et un bump de `PORTFOLIO_SHAPE_VERSION` affirmerait
faussement que la forme du payload risque a changé.

Un test pin les quatre constantes à leur valeur actuelle — `PORTFOLIO_SHAPE_VERSION`
`v8`, `TICKER_VOLATILITY_SHAPE_VERSION` `v2`, `SUMMARY_SHAPE_VERSION` `v11`,
`WATCHLIST_SHAPE_VERSION` `v2` — et les deux TTL à 86 400 s, pour qu'un
changement futur passe par cette décision plutôt qu'à côté.

### Les trois `parse_closes` homonymes ne sont PAS fusionnés

`risk.py:446`, `watchlist.py:193` et `portfolio_history.py:178` répondent à
**trois questions différentes**, et leurs types le disent : dict borné, liste
ordonnée, dict indexé par date. Mesuré par introspection de signature : **seul
`risk.parse_closes` porte un paramètre de borne** (`until`). Ce n'est pas le
lot de ce chantier.

### `routes/ticker.py` et `ohlcv_intervals.py` ne sont PAS touchés

`/ticker/ohlcv` ne borne pas **à dessein** : il NOMME la bougie partielle au
lieu de l'exclure (`partial_candles`). Ce lot ne change ni cette intention ni
ce code.

**Trouvé en chemin, et NON corrigé** : `partial_candles(rows, "1d",
window_start=…)` **lève** `ValueError: intervalle sans seau : 1d`, et la
branche `1day` de `ticker.py:405` ne porte aucun bloc `partial_candles` —
seule la branche `1wk`/`1mo` en porte un, où la fonction répond normalement.
La description MCP promet pourtant que le bloc nomme la bougie. **C'est un lot
à part.**

### Aucun outil MCP, aucun compteur

Ce lot n'ajoute aucun outil. État : `mcp_tools_ticker` **38**,
`mcp_tools_data` **41**, global **80**. Un test de ce lot le vérifie par
`list_tools()` — et en appelant **les deux** fonctions d'enregistrement du
module `data`, sans quoi il serait vert avec sept outils manquants.

---

## 7. Aucun chiffre n'est SERVI par ce lot

Aucune note de payload, aucun docstring de route, aucune description MCP ne
gagne de chiffre. La seule prose ajoutée vit dans un **docstring de service**
(`history_namespace`) et dans ces deux documents — tous trois non servis par
l'API. Il n'y a donc aucun chiffre servi dont la mesure devrait être
confrontée à `app.openapi()` ou à `list_tools()`, et le contrôle de forme de
`tests/test_dcf.py::test_every_working_capital_figure_SERVED_has_its_MEASUREMENT`
n'a rien à attraper ici.

C'était l'option la plus simple, et le dépôt la préfère : **ne servir aucun
chiffre**.

---

## 8. L'exemplaire de la mesure

Tous les nombres de ce document sont rejouables :

    python -m scripts.measure_history_cache_session all --out <f> --series <f>

La sonde est **positionnelle** (`mesure` est un argument positionnel, pas un
drapeau) : c'est la convention des deux plus gros `measure_*` du dépôt,
`measure_cvm_bresil.py` et `measure_devise_dcf.py`, et « pas de septième
convention » prime. Avec `--series` sur un JSON déjà constitué, elle n'émet
**aucun appel réseau**.

Détail complet, tableau par tableau : `docs/phase0/bougie-partielle-cache.md`.
