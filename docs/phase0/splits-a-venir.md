# Phase 0 — R57 : les splits à venir, monde

Ligne **R57** de `docs/chantiers.md` (P3, Marchés › IPO & splits, source
annoncée « Yahoo visualization », note de la feuille : « point d'accès interne :
repli silencieux »). Découpée le 2026-11-17 : **R57-0** (cette mesure), R57-1
(route et outil, si la mesure le permet), R57-2 (front).

**Ce protocole est commité et poussé AVANT le script et avant toute lecture.**
Les sections 1 à 4 ne bougent plus après ce commit ; la section 5 reçoit les
résultats.

## 0. D'où part la ligne

- **Le terminal sert les splits PASSÉS d'un titre** (`ticker_dividends_splits`,
  FMP en premier : `date`, `numerator`, `denominator`), jamais un calendrier
  des splits annoncés, tous titres confondus. L'onglet « IPO & splits » du front
  n'affiche que les introductions en bourse (Finnhub).
- **La source annoncée n'est pas documentée** : `query1.finance.yahoo.com/v1/finance/visualization`,
  en `POST`, entité `splits`, derrière le couple cookie + `crumb` de Yahoo —
  le même point d'accès que R26-0, joignable depuis le poste (R26-0 §5.4). Le
  `yfinance` épinglé (0.2.66) n'a pas de lecteur de calendrier : les noms de
  champs viennent des versions amont (`Calendars`) et se vérifient au premier
  appel. **Source non officielle**, prix nommé.
- **« Repli silencieux »** : un point d'accès interne peut changer de forme
  sans prévenir. La mesure le traite en exigeant un témoin extérieur (§3, C3),
  pas en faisant confiance aux lignes.

## 1. Panel et lecture

Une seule passe, `python -m scripts.measure_splits_a_venir --fetch`, depuis le
poste. Elle fige dans `docs/phase0/splits-a-venir-brut.json` les lignes BRUTES
(colonnes telles que Yahoo les déclare), pour **deux fenêtres fixes**, jours
inclus, bornes à l'heure de New York (R26-0 §5.0 : une date nue vaut minuit à
New York, la fin s'envoie en `lt` le lendemain) :

- `past` : du **2026-10-19 au 2026-11-16** (quatre semaines effectuées : le
  témoin doit les connaître) ;
- `future` : du **2026-11-17 au 2026-12-17** (le mois à venir).

Champs demandés : `ticker`, `companyshortname`, `startdatetime`, `optionable`,
`old_share_worth`, `share_worth`. Pages de 100 lignes, **20 pages au plus** par
fenêtre ; le total déclaré (porté par le résultat, R26-0 §5.0) figé à côté du
nombre lu. Un nom de champ refusé en 400 se corrige dans la REQUÊTE et s'écrit
au §5.0, les critères ne bougent pas.

**Place d'une ligne** : le suffixe du symbole après le dernier point (`.T`,
`.L`, `.TO`…) ; sans point, `US`. Jamais devinée autrement.

**Doublons** : une ligne de même `ticker` et même date New York qu'une autre
est un doublon ; compté, puis écarté des critères C3 à C5.

**Témoin** (écrit avant toute lecture) : dans la fenêtre `past` dédoublonnée,
triée par date puis symbole, les **10 premiers symboles distincts**, plus les
**5 premiers symboles distincts hors US** qui n'y sont pas déjà. Pour chacun,
`ticker_dividends_splits` est lu au MCP FinTerminal et transcrit dans
`docs/phase0/splits-a-venir-temoin.json` (source rendue, splits rendus, heure de
lecture). Une ligne Yahoo est **recoupée** si le témoin porte un split à **±3
jours** de sa date New York dont le rapport `numerator/denominator` égale
`share_worth/old_share_worth` à **0,5 %** près. Le témoin est **muet** s'il ne
rend aucun split du tout pour ce symbole : compté à part, jamais comme un
désaccord ni comme un accord.

## 2. Ce qui n'est PAS mesuré

- la date d'ANNONCE du split (aucun champ demandé ne la porte) ;
- les splits futurs contre un témoin : aucun outil ne sert un split annoncé, la
  justesse se juge sur la fenêtre passée seulement — prix nommé ;
- l'exhaustivité de Yahoo (aucune liste mondiale de référence n'est joignable).

## 3. Critères, fixés d'avance

| | critère | seuil |
|---|---|---|
| C1 | Yahoo répond et déclare les six colonnes demandées, lignes dans les deux fenêtres | oui / non |
| C2 | « monde » : places distinctes (§1) sur les deux fenêtres | ≥ 5 |
| C3 | lignes du témoin recoupées, sur les témoins non muets ; et muets ≤ 1/3 du panel | ≥ 80 % |
| C4 | rapport lisible : `old_share_worth` et `share_worth` nombres > 0 (pas du texte, pas 0) | ≥ 95 % des lignes |
| C5 | horizon : au moins une ligne `future` datée après le **2026-12-01** | oui / non |
| C6 | taille de la fenêtre `future`, JSON compact (`separators=(",", ":")`) | ≤ 204 800 o |
| C7 | lecture complète : lignes lues = total déclaré, dans chaque fenêtre | oui / non |

`null ≠ 0` partout : un 0 dans un rapport est une valeur, et une valeur fausse
(un split de rapport nul n'existe pas) ; il compte illisible en C4.

## 4. Décision, écrite avant la mesure

- **C1, C3 et C4 passent** → R57-1 `PRÊT` : route à la requête (pas de jeu
  reconstruit) et outil MCP, source « non officielle » et heure de lecture
  servies, place et rapport lus comme au §1, doublons écartés et comptés,
  réponse vide de Yahoo jamais lue « aucun split ». Puis R57-2 (front).
- **C2 échoue** → R57-1 dit « États-Unis » et non « monde », et la ligne le dit.
- **C5 échoue** → R57-1 sert « splits récents et annoncés », l'horizon mesuré
  écrit à l'écran.
- **C6 ou C7 échoue** → la route borne la fenêtre en jours ; la borne vient de
  la mesure.
- **C1, C3 ou C4 échoue** → R57 close sans code, la raison chiffrée dans la
  file.

## 5. Résultats

(à remplir après la lecture)
