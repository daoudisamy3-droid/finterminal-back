# R19-0 — la recherche de dépôts filtrée par formulaire, item et dates

**Protocole écrit et poussé avant le script et avant toute lecture** (2026-11-23).

La recherche servie aujourd'hui (`/filings/search`) envoie `q` seul à
`efts.sec.gov` : ni forme, ni dates, ni item. R13-1b a déjà mesuré la borne
par formes et dates (`dilution-atm.md` §7-§8) : `forms`, `dateRange=custom`,
`startdt`, `enddt` et `from` rendent un compte complet (`relation` = `eq`),
**y compris sans `q`** (Q0 du §7 : 31 suppléments, aucune phrase). Ce qui
reste à mesurer avant d'écrire une ligne dans la route :

1. **le filtre par item d'un 8-K** — la SEC le fait-elle elle-même, ou faut-il
   lire les items de chaque résultat ?
2. **les items servis sont-ils ceux de l'index** `submissions` (la source déjà
   lue par `/filing-alerts`) ?
3. **la taille d'une page bornée**, au format servi, contre le plafond MCP de
   200 Ko.

## 1. Ce qu'on lit, fixé avant lecture

- Panel : **EOG, CRWD, MSTR, JPM** (JPM : le plus gros déposant du dépôt,
  `/filings` y pèse 4,5 Mo). CIK lus dans `company_tickers.json` de la SEC.
- Fenêtre : **2023-11-23 → 2026-11-23** (trois ans).
- **R1** : `forms=8-K`, sans `q`, toutes les pages (`from` par 100).
- **R2** : la même, plus `items=5.02` (un paramètre que la documentation
  publique d'EFTS ne promet pas : c'est précisément ce qu'on teste).
- **R3** : `forms=10-K,10-Q`, sans `q`, une page — pour la taille d'une page
  hors 8-K.
- L'index `data.sec.gov/submissions/CIK<cik>.json`, bloc `recent` seul ; sa
  couverture est bornée à sa plus ancienne date de dépôt, et la comparaison
  aussi.

## 2. Les critères, fixés avant lecture

- **C1 — complet** : pour chaque titre, R1 rend `relation` = `eq` et rendus =
  total, et chaque 8-K de l'index dans la fenêtre (bornée par la couverture du
  bloc `recent`) est dans R1. Un 8-K de l'index absent de R1 fait tomber C1.
- **C2 — mêmes items** : pour les 8-K présents des deux côtés, l'ensemble des
  items d'EFTS (`_source.items`) égale celui de l'index (`items`, séparés par
  des virgules) sur **au moins 99 %** des dépôts, chaque titre compté.
- **C3 — filtre côté SEC** : passe si, pour chaque titre, R2 rend un total
  **strictement inférieur** à celui de R1 (sauf si R1 ne contient aucun 5.02),
  si **chaque** résultat de R2 porte `5.02` dans ses items, et si les dépôts
  de R2 sont **exactement** ceux de R1 qui portent `5.02`. Tombe sinon : le
  paramètre est ignoré ou approximatif, et la route filtrera elle-même sur les
  items de chaque résultat, en lisant toutes les pages de la fenêtre — le
  nombre de pages de R1 dit alors ce que ça coûte.
- **C4 — taille** : la plus grosse page de R1 et de R3, en JSON compact
  (`separators=(",", ":")`, le format de Starlette), est **sous 200 000
  octets**. Tombe sinon : la route devra réduire chaque résultat aux champs
  utiles, et la ligne le dira.

Un refus réseau (variable absente, statut autre que 200, DNS) sort en **3**
sans rien écrire : il ne doit jamais se lire « aucun dépôt ». Un document en
erreur réseau se relit une fois avant de conclure (`doctrine-agent.md`, DNS
du poste).

## 3. Ce que cette étape ne fait pas

Rien dans `app/`. Ni route, ni outil, ni écran : R19-1 (la route et l'outil)
et R19-2 (l'affichage dans News & Filings) partent de ce résultat.

## 4. Rejouer

    .venv/Scripts/python -m scripts.measure_recherche_filtree --fetch   # SEC, fige
    .venv/Scripts/python -m scripts.measure_recherche_filtree           # relit le gel

Gel : `docs/phase0/recherche-filtree-brut.json` ; résultat :
`docs/phase0/recherche-filtree.json`.
