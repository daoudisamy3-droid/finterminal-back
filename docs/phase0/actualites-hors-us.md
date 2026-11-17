# Phase 0 de R46 — actualités hors US en repli

**Protocole écrit et commité AVANT la lecture du panel** (2026-11-17). La
sonde : `python -m scripts.measure_actualites_hors_us --fetch` lit Yahoo et
fige `docs/phase0/actualites-hors-us-brut.json` ; sans `--fetch`, elle relit le
gel et écrit `docs/phase0/actualites-hors-us.json`. Elle sort en **3** sans
rien écrire si la recherche Yahoo ne répond pas en 200 sur un titre du panel :
un refus réseau ne doit jamais se lire « aucun article ».

**Lectures faites AVANT ce protocole, écrites ici** (essais jetables du
2026-11-17 vers 15:35 UTC, sur le poste, rien de figé) : `yf.Ticker(s).news`
(yfinance 0.2.66, la source que nomme la feuille) lève « YAHOO! FINANCE IS
CURRENTLY DOWN » sur AIXA.DE, 6525.T, RIO.L, NOVO-B.CO **et EOG**, avec ou sans
session `curl_cffi` — l'adresse qu'elle appelle (`finance.yahoo.com/xhr/ncp`)
rend **404**, alors que les cours de la même source répondent. La recherche
Yahoo (`query2.finance.yahoo.com/v1/finance/search`) rend **0** article
quand on lui donne le symbole hors US (AIXA.DE, 6525.T, RIO.L, NOVO-B.CO), mais
**20** quand on lui donne le nom (« Aixtron ») — dont des articles dont
`relatedTickers` porte `AIXA.DE`. C'est ce constat qui fixe les lectures
ci-dessous ; aucun nombre de ces essais n'entre dans le §5.

## 0. Ce que la feuille demande

« Actualités hors US en repli — source : yfinance `get_news` ». Mesuré en 12-0
(`docs/phase0/actualites-regles.md` §5.2) : la route `/ticker/{s}/news` saute
Finnhub hors US et FMP ne rend rien — **AIXA, AIXA.DE et 6525.T n'ont aucun
article**, 19,6 % du portefeuille. Le repli doit dire, titre par titre, s'il
apporte des articles qui PARLENT de l'émetteur, et combien.

## 1. Le panel, fixé avant lecture

Dix cotations hors US : celles du portefeuille et de la watchlist au
2026-11-17 (**AIXA.DE**, **6525.T**), les cotations d'origine de deux
émetteurs détenus en ADR (**RIO.L**, **NOVO-B.CO**), et six grandes cotations
de places différentes pour ne pas conclure sur quatre titres : **ASML.AS,
SAP.DE, MC.PA, NESN.SW, 7203.T, SHEL.L**. Témoin US : **EOG** (même chaîne de
lecture, hors verdict). Symbole inconnu : **ZZQXJWV**.

## 2. Les lectures, fixées avant lecture

Par cotation, dans cet ordre, session `curl_cffi` `impersonate="chrome124"`
(celle de `app/services/yfinance_service.py`), 0,5 s entre deux appels :

- **L0 — la source de la feuille** : `yf.Ticker(s, session).news` ; figé : le
  nombre d'articles, ou la levée (type et 120 premiers caractères).
- **L1 — recherche par symbole** : `GET …/v1/finance/search?q=<symbole>&newsCount=50&quotesCount=1` ;
  figé : statut HTTP, nombre d'articles.
- **Le nom** : `shortName` de `yf.Ticker(s, session).info` (`longName` s'il
  manque), réduit par le nom court du lot 12 (`short_name` de
  `scripts/measure_actualites_regles.py`) avec **la liste de formes juridiques
  élargie** de ces mots, fixés ici : `a/s`, `asa`, `ab`, `oyj`, `spa`, `s.p.a`,
  `n.v`, `s.a`, `holding`, `kk`, `k.k`. Aucun nom tapé à la main.
- **L2 — recherche par nom** : la même requête, `q=<nom court>` ; figé :
  statut, durée, et par article `uuid`, `providerPublishTime`, `publisher`,
  `title`, `type`, `relatedTickers` (ni lien ni résumé : aucune mesure ne les
  lit).

## 3. Les mesures, fixées avant lecture

- **M1 — couverture** : L0, L1, L2 par cotation ; date la plus récente et la
  plus ancienne de L2, fenêtre réelle = lecture − article le plus ancien.
- **M2 — rattachement**, deux règles mécaniques :
  - **R_cote** : la cotation exacte figure dans `relatedTickers` ;
  - **R_nom** : le nom court figure dans le titre en mots entiers
    (`matches_name` du lot 12).
  - Rattaché = R_cote OU R_nom, les deux comptes servis à part.
- **M3 — débit rattaché** : rattachés × 30 / fenêtre réelle en jours (fenêtre
  plancher 1 jour).
- **M4 — poids** : octets par article en JSON compact des seuls champs figés ;
  médiane et maximum.
- **M5 — latence** : médiane des durées de L2.

## 4. Les critères, fixés avant lecture

- **C1** — L2 répond 200 sur les 10 cotations (sinon sortie 3, rien d'écrit).
- **C2 — le verdict** : une cotation est **alimentée** si son débit rattaché
  atteint **4 articles par 30 jours** (le seuil du lot 12). **R46 se code sur
  la recherche par nom si au moins 6 cotations sur 10 sont alimentées** ;
  sinon la feuille se réécrit avec la mesure et ne se code pas.
- **C3** — un article pèse ≤ 1 Ko, et la médiane de L2 ≤ 2 s.
- **C4** — l'inconnu se distingue : 0 article, jamais une erreur maquillée.
- AIXA.DE et 6525.T (le portefeuille) sont dits à part, quel que soit le
  verdict.

## 5. Résultats

Lecture faite le 2026-11-17 à 15:32 UTC, **après** le commit du protocole
(`358f76b`). `python -m scripts.measure_actualites_hors_us` rejoue tout depuis
`actualites-hors-us-brut.json` (78 Ko : titres, éditeurs, dates, étiquettes ;
ni lien ni résumé) ; `tests/test_measure_actualites_hors_us.py` épingle les
nombres ci-dessous.

### 5.1 Verdict : critère non tenu, 3 cotations sur 10

| cotation | nom envoyé (règle §2) | L2 | fenêtre | R_cote | R_nom | rattachés | par 30 j |
|---|---|---:|---:|---:|---:|---:|---:|
| AIXA.DE | `aixtron se n` | 0 | — | 0 | 0 | 0 | `null` |
| 6525.T | `kokusai electric` | 6 | 51,9 j | 6 | 4 | 6 | 3,5 |
| RIO.L | `rio tinto plc ord 10p` | 0 | — | 0 | 0 | 0 | `null` |
| NOVO-B.CO | `novo nordisk b` | 0 | — | 0 | 0 | 0 | `null` |
| ASML.AS | `asml` | 49 | 8,0 j | **0** | 20 | 20 | 74,6 |
| SAP.DE | `sap se i` | 0 | — | 0 | 0 | 0 | `null` |
| MC.PA | `lvmh` | 45 | 31,0 j | 45 | 10 | 45 | 43,5 |
| NESN.SW | `nestle n` | 0 | — | 0 | 0 | 0 | `null` |
| 7203.T | `toyota motor` | 50 | 12,0 j | **0** | 6 | 6 | 15,0 |
| SHEL.L | `shell plc ord eur0.07` | 0 | — | 0 | 0 | 0 | `null` |
| *EOG (témoin)* | `eog resources` | 50 | 14,1 j | 50 | 25 | 50 | 106,4 |

**3 cotations alimentées sur 10, seuil 6 : R46 ne se code pas sur cette
lecture.** C1 tenu (10 réponses 200), C3 tenu (439 o par article au plus,
médiane 0,20 s), C4 tenu (l'inconnu rend 0 article en 200). Portefeuille :
**AIXA.DE 0 article, 6525.T 3,5 par 30 jours** — sous le seuil tous les deux.

### 5.2 Ce que le verdict cache : c'est le NOM qui tombe, pas la source

- **La source nommée par la feuille est morte** : `yf.Ticker(s).news` lève sur
  les onze lectures, **témoin US compris** (`RuntimeError` « Yahoo! Finance is
  currently down » neuf fois, `IncompleteRead` deux fois). Rien à brancher sur
  elle tant que yfinance n'a pas changé d'adresse.
- **La recherche par symbole hors US rend 0 article sur 10.**
- **Six recherches sur dix sont parties avec un nom faux.** Le `shortName` que
  Yahoo sert pour une cotation hors US est un champ de longueur fixe, complété
  d'espaces et coupé : « AIXTRON SE␣␣␣…␣N », « SAP SE␣␣␣…␣I », « NESTLE N »,
  « RIO TINTO PLC ORD 10P », « SHELL PLC ORD EUR0.07 », « Novo Nordisk B A/S ».
  La règle écrite au §2 ne le répare pas, et ces six cotations rendent 0
  article. Avant le protocole, « Aixtron » seul en rendait 20. **Le verdict
  porte donc sur la règle du nom, pas sur la recherche** : il n'est pas
  retourné ici, il appelle une seconde mesure à protocole neuf (R46-0b).
- **Un émetteur coté aussi aux États-Unis est étiqueté sous son symbole
  américain** : 0 article sur 49 porte `ASML.AS` et 0 sur 50 porte `7203.T`
  (Yahoo met `ASML` et `TM`). R_cote seule perd ces émetteurs ; R_nom les
  rattrape (20 et 6). Les deux règles restent nécessaires.
- **6525.T est rattaché par l'étiquette** (6 sur 6), et ses titres disent
  « Kokusai Electric (TSE:6525) » ; mais six articles en 52 jours font 3,5 par
  mois : une petite capitalisation japonaise reste peu couverte, même par
  cette voie.
- **Un article de marché cite le titre parmi d'autres** (« Asian Stock Markets
  Rise… » porte `6525.T` dans ses étiquettes) : le rattachement dit
  « l'article est étiqueté ou titré au nom de l'émetteur », jamais « il porte
  sur lui » — la limite du lot 12 vaut ici aussi.

### 5.3 Ce que la suite reçoit

**R46-0b** — même panel, mêmes lectures L2, mêmes critères, une seule
différence fixée d'avance : le nom envoyé est `longName` (et non
`shortName`), réduit par la même règle. Protocole à
pousser avant la lecture, comme ici. Si R46-0b passe C2, R46-1 branche la
recherche par nom en repli de `/ticker/{s}/news` hors US, rattachement R_cote
OU R_nom, `source` nommée ; sinon la feuille se clôt avec les deux mesures.
