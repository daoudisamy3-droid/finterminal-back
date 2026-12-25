# D266 — les dividendes en euros étaient convertis au taux d'ACHAT

Mesuré le 2026-12-25 sur le portefeuille réel (`/portfolio/transactions`,
production).

## La mesure

`portfolio_service.py:1759` convertissait les dividendes d'une ligne par
`weighted_buy_fx`, le taux d'achat **moyen pondéré** — le taux d'une AUTRE
opération, à une AUTRE date.

| ligne | taux d'achat pondéré | taux du jour de paiement | servi | juste | écart |
|---|---:|---:|---:|---:|---:|
| RIO (0,66 $ le 2026-04-16) | 0,8604304174 | 0,8468000586 | 0,567884 € | **0,558888 €** | **−1,584 %** |
| EOG (0,32 $ le 2026-08-03) | 0,8517000073 | 0,8662499784 | 0,272544 € | **0,277200 €** | **+1,708 %** |
| **total** | | | 0,840428 € | 0,836088 € | **−0,004340 €** |

**Les deux écarts sont de SIGNE OPPOSÉ.** Le total ne bouge que de quatre
dixièmes de centime pour deux lignes fausses de 1,6 à 1,7 % chacune : un total
juste par compensation, la forme la plus discrète du chiffre faux. Un contrôle
sur le total seul aurait conclu que tout allait bien.

AIXA, ligne en euros, est à **0,00** d'écart — c'est le contrôle qui prouve que
l'écart des lignes en dollars est bien le change et rien d'autre. VOXR est une
ligne soldée, donc hors des positions ouvertes.

## La contradiction interne, et c'est elle qui tranche

La **même réponse** servait déjà l'autre chiffre. `typed_portfolio_cash_flows`
(`portfolio_engine.py:659`) convertit chaque dividende par `_fx_for(tx)` depuis
toujours, et `all_lines` comme le pont de performance en dérivent. Le dividende
RIO valait donc **0,567884 € dans `dividends_eur` et 0,558888 € dans
`all_lines`**, dans le même payload, à quelques lignes d'écart.

C'est le seul type de défaut que la doctrine du dépôt autorise à corriger sans
hésiter : une contradiction **vérifiable entre deux champs servis**.

## Le correctif

Le calcul remonte dans le **moteur**, qui voit les transactions une par une :
`compute_positions` accumule `dividends_received_eur`, chaque dividende à son
propre `_fx_for(tx)`. `portfolio_service` le **lit** au lieu de multiplier.

- **Un seul source de vérité.** Le moteur servait déjà `realized_pnl_eur` et
  `fees_eur` selon cette règle ; les dividendes la rejoignent au lieu d'avoir la
  leur dans le service.
- **`null` dès qu'UN dividende n'a pas de taux**, jamais une somme partielle :
  additionner ce qu'on sait convertir donnerait un total plus petit que la
  réalité, sans rien pour le signaler. Même contrat que `fees_eur` et
  `weighted_fx_rate`.
- **Aucun dividende vaut `0.0`**, pas `null` : la ligne n'a rien détaché, et
  c'est un fait mesuré.
- **Le lien avec `dividends_native` est conservé** : quand le rapprochement le
  met à `null` (détachement non saisi), l'euro suit — sinon la ligne servirait
  « 0,00 € de dividendes » pour un détachement qu'on sait manquant.

`SUMMARY_SHAPE_VERSION` passe **v19 → v20** (changement de règle, bump
documentaire : ce payload n'est pas caché).

## Vérifications

- `tests/test_d266_dividendes_change.py` — **7 tests**, dont le chiffre RIO au
  centième de centime, deux dividendes à deux taux qui ne se moyennent pas, le
  `null` sur taux manquant, la ligne en euros comme contrôle, et l'accord
  retrouvé avec les flux du XIRR.
- **Cassé exprès, deux fois** : neutraliser le taux du jour → **4 tests
  tombent** ; remplacer le `null` par une addition partielle → le test de ce
  point tombe. Remis, les 7 passent.
- `-k "d266 or portfolio or dividend or engine or summary or all_lines or performance or xirr or mcp_data"` → **889 passed, 1 skipped**.
- **Trois tests épinglaient `v19`** (`test_portfolio_cash.py:384`,
  `test_portfolio_fees.py:510`, `test_portfolio_xirr.py:787`), trouvés par un
  balayage **par valeur seule et sans filtre** — la forme que `CLAUDE.md`
  impose. Bumpés avec le code.
- Fins de ligne vérifiées en octets sur chaque fichier touché.
