# Lot 22-2b-0 — Phase 0 : un ISIN peut-il dire, seul, quel ticker saisir ?

Demandé par Daoudi au ticket `#736` (2026-11-30 08:38 UTC) : « le ticker est
résolu à partir de l'ISIN, pas tapé à la main ». Rejouable :
`python -m scripts.measure_isin_ticker` (relit le gel, écrit
`isin-ticker.json`, sort en 0 ; en 2 sans rien écrire si un gel manque).

**Protocole** : les critères C1 à C4 et la règle R sont dans le docstring du
script, poussé seul sur la branche (`lot-22-2b-isin-ticker`, premier commit)
AVANT le premier `--freeze`. Aucun n'a été retouché après la lecture.

## 1. Les deux pistes

Aucune source servie ne résout un ISIN : `symbol_search` n'en sert aucun,
`yfinance.Ticker.isin` a été mesuré faux (`ASML.AS`, `MC.PA`). Restent :

1. **la règle interne** — un ISIN déjà saisi impose son ticker ; après 22-2, la
   base garantit qu'il n'y en a qu'un ;
2. **l'univers** — `universe.isin`, l'ISIN publié par FinanceDatabase (lot
   2 bis), avec la place (`exchange`) et `delisted`. Un ISIN y désigne
   plusieurs cotations.

## 2. Les données

- **Panel A** : les 8 ISIN des 46 lignes (gel MCP de 22-0, 2026-11-30 07:25
  UTC), après le renommage AIXA → AIXA.DE tranché au ticket `#736`.
- **Panel B** : la watchlist servie au MCP le 2026-11-30 vers 09:40 UTC, en
  entier (7 titres : NAVN, 6525.T, RS, MPWR, KEX, ARDX, TTAN).
- **Amont** : les 88 CSV FinanceDatabase téléchargés le 2026-11-01 à 13:08 UTC
  par `scripts.measure_universe_isin` — ceux dont la production a tiré
  `universe.isin` (lot 2 bis, `#179`). Le gel `isin-ticker-gel.json` n'en garde
  que les 66 lignes des ISIN des deux panels. La production n'est pas lisible
  d'ici (aucun accès à la base, voulu) : c'est la même source, pas la table.

## 3. Résultats

| critère | seuil | panel A | panel B | |
|---|---|---|---|---|
| C1 couverture | ≥ 90 % des ISIN | **8 / 8** | 7 / 7 | passe |
| C2 le ticker saisi est parmi les cotations | 100 % A, ≥ 90 % B | **7 / 8** | 7 / 7 | **échoue** |
| C3 la règle R rend le ticker saisi, zéro faux choix | 100 % A, ≥ 90 % B | **6 / 8**, 0 faux | 7 / 7, 0 faux | **échoue** |
| C4 règle interne, aucun ticker imposé faux | 0 | **0** sur 15 | — | passe |

**Les deux échecs, nommés :**

- **RIO** (détenu, `US7672041008`, l'ISIN de l'ADR que XTB affiche) : l'amont
  ne le donne qu'à six cotations régionales allemandes (`RIOA.BE` …). La ligne
  `RIO` de New York y porte **`GB0007188757`**, l'ISIN de l'action ordinaire
  londonienne. Pour un certificat de dépôt (ADR), l'amont peut donc donner
  l'ISIN du sous-jacent : le ticker saisi n'est même pas dans la liste. `NVO`,
  autre ADR, porte bien le sien (`US6701002056`) : ce n'est pas systématique,
  et rien ne permet de savoir d'avance lequel est juste.
- **AIXA.DE** (détenu, `DE000A0WMPJ6`) : dix cotations, dont deux sur des
  places principales en euro, Xetra (`AIXA.DE`) et Vienne (`AIXT.VI`) — la
  règle R ne choisit pas. Une règle « la place du pays de l'ISIN » l'aurait
  tranché, mais l'écrire maintenant serait ajuster la règle au résultat.

**Zéro faux choix** sur les 15 ISIN des deux panels : quand R choisit, elle a
raison. Mais sur le panel qui compte (ce que Daoudi saisit), elle laisse 2
titres sur 8 sans réponse, et pour l'un d'eux la bonne réponse n'existe pas
dans la source.

**La règle interne** : sur les 23 lignes de titres (toutes portent un ISIN),
**15 auraient reçu leur ticker d'une ligne précédente**, sans erreur ; les
**8 premières saisies** d'un ISIN (une par titre) restent à taper.

## 4. Ce que la mesure tranche

- **L'univers ne résout pas un ISIN** : il peut PROPOSER des cotations, jamais
  en choisir une, et sa liste peut ne pas contenir la bonne (ADR). Une
  proposition se présente comme telle, avec ce défaut écrit.
- **La règle interne résout ce qui est déjà saisi**, exactement : c'est le
  seul chemin « ISIN → ticker » qui ne devine rien.

Suite (`docs/chantiers.md`) :

- **22-2b-1 (back)** : une route qui rend, pour un ISIN, le ticker déjà saisi
  (`source: transactions`) ou `null`, et à côté les cotations de l'univers
  comme propositions (`chosen: false`, jamais un défaut) ; à la saisie, un
  ISIN connu sans ticker reçoit le sien, un ISIN connu sous un autre ticker est
  refusé en 422 en nommant le ticker attendu — avant même que le DDL de 22-2
  soit passé.
- **F49 (front)** : le formulaire remplit le ticker depuis l'ISIN quand il est
  connu, et montre les propositions sinon, sans en cocher aucune.

## 5. Ce que cette mesure n'a pas mesuré

- la table `universe` de production elle-même (même source, autre date) ;
- les ISIN que Daoudi saisira demain : 8 titres, c'est un petit panel, et le
  défaut ADR peut toucher un titre neuf comme il touche RIO ;
- OpenFIGI ou un autre service d'identifiants : un fournisseur de plus, non
  demandé, à mesurer à part s'il le devient.
