# Phase 0 de R13-1b — le signe d'ATM au plein texte borné

Protocole écrit et commité **avant** toute lecture de `efts.sec.gov` et avant le
script. Il prolonge `docs/phase0/dilution.md` §5.4 (points 2 et 3), qui laisse
deux questions ouvertes pour R13-1b : la règle de lecture d'un signe d'ATM, et
une requête bornée qui rende **tous** les suppléments d'un émetteur actif.

`efts.sec.gov` répond 403 au poste sans contact déclaré (2026-11-16) : la
lecture réseau se lance sur le poste de Daoudi, où `.env` porte
`SEC_EDGAR_USER_AGENT`. La sonde sort en **3** sans rien écrire si le contact
manque ou si la SEC ne répond pas en 200.

## 1. Ce qu'on mesure, fixé avant lecture

**Témoin de complétude : MSTR** (CIK `0001050446`, celui des dépôts du gel de
R13-0). Son index porte **31** `424B5` dans la fenêtre du 2023-11-16 au
2026-11-16 (`dilution.md` §5.3). Toutes les requêtes ci-dessous portent
`ciks=0001050446`, `forms=424B5`, `dateRange=custom`, `startdt=2023-11-16`,
`enddt=2026-11-16`, pages de 100 par `from` (0, 100, 200…), au plus 10 pages.

- **Q0 — sans phrase** : aucune requête texte. Rend tous les `424B5` du
  témoin dans la fenêtre. Sert à savoir si la borne est complète.
- **Q1 — `"at-the-market"`** et **Q2 — `"at the market offering"`** (mêmes
  guillemets que R13-0) : les `424B5` de la fenêtre qui contiennent
  l'expression.

Par requête, figés : `hits.total.value`, `hits.total.relation`, nombre de
résultats rendus (toutes pages), nombre de pages lues, et pour chaque résultat
`adsh`, `form`, `root_forms`, `file_date`. Union par `adsh`.

## 2. Les critères, fixés avant lecture

- **B1 — la borne est complète** : passe si Q0 rend `relation` = `eq`, que le
  nombre de résultats rendus égale `total`, et que **l'ensemble des `adsh`
  de Q0 contient les 31 `424B5` de l'index de MSTR** dans la fenêtre (0
  manquant). Tombe sinon : R13-1b ne peut pas servir un compteur de
  suppléments et ne sert que « un signe existe », jamais « combien ».
- **B2 — la phrase se lit sur la même borne** : passe si Q1 ∪ Q2 rendent chacune
  `relation` = `eq` avec rendus = total, et si leur union contient au moins un
  des neuf `424B5` de MSTR que R13-0 avait trouvés au plein texte (le gel :
  `docs/phase0/dilution-brut.json`, symbole MSTR). Tombe sinon : la borne
  change ce que la phrase trouve, ce que R13-0 n'avait pas mesuré.
- **B3 — pas de chevauchement de pages** : passe si aucune `adsh` n'est rendue
  deux fois par les pages d'une même requête **hors pièces** (un résultat par
  pièce est normal, `dilution.md` §5) — on compte les couples (`adsh`, pièce),
  qui doivent être uniques.

## 3. La règle de signe, testée hors réseau sur le gel de R13-0

Règle à tester (`dilution.md` §5.4.2), fixée avant lecture : un document qui
contient l'expression est un **signe de programme** si sa forme racine est
`424B5` ou une des formes d'enregistrement `S-3`, `S-3ASR`, `F-3`, `F-3ASR`.
Les `10-K`, `10-Q`, `8-K` restent « mentionné dans ». Tout autre (`424B7`,
`SC 13D`, `DEF 14A`) n'est ni l'un ni l'autre.

Résultat attendu à la lecture du gel, écrit avant de le lancer : **RIOT 2**
(les deux `424B5` de 2024-02-26 et 2025-12-31), **ARDX 1** (la `S-3ASR` du
2025-11-03), **MSTR au moins 1** ; les deux `424B7` de RIOT et le `SC 13D/A`
de RIO sortent. Si un seul de ces cinq faits est faux, la règle n'est pas
adoptée et la ligne le dit.

## 4. Ce que cette étape ne fait pas

Aucun code dans `app/`. Aucun verdict de dilution. Le résultat décide si
R13-1b (le bloc servi) est un module sur une requête bornée, ou si le signe
d'ATM reste une mention du texte.

## 5. Rejouer

    python -m scripts.measure_dilution_atm --fetch   # réseau SEC, fige
    python -m scripts.measure_dilution_atm           # relit le figé

## 6. Résultat de la règle sur le gel (rejouée le 2026-11-16, hors réseau)

`python -m scripts.measure_dilution_atm` → `regle False | borne non mesuree`.
La règle du §3 **échoue sur un fait écrit d'avance** : RIOT sort **3** signes et
non 2 — la `S-3ASR` du 2024-08-09 contient l'expression (c'est son propre
enregistrement automatique, même cas qu'ARDX). ARDX 1 comme prévu ; MSTR 9
(dont quatre `424B5` le même jour, 2026-11-02, une par pièce) ; les deux
`424B7` de RIOT, son `SC 13D` et le `SC 13D/A` de RIO sont écartés. Le
protocole disait « si un seul des cinq faits est faux, la règle n'est pas
adoptée » : **elle ne l'est pas**, et ce n'est pas corrigé après coup. La
question restante est de fond (un enregistrement de l'émetteur qui contient
l'expression est-il un signe de programme ?) ; la réponse ne se mesure pas ici
et sera posée à Daoudi seulement si la borne passe (B1 à B3), sinon elle est
sans objet.

**Borne (B1 à B3) : non mesurée**, `efts.sec.gov` refuse le poste. À lancer sur
le poste où `.env` porte `SEC_EDGAR_USER_AGENT`, depuis la racine du dépôt :
`.venv/Scripts/python -m scripts.measure_dilution_atm --fetch`, puis committer
`docs/phase0/dilution-atm-brut.json` et `docs/phase0/dilution-atm.json`.

## 7. Résultat de la borne (lue le 2026-11-23 à 11:10 UTC, depuis le pilote)

`.venv/Scripts/python -m scripts.measure_dilution_atm --fetch` → code 0,
`regle False | B1 True B2 True B3 True`. Une page par requête suffit.

| requête | `total` | `relation` | rendus | `adsh` distincts |
|---|---|---|---|---|
| Q0 sans phrase | 31 | `eq` | 31 | 31 |
| Q1 `"at-the-market"` | 32 | `eq` | 32 | 31 |
| Q2 `"at the market offering"` | 31 | `eq` | 31 | 31 |

- **B1 passe** : les 31 `424B5` de l'index de MSTR sont tous dans Q0, aucun
  manquant. La requête bornée sait donc **compter** les suppléments, pas
  seulement dire qu'il en existe un.
- **B2 passe** : Q1 et Q2 sont complètes, et leur union contient les **neuf**
  `424B5` que R13-0 avait trouvés au plein texte sans borne. Elle en trouve
  **31** : le plein texte sans borne de R13-0 en avait manqué 22 sur 31. Le
  compte de R13-0 était un plancher, pas un compte.
- **B3 passe** : couples (`_id`) uniques dans chaque requête ; le 32e résultat
  de Q1 est une seconde pièce d'un même dépôt, attendue (§5 de `dilution.md`).
- **Fait de lecture** : chez MSTR, les 31 suppléments de trois ans portent
  tous l'expression. Sur ce témoin, la phrase ne trie rien parmi les `424B5` ;
  elle ne trie que d'une forme à l'autre.

La borne passe, donc la question de fond du §6 n'est plus sans objet : un
enregistrement de l'émetteur (`S-3ASR` d'ARDX 2025-11-03, de RIOT 2024-08-09)
qui contient l'expression compte-t-il comme signe de programme ? Elle ne se
mesure pas ; elle est posée à Daoudi en ticket `arbitrage`, et R13-1b (le
bloc servi) attend sa réponse. Rien dans `app/`.

## 8. La réponse de `#502`, et la requête du bloc servi (protocole écrit avant lecture)

**Décision de Daoudi, 2026-11-23 à 11:17 UTC** (`#502`) : « le programme des
ventes compte, c'est important, et sépare-le des ventes déposées ». C'est
l'option C : deux lignes, (1) les `424B5` de la fenêtre qui portent
l'expression, (2) les enregistrements (`S-3`, `S-3ASR`, `F-3`, `F-3ASR`) qui la
portent. Jamais additionnées, jamais un verdict de dilution, jamais un nombre
d'actions émises.

Le bloc servi ne fera pas quatre appels (deux phrases × deux groupes de
formes) si un seul `forms` à cinq valeurs rend la même chose. Ce n'est pas
mesuré : §7 ne portait que `forms=424B5`. **Q3a** `"at-the-market"` et **Q3b**
`"at the market offering"`, `forms=424B5,S-3,S-3ASR,F-3,F-3ASR`, même fenêtre
(2023-11-16 → 2026-11-16), sur MSTR (`0001050446`), RIOT (`0001167419`) et
ARDX (`0001437402`).

- **B4 passe** si, pour chaque titre et chaque requête, `relation` = `eq` et
  rendus = total ; si les `424B5` de l'union chez MSTR sont **exactement** les
  31 de Q1 ∪ Q2 (§7) ; si l'union de RIOT contient sa `S-3ASR` du 2024-08-09 et
  ses deux `424B5` du 2024-02-26 et du 2025-12-31 ; si celle d'ARDX contient sa
  `S-3ASR` du 2025-11-03 ; et si aucune forme racine rendue n'est hors des
  cinq. Le bloc fait alors **deux** appels (un par phrase). Tombe sinon : un
  appel par phrase et par groupe, et la ligne le dit.

### Résultat (lu le 2026-11-23 vers 11:30 UTC, depuis le pilote)

`.venv/Scripts/python -m scripts.measure_dilution_atm --fetch-b4` → code 0,
`B4 True` (gel `dilution-atm-b4-brut.json`). Le premier lancement est sorti en
**3** sur un **HTTP 500** de la SEC, rien d'écrit ; la même requête a rendu
200 une minute après. Le bloc servi traite donc un 500 comme une source
indisponible (`null` + raison), jamais comme « aucune mention ».

| titre | `424B5` | enregistrements | toutes requêtes complètes |
|---|---|---|---|
| MSTR | 31 (= Q1 ∪ Q2 du §7) | 1 (`S-3ASR` 2024-08-01) | oui, une page |
| RIOT | 2 (2024-02-26, 2025-12-31) | 1 (`S-3ASR` 2024-08-09) | oui |
| ARDX | 0 | 1 (`S-3ASR` 2025-11-03) | oui |

Aucune forme racine hors des cinq. Une même `S-3ASR` revient deux fois par
requête (prospectus et pièce) : le bloc dédoublonne par `adsh`.

**Le bloc servi, relu sur la vraie SEC avant la PR** (`read_atm_program`,
même jour) : MSTR 31 + 1, RIOT 2 + 1, ARDX 0 + 1 ; **CRWD 0 + 1** (`S-3ASR` du
2026-09-11) ; EOG, NVO, RIO, TMDX, XOM, BRK-B, VOXR 0 + 0. Bloc de 453 à
7 238 octets compacts, 0,1 à 2,9 s à froid.
