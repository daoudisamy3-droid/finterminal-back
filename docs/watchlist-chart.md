# La courbe comparative de la watchlist

**Chantier** : PR 3 sur quatre. Périmètre fermé.
**Mesures** : `docs/phase0/watchlist.md` §4, et les relevés datés ci-dessous.
**PR précédentes** : `docs/watchlist.md`, `docs/watchlist-paid-columns.md`.

**Endpoint** : `GET /api/v1/portfolio/watchlist/chart`.

---

## 1. Les cinq décisions, et la mesure de chacune

### 1.1 La courbe du portefeuille n'est PAS sur ce graphe

`/portfolio/history` vaut **71,29 €** au premier point et **295,01 €** au
dernier. L'essentiel de l'écart vient des **versements** : une courbe de valeur
monte quand on verse. Rebasée base 100 à côté de titres, elle afficherait
**+314 %** et serait lue comme une performance de 314 %.

Sa fenêtre ne couvre pas l'année non plus : **137 séances** du 2026-03-03 au
2026-09-11, contre 251 pour `^GSPC`.

La comparaison portefeuille existe déjà et correctement : `/portfolio/benchmark`,
flux pour flux, avec ses `caveats`. Il n'y a pas à la refaire moins bien.

### 1.2 Une seule référence, le S&P 500

**Source** : `^GSPC`, le ticker Yahoo officiel, **lu dans
`YFinanceService.YAHOO_INDICES["SP500"]`** plutôt que recopié — une seconde
écriture de la chaîne ferait tracer un autre indice sous le même libellé le jour
où la table changerait.

**Coût mesuré** : **0,55 s** à froid, 251 séances sur la fenêtre. `auto_adjust`
ne le change pas — un indice ne verse pas de dividende — donc le réglage est
sûr des deux côtés.

**Pas d'ETF supplémentaire.** Le portefeuille a un benchmark, `ISDW.L`, mais il
répond à une autre question. Deux références de natures différentes sur un même
axe ne font pas deux informations, elles en diluent une.

### 1.3 Plafond de 10 séries, troncature jamais muette

À 25 séries le payload dense se sert très bien — **ce n'est pas le réseau qui
cède, c'est la lecture**. Au-delà d'une dizaine de courbes, aucune palette ne
les distingue et la légende déborde le graphe.

`total` (les favoris en base) et `count` (les titres tracés) diffèrent quand la
troncature a joué, exactement comme sur `WATCHLIST_MAX_SYMBOLS`. **L'indice
n'entre dans aucun des deux** : ce n'est pas un favori, et il n'est jamais
tronqué.

### 1.4 Base 100, en devise locale, sans conversion

Mesuré le même jour : `AIXA.DE` **37,54 €**, `CRWD` **206,74 $**, `^GSPC`
**7 656,98 points**. En valeur absolue, les deux premières sont des lignes
plates au bas d'un graphe réglé sur 7 657. **Le rebasage est la condition
d'existence du graphe**, pas une finition.

Il est fait **en devise locale**, et le payload le NOMME :

```json
"rebase": "base_100", "rebase_scope": "native_currency", "fx_converted": false
```

Convertir ajouterait la performance de l'EUR/USD à celle du titre — le même
raisonnement qui a fait retirer la conversion de `/ticker/{s}/volatility`. Deux
courbes de devises différentes comparent donc **deux rendements locaux**, ce qui
est la question posée.

### 1.5 Calendrier UNION, reports nommés

Mesuré sur 26 séries d'un an : **UNION 258 séances, INTERSECTION 246**, soit
**4,7 % de points perdus** — à comparer aux 4,9 % mesurés par
`portfolio_history`. Même phénomène (jours fériés XETRA, NYSE et Euronext non
alignés), même réponse.

Relevé sur le banc à 10 titres : **258 séances** et **65 points reportés** sur
11 séries. Le report est borné par `MAX_CARRY_FORWARD_DAYS` — la constante de
`portfolio_history`, importée et non redéfinie — et chaque date reportée est
**servie** dans `carried_forward_dates`, donc le front la marque sans la
recalculer.

Au-delà de la borne, le point est `null`. Reporter une clôture de trois semaines
produirait une courbe lisse et fausse, ce qui est pire qu'un trou : un trou se
voit.

## 2. La séance de base, et les séries partielles

**La base est la première séance de l'indice** — il couvre la fenêtre entière et
sert de repère commun. Chaque série qui existe à cette date y vaut 100.

Une série qui démarre plus tard — `BHAV`, 103 séances, première cotation le
2026-04-16 — est servie **avec ce qu'elle a** :

- elle garde **sa propre `base_date`** ;
- elle porte **`partial: true`**, qui prévient qu'une comparaison avec elle
  commence plus tard ;
- ses points antérieurs sont `null`, **jamais 0** — une courbe qui démarre plus
  tard ne vaut pas zéro avant.

Les deux alternatives ont été écartées : l'écarter ferait disparaître un favori
du graphe, et la rebaser à la séance de référence où elle n'existe pas
inventerait un point.

Quand l'indice est muet, la base retombe sur la première séance du calendrier —
le graphe reste lisible sans lui.

## 3. Le coût : un appel, pas dix

**Les séries des titres sont exactement celles des six colonnes gratuites** —
même période, même intervalle, même `auto_adjust=False`, donc **même clé de
cache** `yfinance:HISTORY_1Y_1D_RAW:{SYM}`.

Mesuré sur 10 titres déjà chargés par le tableau : **10 hits, 0 miss**. Demander
la série ajustée des dividendes aurait créé **un second jeu de clés** — 0 hits,
10 miss, et le cache passant de 10 à 20 entrées pour la même fenêtre.

C'est la raison technique de garder `auto_adjust=False`. La raison de fond est
qu'un graphe et un tableau qui se regardent doivent montrer **la même série**.

Conséquence assumée et nommée : les courbes sont des **rendements de PRIX**,
hors dividendes, comme les variations du tableau (`price_series`, `returns`).

### Mesures sur la vraie route

| séries | | gratuit | payant | **graphe** | payload du graphe |
|---:|---|---:|---:|---:|---:|
| 3 | à froid | 0,46 s | 1,65 s | **0,21 s** | 12,6 Ko |
| 3 | à chaud | 0,04 s | 0,09 s | **0,15 s** | 12,6 Ko |
| 10 | à froid | 0,63 s | 2,26 s | **0,30 s** | 28,4 Ko |
| 10 | à chaud | 0,15 s | 0,04 s | **0,14 s** | 28,4 Ko |

**Le graphe est l'endpoint le moins cher des trois**, et ce n'est pas un
hasard : il ne paie que l'indice. Le « à froid » du graphe suit l'appel du
tableau dans le même processus, ce qui est la séquence réelle d'un écran — le
tableau s'affiche, le graphe suit.

**Écart avec la Phase 0** : elle annonçait 52,1 Ko pour 25 séries en forme
dense. Mesuré ici, 28,4 Ko pour 11 séries — donc **plus lourd par série**. La
cause est trouvée et corrigée : la Phase 0 mesurait des valeurs arrondies, la
première implémentation servait le flottant entier.

## 4. Les décimales servies — trois, et c'est mesuré

Un flottant sérialisé en entier porte dix-sept chiffres dont quinze ne veulent
rien dire : une clôture yfinance a deux décimales de sens, et le rapport de deux
clôtures n'en crée pas.

Relevé sur les sept séries de fixtures, 258 séances :

| précision | poids | |
|---|---:|---|
| brute | 27,5 Ko | |
| 4 décimales | 16,2 Ko | −41 % |
| **3 décimales** | **15,0 Ko** | **−45 %** |
| 2 décimales | 13,9 Ko | −49 % |

Trois décimales coûtent **45 % de moins** pour un écart maximal de **0,0005
point de base 100** — cinq dix-millièmes de point de pourcentage sur une courbe.

**Ce n'est pas une troncature de mesure**, c'est le refus de servir des chiffres
que l'entrée n'a jamais portés. Et le payload le NOMME (`value_decimals: 3`),
pour qu'un lecteur qui compare deux points sache où s'arrêter.

## 5. La forme du payload

Dense : **les dates une fois**, puis un tableau aligné par série — 2,8 fois plus
léger que la forme naïve, et c'est aussi ce qui rend l'UNION vérifiable, un
`null` dans un tableau aligné étant un trou visible à sa date.

```json
{
  "shape_version": "v1",
  "period": "1y",
  "rebase": "base_100",
  "rebase_scope": "native_currency",
  "fx_converted": false,
  "base_value": 100.0,
  "value_decimals": 3,
  "price_series": "close_split_adjusted_only",
  "returns": "price_return_excluding_dividends",
  "calendar_rule": "union",
  "stale_price_policy": "carry_forward",
  "max_carry_forward_days": 10,
  "max_series": 10,
  "benchmark": {"symbol": "^GSPC", "label": "S&P 500", "kind": "index"},
  "total": 3, "count": 3,
  "from": "2025-09-12", "to": "2026-09-11", "sessions": 251,
  "dates": ["2025-09-12", "…"],
  "series": [
    {
      "symbol": "EOG", "kind": "equity",
      "values": [100.0, 100.412, null, "…"],
      "base_date": "2025-09-12", "partial": false, "sessions": 251,
      "carried_forward_points": 5,
      "carried_forward_dates": ["2025-10-03", "…"],
      "unavailable_reason": null
    }
  ],
  "note": "…"
}
```

**200 avec `series: []`** quand la watchlist est vide — jamais 404. L'indice
reste tracé : un graphe avec la seule référence est lisible, et c'est l'état du
premier jour.

## 6. Ce que le front devra implémenter

1. **Un troisième hook**, sur `/watchlist/chart`. `staleTime` d'**une heure**,
   comme celui des six colonnes gratuites et pour la même raison : ce sont des
   clôtures, cachées 24 h côté back. Surtout pas les 60 s du hook payant.
2. **Ne jamais convertir, ne jamais annoter d'un `€` ou d'un `$`.** Le payload
   dit `fx_converted: false` ; l'axe est en **base 100**, sans unité monétaire.
   Une légende qui écrirait « en euros » mentirait.
3. **Marquer les séries `partial`** dans la légende, avec leur `base_date` : une
   courbe qui démarre en avril ne se compare pas à une courbe qui démarre en
   septembre, et le lecteur doit le voir sans le deviner.
4. **Marquer les points reportés** depuis `carried_forward_dates` — la teinte
   d'avertissement du dépôt, comme `PortfolioValueChart` le fait déjà pour les
   siens. Ne pas les recalculer.
5. **Un `null` casse la courbe**, il ne la ramène pas à zéro. Recharts le fait
   seul avec `connectNulls={false}` ; ne pas le « corriger ».
6. **Afficher la troncature** quand `count < total`, comme le tableau le fait
   déjà.
7. **Dire ce que le graphe ne montre pas** : la courbe du portefeuille n'y est
   pas, et `/portfolio/benchmark` est là pour ça. Une phrase sous le graphe
   évite la question.
8. **Plafonner la sélection à 10** côté écran aussi, pour que l'utilisateur
   choisisse ses courbes plutôt que de subir la troncature.

## 7. Ce que cette PR ne fait pas

- **Aucun outil MCP.** Les deux outils watchlist restent `watchlist` et
  `watchlist_metrics`. Le compteur épinglé reste à **45**, dans ses **quatre**
  fichiers. Faut-il un `watchlist_chart` ? Voir le résumé de la PR : la réponse
  argumentée est **non pour l'instant**, un tableau de 258 × 11 valeurs
  rebasées n'étant pas une donnée qu'un agent lit utilement.
- **Aucune écriture en production.** La fixture `^GSPC` a été prise **à la
  source** par `scripts/extract_watchlist_fixtures`, qui ne touche ni Postgres
  ni un endpoint.
- **Aucun calendrier des publications** — c'était la PR 4. Elle est désormais
  **abandonnée**, avec ses conditions de réouverture : `docs/watchlist-bilan.md`.
