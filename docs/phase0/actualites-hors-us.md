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

*(rempli après la lecture)*
