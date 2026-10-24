# Plans de cession 10b5-1 — ce qui est servi, et les deux refus

**Décision du 2026-10-24.** Mesures : `docs/phase0/smart-money-10b5-1.md`.
Sonde rejouable : `scripts/measure_smart_money_10b5_1.py` (sept sous-mesures
positionnelles, dont `attribution` et `verdicts` rejouables **sans réseau**).

Ce document couvre trois feuilles de `docs/arborescence-sources.md` :
**une est livrée, deux sont refusées sur mesure.**

---

## 1. Le mur annoncé n'existe pas : le drapeau est sur le Form 4

Le chantier partait d'un mur réputé infranchissable. Le drapeau 10b5-1 était
tenu pour une propriété des **Form 144** (préavis, servis par
`/ownership-filings`), alors que le signal vit sur les **Form 4** (exécutions,
servies par `/insiders`). Les rapprocher faisait se rencontrer les deux
endpoints les plus lents du dépôt — **10,6 s** et **5,9 s**, soit 16,5 s à
froid contre les 20 s de budget du front — et le dépôt avait **déjà refusé**
une jointure voisine pour ce motif (« l'union doublerait le travail edgartools
sous un plafond déjà consommé à 10 s »).

**La mesure a dissous le mur avant qu'on ait à le franchir.**

Le schéma XML du Form 4 porte, depuis les amendements SEC de décembre 2022,
une case `<aff10b5One>` **au niveau du document**. edgartools la parse déjà
(`edgar/ownership/forms.py::_parse_aff10b5_one`, exposée en
`Ownership.aff10b5_one`). Elle est donc lisible sur l'objet que
`_fetch_smart_money_sync` **construit déjà**.

| | mesuré |
|---|---|
| case renseignée, tous dépôts | **100 %** |
| case renseignée, dépôts à transactions open-market (le périmètre du signal) | **100 %** |
| coût de lecture du drapeau | **< 1 ms cumulé** sur l'ensemble du panel |
| appels réseau supplémentaires | **0** |
| jointure entre les deux endpoints | **aucune** |

Le coût réel du lot est donc nul : `filing.obj()`, dont la médiane est de
~0,31 s et qui domine entièrement le temps de la route, est **déjà payé** par
le signal existant. Le drapeau est un attribut de l'objet rendu.

**Le chiffre de la jointure, pour mémoire** : elle n'a pas été refusée, elle
est devenue **sans objet**. Les 16,5 s qu'elle aurait coûtés n'ont pas à être
arbitrés, parce qu'aucune donnée des Form 144 n'est nécessaire pour servir
cette feuille.

### Pourquoi le champ s'appelle `filing_10b5_1_plan`

La case est au niveau du **dépôt**, pas de la transaction, et un Form 4 porte
souvent plusieurs transactions — mesuré : **environ deux tiers** des dépôts à
transactions open-market en portent plus d'une. La recopier sur chaque ligne
est donc une **attribution**, pas une lecture.

Deux faits mesurés la rendent légitime, et aucun des deux n'était supposé :

- **aucun dépôt du panel ne mélange achats et ventes** (0 sur l'ensemble des
  dépôts à transactions open-market). La case n'a donc jamais à arbitrer entre
  une vente programmée et un achat à l'intérieur du même document ;
- **quand la case est cochée, le code est toujours `S`** — le drapeau ne tombe
  jamais sur un achat, sur aucun dépôt du panel.

Le nom porte quand même le niveau auquel la donnée est connue. C'est la règle
payée par le lot #172 : **un nom servi est une affirmation**. `is_10b5_1_plan`
aurait affirmé une connaissance par transaction qu'on n'a pas ; le champ servi
par `/ownership-filings` porte ce nom-là parce qu'un Form 144 est **un** préavis
— un objet, une ligne.

### `null` n'est pas `false`

Une case absente reste `None`. La ranger en « discrétionnaire » par défaut
dirait « vente libre » sur une absence de donnée. D'où **trois** seaux et non
deux, et un compteur explicite pour le troisième :

```
signal.rule_10b5_1 = {
  shares_disposed_planned / _discretionary / _plan_unknown
  value_disposed_planned  / _discretionary / _plan_unknown   (null si un prix manque)
  n_disposals_planned     / _discretionary / _plan_unknown
}
```

**Les deux premiers seaux ne somment pas au total des ventes** quand il reste
des inconnus. C'est voulu, et c'est `*_plan_unknown` qui rend l'écart lisible
plutôt qu'un total qui mentirait d'un peu.

### Le scan de footnotes est écarté

edgartools sait aussi deviner le plan en cherchant un motif dans les notes de
bas de page (`detect_10b5_1_plan`). Mesuré, il **sous-détecte** : sur chaque
tirage, plusieurs dizaines de dépôts ont la case officielle à `True` et le scan
à `False`, jamais l'inverse. La case officielle prime — et edgartools la fait
primer aussi, dans `TransactionSummary.has_10b5_1_plan`. Comme elle est
renseignée à 100 %, le repli par footnotes n'est **jamais** atteint sur le
panel ; il n'est donc pas utilisé.

---

## 2. Le refus central : le drapeau **ne change pas le verdict**

Le TODO d'`app/services/ownership.py` proposait l'inverse : « exploiter
`is_10b5_1_plan` dans le signal insiders v2 — une vente programmée est
précisément le bruit que l'asymétrie cherche à écarter. »

**Chiffré, c'est non. 8 verdicts sur 16 changent.**

| | A — servi aujourd'hui | B — ventes programmées retirées |
|---|---|---|
| `DISTRIBUTION` | 9 | 3 |
| `NEUTRE` | 7 | 13 |
| verdicts déplacés | — | **8 / 16** |

Six `DISTRIBUTION` deviennent `NEUTRE` : CRWD, PLTR, SNOW, ROKU, NET, META.

### Deux raisons, et la seconde est la plus grave

**(i) Les seuils ne suivraient pas.** `ABNORMAL_SELLING_BPS` (10,0) et
`ABNORMAL_SELLING_MIN_SELLERS` (9) ont été calibrés sur 61 tickers US **dont
les ventes programmées étaient comptées**. Retirer ces ventes du numérateur
sans recalibrer le seuil, c'est déplacer le verdict en silence sous un seuil
qui ne mesure plus la même population. La recalibration est un chantier à part
— il faudrait refaire la distribution en bps sur un univers nettoyé.

**(ii) Ça fabriquerait une absence.** Sur **MSFT, NET et AMZN**, 100 % des
ventes du panel sont programmées. Les retirer de la liste des transactions
fait sortir le signal en `no_market_trades` — soit, littéralement, « aucun
initié n'a échangé sur le marché » — alors que leurs initiés ont vendu
**68,1 M$**, **245,1 M$** et **403,7 M$** sur la fenêtre.

C'est la classe de défaut que ce dépôt passe son temps à fermer : **un vide
fabriqué est pire qu'un verdict discutable**, parce qu'il ne se voit pas.

### Ce qui est servi à la place

La **répartition**, à côté du verdict, auditable par l'appelant. Les deux
comptes sont servis parce qu'ils **ne se déduisent pas l'un de l'autre** :

| | mesuré sur 16 émetteurs, fenêtre 180 j |
|---|---|
| transactions de vente programmées | **1 574 / 1 742 = 90,4 %** |
| **valeur** vendue programmée | **2,32 Md$ / 4,61 Md$ = 50,4 %** |

L'écart entre 90 % et 50 % est le fait intéressant : les grosses cessions sont
discrétionnaires. NVDA sert le cas extrême — **31,2 %** des transactions
programmées pour **1,5 %** de la valeur ; TWLO, **48,5 %** pour **5,7 %**. Un
seul des deux chiffres, servi seul, laisserait conclure de travers.

Et le texte servi le dit : la description MCP avertit explicitement de **ne
pas** lire une part programmée élevée comme un verdict atténué. C'est
exactement ce que le refus laisse à l'appelant.

---

## 3. Refus mesuré — « Achats nets des initiés sur 6 mois »

**Fiche d'origine** : P3, source *Yahoo netSharePurchaseActivity*, justification
*« Synthèse prête à l'emploi, utile hors US. »*

**La justification est fausse, et c'est la quatrième dérive de fiche du
document.**

### Hors US : il n'y a rien

Mesuré sur `yfinance.Ticker(...).insider_purchases`, yfinance 0.2.66 :

| ticker | résultat |
|---|---|
| AIXA.DE, RIO.L, NVO, 6525.T, MC.PA, SAP.DE | `Purchases 0 / 0 transaction`, `Sales <NA>`, `Net 0` |
| VOXR.DE | **lève** `AttributeError: 'NoneType' object has no attribute 'text'` |

**7 sur 7 ne servent rien.** La raison est structurelle et ne se corrigera
pas : Yahoo **dérive** cette synthèse des Form 4 de la SEC. Hors des États-Unis
il n'y a pas de Form 4, donc il n'y a pas de synthèse.

Et les zéros rendus sont des **absences déguisées** — `Trans = 0` et
`Sales = <NA>` à côté d'un `Purchases = 0`. Les servir dirait « aucun initié
n'a acheté » là où la vérité est « on ne sait pas ». C'est la doctrine
`null ≠ 0` du dépôt, et elle suffit à elle seule à refuser.

### Sur US : un doublon, et un doublon qui compte autre chose

`/insiders` sert déjà `net_shares` et `net_value` sur une fenêtre de **180 jours
par défaut**, c'est-à-dire exactement « 6 mois ». Yahoo n'ajoute rien — et
surtout, **il ne compte pas la même chose** :

| EOG, fenêtre 6 mois | Yahoo | `/insiders` (doctrine open-market) |
|---|---|---|
| ventes | 54 204 actions / 4 transactions | 54 204 actions / 4 vendeurs |
| **achats** | **83 987 actions / 36 transactions** | **0** |

Les ventes concordent **à l'action près**. Les achats, non : Yahoo range les
**attributions et les exercices d'options** dans ses « achats », que
l'invariant du signal exclut explicitement (« seuls les trades open-market,
codes P/S »). Servir les deux côte à côte mettrait **deux chiffres
contradictoires d'achats nets d'initiés dans le même onglet**, dont le plus
visible serait le faux.

**Refusé.** Rien à coder : la moitié utile est déjà servie, la moitié annoncée
n'existe pas.

---

## 4. Refus mesuré — « Drapeaux d'anomalie des Form 144, Forms 3 et 5 »

**Fiche d'origine** : P3, source *edgartools*, justification *« Complète les
préavis de vente déjà affichés. »*

Mesuré sur 8 émetteurs, fenêtre **730 jours** (le maximum que l'endpoint
accepte — la fenêtre de 180 j aurait été injuste envers un formulaire annuel) :

| | mesuré |
|---|---|
| Form 4 dans la fenêtre | **1 563** |
| Form 5 | **2** — soit **0,13 %** du flux, et sur **un seul** émetteur (NVDA), **un seul** initié |
| Form 3 | **17**, portant **0** transaction open-market |

**Les trois volets tombent, chacun pour sa raison :**

1. **Form 5 — trop rare pour fonder une feuille.** Deux dépôts sur huit
   émetteurs et deux ans. Un drapeau qui ne se déclenche jamais n'est pas un
   drapeau.
2. **Form 3 — aucune transaction, par construction.** C'est un état de
   détention initial. Son anomalie propre serait le retard de dépôt, qui exige
   la date à laquelle la personne est devenue initiée — **absente du
   document**.
3. **Les champs d'anomalie du schéma ne sont pas exposés.** Cherchés dans
   edgartools 5.49 sur l'arbre complet : `form3HoldingsReported`,
   `form4TransactionsReported`, `notSubjectToSection16`, `deemedExecutionDate`
   et `dateOfOriginalSubmission` rendent **0 occurrence chacun**. Les lire
   imposerait de parser le XML à la main, à côté d'edgartools.

**Et le volet Form 144 est la jointure que le dépôt a déjà refusée.** Le
drapeau « annoncé vs exécuté » demande, lui, de rapprocher réellement les deux
endpoints — c'est le mur du §1, qui existe toujours pour *ce* besoin-là. Il
n'a pas disparu : il s'est seulement révélé inutile pour le 10b5-1.

**Refusé.**

### Ce qui est, lui, à portée — et qui n'a PAS été livré

Le **retard de déclaration du Form 4** est mesurable sans aucun appel de plus :
la date de dépôt et la date de transaction sont déjà dans les objets lus.
Mesuré sur 433 transactions (fenêtre 180 j) : médiane **2 jours calendaires**,
maximum **5**, et **28 transactions (6,5 %)** au-delà de 4 jours. Le délai légal
est de **2 jours ouvrés**, donc le calcul honnête demande des jours **ouvrés**,
pas calendaires.

Il n'est pas livré ici **parce que ce n'est pas la feuille** : elle nomme les
Form 144, 3 et 5, pas le Form 4. Cocher une case avec un contenu qu'elle ne
nomme pas serait la même faute, à l'envers. C'est un candidat pour un lot
suivant.

---

## 5. Trouvé en mesurant : le tri des dépôts n'existait pas

`_fetch_smart_money_sync` appelait `filings.sort_by([("filing_date",
"descending")])` dans un `try/except` muet, avec le commentaire « Tri DESC
explicite ».

Mesuré sur edgartools 5.49 : **`EntityFilings` n'expose aucune méthode de
tri** — `hasattr(filings, "sort_by")` vaut `False`, et aucune méthode du type
ne contient « sort ». **L'appel levait `AttributeError` à chaque requête**, et
l'exception était avalée en `logger.debug`.

Le cap gardait malgré tout les dépôts les plus récents, parce que l'ordre natif
de la sélection est déjà décroissant (vérifié sur CRWD : 138 dépôts, dates
strictement décroissantes). **Par chance, pas par garantie** : si cet ordre
changeait, le cap aurait gardé les dépôts les plus **anciens** — donc une
fenêtre effective fausse et un signal calculé sur les mauvaises transactions —
sans que rien ne le dise.

Corrigé : la liste est triée **par le code**, avant le cap, sur des métadonnées
déjà en main — **zéro appel réseau**. Un test sert la collection dans l'ordre
inverse pour que l'ordre natif ne puisse plus porter la garantie à la place du
tri.

**Le surcoût est mesuré, pas supposé.** Le correctif matérialise la liste
complète là où le code n'en gardait que les 40 premiers. Sur le pire cas du
panel — DDOG, **300 dépôts** sur la fenêtre maximale de 730 j — matérialiser
coûte **0,062 s** et trier **0,00016 s**, soit **0,063 s en tout**, sans aucun
appel réseau. À comparer aux 10,6 s de l'endpoint : c'est 0,6 % du budget.

**La fixture de test entretenait l'illusion** : `_FakeFilings`, dans
`tests/test_edgar.py`, **expose** un `sort_by` que la vraie classe n'a pas. Le
nouveau test utilise une collection qui, comme la vraie, n'en a pas.

---

## 6. Ce qui n'a pas bougé, et pourquoi

- **Le verdict et ses seuils.** Inchangés, cf. §2. Mutation vérifiée : faire
  entrer le drapeau dans l'arbitrage rougit les gardes de verdict.
- **`/ownership-filings`.** Pas touché. Son `_OWNERSHIP_CACHE_VERSION` n'est
  **pas** bumpé : on ne bumpe pas un cache dont le contenu ne change pas.
- **`_SMART_MONEY_CACHE_VERSION` : `v3` → `v4`.** Là, la forme change des deux
  côtés (champ sur chaque transaction, bloc sur le signal). Sans bump, tout
  ticker déjà chaud servirait l'ancienne forme pendant 6 h.
- **Le front.** Pas touché, et vérifié : `src/` ne contient **aucune**
  occurrence de `rule_10b5_1` ni de `filing_10b5_1_plan`, et les nouveaux
  champs sont additifs. Le badge « 10b5-1 » qui existe déjà à l'écran est
  **celui des préavis Form 144** (`PlannedSalesTable.jsx`). Afficher aussi
  celui du Form 4 mettrait **deux badges 10b5-1 sur le même onglet, désignant
  deux événements différents** — c'est une décision de conception, pas un
  branchement, et elle appartient à un lot front.
- **Le compteur d'outils MCP.** Aucun outil ajouté : **80**, relu par
  l'énumération `tools/list` et non de mémoire.

---

## 7. Note de méthode : une fenêtre glissante ne se rejoue pas

Les sous-mesures `form4`, `impact` et `forms35` sélectionnent les dépôts des N
derniers jours. **Les rejouer un autre jour rend d'autres comptes**, et un
tirage peut être dégradé par le débit de la SEC : un second tirage de `form4`,
pris le même jour, a rendu 12 dépôts illisibles, un émetteur à 0 dépôt — et un
seul `filing.obj()` à **40,19 s**, confirmation en direct que *« edgartools
n'est pas bornable de l'extérieur »* n'est pas une précaution de style.

**Les conclusions, elles, sont stables sur les deux tirages** : case renseignée
à 100 % des deux côtés, zéro dépôt à codes mélangés, et la case cochée toujours
sur un code `S`. Ce sont des invariants, pas des comptes — c'est sur eux que le
lot s'appuie.

À noter aussi, vu en passant : edgartools avertit qu'un Form 4 sans document
XML **rendra `DataObjectError` en 6.0** là où il rend `None` aujourd'hui.
Vérifié : les deux chemins tombent sur le même `failed += 1` dans
`_fetch_smart_money_sync`. Rien à corriger.
