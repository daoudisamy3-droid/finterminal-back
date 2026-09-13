# Annexe — l'arbitrage de la divergence des deux routes de calendrier

**Date des mesures** : 2026-09-14.
**Nature** : lecture seule. Aucune écriture en base, aucun code de production,
aucune PR de code. Tous les appels API sont des `GET` ; les sources émetteur sont
lues en ligne.
**Rapport parent** : `docs/phase0/watchlist-secteurs-calendrier.md`, **partie B**.
Cette annexe exécute la **mesure bloquante** posée au §B4 — « laquelle des deux
dates est la bonne ? » — et rien d'autre.

---

## 0. Résumé exécutif

La mesure bloquante est levée, **et pas dans le sens attendu**.

1. **Sur les quatre titres divergents, l'émetteur n'a rien dit.** `ARDX`, `KEX`,
   `MPWR` et `TMDX` n'ont, au 2026-09-14, publié **aucune** annonce de date pour
   leurs résultats du 3ᵉ trimestre. Les quatre sont à **43-44 jours** de la date
   disputée, quand leur propre délai d'annonce, mesuré sur le trimestre
   précédent, vaut **14 à 30 jours**. Aucune des deux routes ne rapporte donc un
   fait : **les deux estiment**, et la question « laquelle est juste » n'a pas de
   réponse aujourd'hui — non parce qu'elle serait indécidable, mais parce que
   **la vérité n'existe pas encore**.
2. **La mesure a donc été déplacée là où l'émetteur a parlé.** Sur un panel de
   **66 symboles**, trois titres réunissent les deux conditions nécessaires à un
   arbitrage : une date annoncée par l'émetteur, et deux routes qui répondent.
   Résultat : **`/earnings-calendar` (Finnhub) est faux dans les deux cas où les
   routes divergent**, et juste dans le cas où elles s'accordent.
3. **Le désaccord a une direction, et une seule.** Sur les **63 paires
   comparables** du panel, 29 s'accordent et **34 divergent — dont 34/34 avec
   Finnhub en avance. Zéro exception.** Un biais unidirectionnel parfait n'est
   pas une erreur de mesure : c'est une **convention d'estimation**.
4. **La règle à implémenter n'est pas une préférence de source.** Le désaccord
   des deux routes **est** le drapeau « confirmé contre estimé » que le §B3
   déclarait introuvable chez les deux fournisseurs. Les deux routes réunies
   synthétisent l'information qu'aucune ne porte seule.

**Recommandation : OUVRIR la PR calendrier**, avec la règle d'accord/désaccord
décrite au §4.2 — et non avec une source primaire élue.

---

## 1. Sur les quatre titres divergents, l'émetteur n'a rien annoncé

La divergence du §B2 a d'abord été **reconfirmée** le jour même, appel par appel :

| symbole | `/earnings-calendar` | `/earnings-surprises` | écart | horizon |
|---|---|---|---:|---:|
| `ARDX` | 2026-10-28 (mer.) | 2026-10-29 (jeu.) | **+1 j** | 44 j |
| `KEX` | 2026-10-27 (mar.) | 2026-10-29 (jeu.) | **+2 j** | 43 j |
| `MPWR` | 2026-10-28 (mer.) | 2026-10-29 (jeu.) | **+1 j** | 44 j |
| `TMDX` | 2026-10-27 (mar.) | 2026-10-29 (jeu.) | **+2 j** | 43 j |
| `RS` *(témoin)* | 2026-10-21 (mer.) | 2026-10-21 (mer.) | 0 | 37 j |

### Ce que chaque émetteur a réellement publié

Aucun des quatre n'a annoncé sa date du T3. Ce qui est vérifié, c'est **l'absence
de l'annonce** *et* **le délai avec lequel chacun l'émet d'habitude** — sans ce
second chiffre, l'absence ne prouverait rien.

| émetteur | annonce du **trimestre précédent** | date annoncée | **délai** | annonce T3 au 14/09 | annonce T3 attendue vers |
|---|---|---|---:|---|---|
| **Ardelyx** (`ARDX`) | « Ardelyx to Report Second Quarter 2026 Financial Results on August 6, 2026 », **2026-07-23** | 2026-08-06 | **14 j** | **absente** | ~2026-10-14 |
| **Kirby** (`KEX`) | « Kirby Corporation Announces Date for 2026 Second Quarter Earnings Release and Earnings Webcast », **2026-06-29** | 2026-07-29 | **30 j** | **absente** | ~2026-09-27 |
| **Monolithic Power** (`MPWR`) | « Monolithic Power Systems to Report First Quarter 2026 Results on April 30, 2026 », **2026-04-15** | 2026-04-30 | **15 j** | **absente** | ~2026-10-13 |
| **TransMedics** (`TMDX`) | « TransMedics to Report Second Quarter 2026 Financial Results on August 4, 2026 », **2026-07-21** | 2026-08-04 | **14 j** | **absente** | ~2026-10-13 |

**Réserve sur `MPWR`** : la page agrégatrice rend deux titres voisins
(annonce du T1 et annonce du T2) et leur attribue la même date de publication.
Le couple retenu ici est le **T1**, non ambigu : publié le 2026-04-15 pour une
publication le 2026-04-30. Le délai de 15 jours est donc le seul des quatre à
reposer sur un trimestre plus ancien — il ne change aucune conclusion, l'ordre de
grandeur étant le même.

**Contrôle croisé par les communiqués récents.** Les fils d'actualité des quatre
émetteurs ont été relus jusqu'au 2026-09-14. Les derniers communiqués émis sont
`ARDX` 2026-09-01 (participation à des conférences investisseurs), `MPWR`
2026-09-10 (dividende du 3ᵉ trimestre), `TMDX` 2026-09-10 (nomination du
directeur financier). Aucun ne porte de date de résultats. `KEX` n'a émis aucun
communiqué depuis ses résultats du T2.

### Ce que cela règle

Les quatre titres sont à **43-44 jours** de la date disputée, soit **entre 1,4 et
3,1 fois** leur propre délai d'annonce. Chacune des deux routes sert donc, pour
chacun des quatre, une **projection** — et la contradiction mesurée au §B2
oppose deux estimateurs, pas deux observateurs.

> C'est la réponse littérale à la question posée : **aucune des deux dates n'est
> « celle de l'émetteur »**, parce que l'émetteur n'en a encore nommé aucune.

---

## 2. Arbitrer là où l'émetteur a parlé

Une mesure qui s'arrête à « on ne peut pas savoir » n'aide personne. Le panel a
donc été élargi à **66 symboles** couvrant tous les horizons de 2 à 85 jours,
pour isoler les titres réunissant les deux conditions d'un arbitrage : **une date
annoncée par l'émetteur**, et **deux routes qui répondent**.

Trois cas les réunissent. Les voici, avec leur preuve.

| titre | **date annoncée par l'émetteur** | preuve | `/earnings-calendar` | `/earnings-surprises` | verdict |
|---|---|---|---|---|---|
| **`MU`** (Micron) | **2026-09-30** (mer.) | « Micron Technology to Report Fiscal Fourth Quarter Results on September 30, 2026 », communiqué du **2026-08-26** : *« Wednesday, September 30, 2026, at 2:30 p.m. Mountain time »* | 2026-09-30 ✅ | 2026-09-30 ✅ | **accord = juste** |
| **`NKE`** (Nike) | **2026-10-01** (jeu.) | « NIKE, Inc. Announces First Quarter Fiscal 2027 Earnings and Conference Call », communiqué du **2026-08-28** : *« will release its first quarter fiscal 2027 financial results on Thursday, October 1, 2026 »* | 2026-09-28 ❌ **−3 j** | 2026-10-01 ✅ (`fmp`) | **surprises juste** |
| **`CAG`** (Conagra) | **2026-09-30** (mer.) | page investisseurs de l'émetteur, rubrique *Earnings Announcements* : « Conagra Brands to Release Fiscal 2027 First Quarter Earnings on September 30, 2026 », daté du **2026-08-31** | 2026-09-29 ❌ **−1 j** | 2026-09-30 ✅ (`yfinance`) | **surprises juste** |

Trois remarques sur ce tableau, qui décident de ce qu'on peut en tirer :

1. **Les deux arbitrages tombent du même côté**, et `/earnings-calendar` se
   trompe **en avance** dans les deux cas — exactement le sens de l'écart observé
   sur les quatre titres de la watchlist.
2. **Ils couvrent les deux formes d'enveloppe** de la route gagnante : `fmp` pour
   `NKE`, `yfinance` pour `CAG`. Ce n'est donc pas un fournisseur particulier qui
   gagne, c'est **la route**.
3. **`CAG` est le cas le plus utile des trois**, parce que son écart vaut
   **exactement 1 jour** — la forme que prend **27 des 34 désaccords** du panel
   (§3). L'arbitrage ne porte pas sur une anomalie exotique : il porte sur le
   motif majoritaire.

**Ce que ce tableau ne prouve pas, et qu'il ne faut pas lui faire dire.** Deux
arbitrages, c'est `n = 2`. La **direction** de l'erreur est établie ; sa
**fréquence** ne l'est pas. On ne peut pas en conclure « la date
`/earnings-surprises` est la bonne » ; on peut en conclure « la date
`/earnings-calendar`, servie seule en cas de désaccord, a été fausse chaque fois
qu'on a pu le vérifier ».

---

## 3. Le panel de 66 symboles : le désaccord a une direction, et une seule

Les deux routes ont été interrogées sur 66 symboles, en parallèle, sur l'API de
production. Trois n'ont pas produit de paire comparable (`TTAN`, `WBA`, `SCHN`).
Restent **63 paires**.

| | valeur |
|---|---:|
| symboles interrogés | 66 |
| paires comparables | **63** |
| accord exact | **29** (46,0 %) |
| désaccord | **34** (54,0 %) |
| — dont **Finnhub plus tôt** | **34 / 34** |
| — dont Finnhub plus tard | **0 / 34** |

**Distribution des écarts** (jours, `surprises` − `calendar`) :

| écart | 0 | +1 | +2 | +3 | +7 | +8 | +18 |
|---|---:|---:|---:|---:|---:|---:|---:|
| titres | 29 | **27** | 3 | 1 | 1 | 1 | 1 |

**Taux d'accord par horizon** :

| horizon | paires | accord | |
|---|---:|---:|---:|
| ≤ 15 j | 18 | 13 | **72,2 %** |
| 16-30 j | 15 | 12 | **80,0 %** |
| **31-60 j** | **24** | **2** | **8,3 %** |
| > 60 j | 6 | 2 | 33,3 % |

### Ce que ces chiffres disent, et ce qu'ils ne disent pas

**Ce qu'ils disent.** Un fournisseur qui *observerait* une date se tromperait
dans les deux sens : parfois en avance, parfois en retard. **34 désaccords sur
34 dans le même sens** ne décrit pas une mesure bruitée, mais **deux conventions
d'arrondi différentes appliquées à un événement non encore fixé**. Et la bande
**31-60 jours** — où l'accord tombe à **8,3 %** — est précisément celle où
logent les quatre titres de la watchlist (43-44 j). Leur divergence n'a rien de
particulier : **elle est le régime normal à cet horizon.**

**Ce qu'ils ne disent pas.** L'horizon **n'explique pas tout**, et il ne faut pas
lui faire porter une règle qu'il ne tient pas. Huit désaccords subsistent à
30 jours ou moins : `FDX` (+1 j à T−2), `AIR` (+1 j à T−7), `NKE` (+3 j à T−14),
`CCL` (+7 j à T−14), `CAG` (+1 j à T−15), `HELE` et `NEOG` (+1 j à T−23), `UNH`
(+18 j à T−25). L'approche de la date **ne fait donc pas converger les routes
mécaniquement**. Vérification directe sur `AIR` : la page investisseurs d'AAR
Corp. ne listait, au 2026-09-14, **aucun événement de résultats du T1 FY2027**,
alors que la date disputée est à sept jours. C'est cohérent avec la lecture
retenue — **ce n'est pas le temps qui fait converger les routes, c'est
l'annonce** — mais cela reste, sur ce point, une cohérence, pas une preuve.

### Une correction à porter au rapport parent

Le §B1 décrit la source de `/earnings-surprises` comme « yfinance (FMP parfois) ».
**La mesure sur 63 paires ne soutient pas ce « parfois »** :

| source de `/earnings-surprises` | paires | désaccords |
|---|---:|---:|
| `yfinance` | 40 (63,5 %) | 16 (40,0 %) |
| `fmp` | **23 (36,5 %)** | **18 (78,3 %)** |

`fmp` répond **plus d'une fois sur trois**. Les deux vocabulaires de clé de date
— `Earnings Date` chez yfinance, `date` chez FMP — sont donc à **parité
d'usage**, et non dans un rapport principal/exception. Le filtre qui n'en
connaîtrait qu'un perdrait un tiers des titres, pas une poignée : c'est la même
faute que celle déjà consignée au §B2, mais d'une ampleur plus grande que ce que
le rapport parent laissait croire.

Le taux de désaccord plus élevé de `fmp` (78,3 % contre 40,0 %) est **confondu
avec l'horizon** — `fmp` sert surtout les méga-capitalisations, toutes situées
dans la bande 31-60 j. Il est consigné, il n'est pas interprété.

---

## 4. Les trois réponses demandées

### 4.1 Une route est-elle systématiquement juste ?

**Non, et la justesse ne dépend ni du titre ni de la place de cotation. Elle
dépend de l'existence d'une date confirmée.** Les trois hypothèses proposées,
tranchées une par une :

- **Le titre ?** Non. Les quatre titres divergents appartiennent à quatre
  secteurs et quatre profils de capitalisation différents, et le même écart de
  +1 jour frappe indifféremment `AAPL`, `MSFT`, `ARDX` et `MA`. Aucune partition
  par émetteur ne sépare les accords des désaccords.
- **La place ?** **La question ne se pose pas sur la divergence.** Un désaccord
  exige que les deux routes répondent ; or `/earnings-calendar` ne répond jamais
  hors États-Unis (§B2 : 0/5). Les 63 paires comparables sont donc **toutes**
  américaines. La place de cotation décide de la **couverture** — c'est le
  constat du §B2, inchangé — elle ne décide de rien sur la **justesse**.
- **Confirmé contre estimé ?** **Oui, et c'est le seul des trois axes que la
  mesure soutient.** Là où l'émetteur a parlé, les routes tombent juste ou
  l'écart s'arbitre en défaveur de Finnhub ; là où il n'a rien dit, elles
  divergent dans 91,7 % des cas de la bande 31-60 j.

Sur les deux seuls cas arbitrables, `/earnings-surprises` gagne **2 sur 2**, sur
ses deux formes d'enveloppe. Sur les 34 désaccords du panel, `/earnings-calendar`
n'a **jamais** été en retard. Ce qui est donc établi :

- **servir la date `/earnings-calendar` seule en cas de désaccord est fondé à
  être interdit** — elle a été fausse à chaque vérification possible ;
- **« servir la date `/earnings-surprises` » n'est pas encore fondé** — `n = 2`
  soutient une direction, pas une règle de production.

### 4.2 La règle à implémenter : un statut, pas une source élue

Puisque aucune source ne gagne, la règle ne porte pas sur *quelle date choisir*
mais sur *ce que le désaccord signifie*. Et il signifie quelque chose de
précisément utile.

> **Le désaccord des deux routes est le drapeau « confirmé contre estimé » que le
> §B3 déclarait absent des deux fournisseurs.**

Le §B3 avait relevé que ni la ligne Finnhub normalisée ni la ligne yfinance ne
portent de marqueur de confirmation, et rangé le sujet en attente. Les deux
routes **réunies** produisent ce marqueur, sans champ nouveau, sans appel
supplémentaire, sans clé Finnhub à obtenir :

| état mesuré | statut servi | ce que le panneau affiche |
|---|---|---|
| les deux routes répondent, **même date** | `confirmed` | la date, et le nom des deux sources |
| les deux routes répondent, **dates différentes** | `estimated` | **les deux dates avec leurs sources**, ou la **semaine** qui les contient — jamais un arbitrage muet |
| **une seule** route répond | `single_source` | la date, sa source, et le fait qu'elle n'est pas recoupée |
| **aucune** ne répond | vocabulaire de la PR 2 | `not_published` / `insufficient_history` / `source_unavailable` |

**Trois réserves à écrire dans le payload, faute de quoi la règle ment à son
tour :**

1. **`confirmed` est un proxy, pas une confirmation.** L'accord des deux routes
   n'a été vérifié contre l'émetteur que sur **un** titre (`MU`). Le statut doit
   se nommer pour ce qu'il est — *deux sources indépendantes concordent* — et non
   prétendre que l'émetteur a parlé. Le dépôt a déjà cette discipline : dire le
   dénominateur (`basis` de `compute_currency_exposure`) plutôt que laisser
   supposer.
2. **`estimated` ne doit pas être présenté comme un défaut de la donnée.** À
   43 jours, l'absence de date ferme **est l'état normal du monde**, pas une
   panne du fournisseur. Le panneau dit « pas encore annoncé, fenêtre probable du
   27 au 29 octobre », ce qui est vrai, vérifiable, et suffisant pour organiser
   une semaine.
3. **Si un jour une seule date doit être affichée sur un désaccord** — contrainte
   d'écran, pas besoin métier — ce doit être **la plus tardive**. Finnhub est en
   avance sur 34 désaccords sur 34 et faux dans les deux cas arbitrés ; une date
   trop précoce fait manquer la publication, une date trop tardive fait
   simplement attendre.

### 4.3 Est-ce servable du tout ?

**Oui.** Deux dates qui divergent sont servables dès lors qu'on sert **ce que la
divergence veut dire** au lieu de la masquer. Ce que le §B2 interdisait — « un
calendrier qui choisit silencieusement entre deux dates contradictoires » — reste
interdit ; ce qui est proposé ici ne choisit pas, il **qualifie**.

Le coût est **nul** par rapport au périmètre déjà retenu au §B4 : les deux appels
y étaient déjà prévus (« les deux dates sont servies, avec leurs sources »). La
seule chose que cette annexe ajoute au périmètre est **le calcul d'un statut à
partir de deux dates déjà en main** — une comparaison d'égalité.

---

## 5. Recommandation

**OUVRIR la PR calendrier**, telle que décrite au §B4 du rapport parent, avec
**trois amendements** :

1. **Le champ `confirmation` remplace la « quatrième valeur d'`unavailable_reason`
   pour la contradiction »** envisagée au §B4. Le désaccord n'est pas une
   indisponibilité : c'est un état renseigné de la donnée. Le mélanger aux
   raisons d'absence ferait porter à un champ « pourquoi je n'ai rien » une
   information « voici ce que j'ai, et à quel titre ».
2. **Le §B3 se débloque partiellement.** « Confirmé contre estimé » y attendait
   la vérification de la source amont Finnhub, impossible faute de clé. Cette
   dépendance tombe : le statut se dérive des deux réponses, sans rien demander
   à personne. Ce qui reste en attente, c'est le drapeau de confirmation
   **natif** — utile un jour, plus nécessaire pour ouvrir.
3. **Le normalizer doit traiter `fmp` et `yfinance` à parité** sur
   `/earnings-surprises` — 36,5 % contre 63,5 %, et non « parfois » (§3).

**Ce qui reste hors périmètre**, inchangé : le champ `hour` de Finnhub, la
déclinaison portefeuille, l'outil MCP.

**Ce qui devra être remesuré, et quand.** Les quatre titres sortiront de la bande
d'estimation entre le **27 septembre** (`KEX`, délai de 30 j) et le **14 octobre**
(`ARDX`, 14 j). Rejouer alors les deux routes sur les quatre titres coûte quatre
appels et transforme `n = 2` en `n = 6`. C'est le seul moyen de savoir si
`/earnings-surprises` gagne vraiment, ou si elle a eu de la chance deux fois — et
la règle du §4.2 est justement construite pour **ne pas dépendre de cette
réponse**.

---

## 6. Vérifications d'intégrité de cette annexe

- **Aucune écriture.** Les deux routes interrogées sont des `GET` ; aucune
  requête base, aucun `POST`, `DELETE`, `INSERT`, `UPDATE` ni DDL.
- **Le script de mesure vit hors du dépôt**, dans le répertoire temporaire de la
  session, conformément au §C du rapport parent.
- **La sortie du panel est écrite en entier dans un fichier, puis relue** — les
  63 lignes et les agrégats du §3 sont comptés par le script, pas à l'œil.
- **La clé partagée** a été lue dans le `.env` du front pour interroger l'API de
  production en lecture ; elle n'est ni imprimée, ni recopiée ici. Le nom de
  l'en-tête attendu (`X-FinTerminal-Key`, `config.py:53`) a coûté un 401 avant
  d'être trouvé : consigné, parce qu'une mesure qui échoue en silence sur
  l'authentification rendrait « aucune source ne répond » pour toute la grille.
- **Un arbitrage a été cherché puis abandonné plutôt que forcé.** `FDX` (+1 j à
  T−2) était le cas le plus favorable du panel ; sa date n'a été trouvée que chez
  des agrégateurs financiers, jamais chez l'émetteur. L'inclure aurait consisté à
  arbitrer deux agrégateurs par un troisième — exactement ce que cette mesure
  existe pour éviter. Il est donc exclu, et son exclusion est dite.
- **`CCL` (+7 j à T−14) et `UNH` (+18 j à T−25)** sont les deux plus gros écarts
  à court horizon. Aucune annonce émetteur n'a été trouvée pour l'un ni pour
  l'autre ; ils restent des désaccords non arbitrés, comptés comme tels dans les
  agrégats et rien de plus.
