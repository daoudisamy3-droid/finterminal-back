# D265 — `/holders` servait des EUROS sous un nom qui dit dollars

Mesuré le 2026-12-25 **sur la production**, par deux champs servis que l'on peut
confronter.

## La mesure

`ticker_quote("AIXA.DE")` sert `price: 30.12` — AIXTRON cote **en euros** sur
XETR. `ticker_holders("AIXA.DE")` sert onze lignes de détenteurs, et
`value_usd / shares` vaut :

| détenteur | actions | `value_usd` | valeur / action |
|---|---:|---:|---:|
| Vanguard Total Intl | 1 660 395 | 50 011 098 | **30,120000** |
| SmallCap World | 1 638 852 | 49 362 223 | 30,120000 |
| Vanguard Mid-Cap Growth | 1 548 853 | 46 651 453 | 30,120000 |
| Pacer Advisors | 445 | 13 403 | 30,119101 |
| *(sept autres)* | | | 30,12 |

**11 lignes sur 11, écart maximal 0,0030 %.** `value_usd` porte donc la colonne
`Value` de Yahoo **dans la devise de cotation, sans conversion** — et cette
route sert l'étranger depuis le lot 7b, ses trois jambes yfinance répondant
**27 fois sur 30** hors US (`docs/phase0/inities-hors-us.md` §5).

Au spot EUR/USD de 1,1693, la ligne Vanguard vaut **58 477 977 $** et non
50 011 098 : **un lecteur qui croit lire des dollars se trompe de 14,48 %.**

C'est une contradiction **entre deux champs SERVIS** — le seul type de défaut
que la doctrine du dépôt autorise à trancher sans hésiter.

## Deux voisins, mesurés avec

- **`pct_out` est une FRACTION** (0,0146) à côté d'un
  `institutional_ownership_pct` qui est un **POURCENTAGE** (63,106), dans la
  **même réponse**, et rien ne le disait. Contrôle : 1 660 395 / 0,0146 =
  **113,7 M** d'actions, quand la capitalisation servie divisée par le cours en
  donne **112,8 M** — 0,8 % d'écart, donc `pct_out` est bien une fraction des
  actions en circulation.
- **`heldPercentInstitutions` était converti par un `* 100.0` nu**, sans aucune
  des gardes que sa voisine `insiders_pct` applique depuis le lot des initiés.
  Un booléen, un `inf`, un `NaN`, une chaîne ou une fraction hors de [0, 1]
  passaient. `isinstance(True, int)` étant vrai en Python, **un `True` valait
  100 % d'actionnariat institutionnel.**

## Le correctif

1. **On NOMME, on ne convertit pas.** Convertir demanderait un taux à la **date
   de chaque déclaration** — les lignes mesurées s'étalent du 2026-06-30 au
   2026-10-31 — et un montant converti ressemble trait pour trait à un montant
   publié. Même arbitrage que la devise de présentation de
   `/fundamentals/long`.
2. **`value_usd` n'est plus servi hors dollar.** Pas de montant flanqué d'un
   avertissement : « le lecteur retient le chiffre, pas l'astérisque »
   (doctrine de `/governance`). Il sort `null` avec sa raison, et `value` +
   `value_currency` portent la vérité. Trois raisons distinctes, parce qu'elles
   se corrigent différemment : `value_is_not_in_usd`, `quote_currency_unknown`,
   `not_published_by_source`.
3. **La devise vient du MÊME relevé que les lignes**, jamais du suffixe du
   symbole — `.L` porte du GBP, du GBp et de l'USD. `get_info` est déjà dans le
   chemin (il sert les deux parts d'actionnariat), donc **aucun appel réseau de
   plus** : la devise est appliquée après le `asyncio.gather`, les trois jambes
   partant en parallèle.
4. **`holder_row_units`** nomme l'unité de chaque champ d'une ligne, et
   `quote_currency` est servi en tête.
5. **`institutional_pct` applique exactement les gardes d'`insiders_pct`** et
   porte sa propre raison d'absence. Les deux fonctions restent **jumelles et
   non fusionnées** : leurs raisons appartiennent à leur champ, et une seule
   fonction partagée ferait croire que les deux chiffres mesurent la même
   population — ce que la notice de l'outil prend soin de démentir.

`_CACHE_KEY_VERSION` passe **v5 → v6** : la forme des lignes change, et un
payload déjà chaud aurait servi des euros sous un nom qui dit dollars pendant
les **sept jours** du TTL.

## Vérifications

- `tests/test_d265_unites_holders.py` — **29 tests**, dont les onze lignes
  figées au centième, le cas US qui ne perd rien, la devise inconnue qui refuse
  d'affirmer des dollars, et dix cas de bornage paramétrés.
- **Cassé exprès, deux fois** : servir `value_usd` quelle que soit la devise →
  **2 tests tombent** ; retirer le bornage → **8 tombent**. Remis, les 29
  passent.
- `-k "d265 or holders or mcp_ticker or mcp_socle or smart_money"` →
  **194 passed, 1 skipped**.
- **Deux gardes existantes ont mordu** et avaient raison :
  `test_holders_cache_key_moved_with_the_insiders_share` (le bump) et
  `test_holders_payload_shape_is_stable` (les deux clés neuves).
- **Un piège de forme attrapé deux fois** : une insertion par script a laissé
  **18 puis 7 fins de ligne LF** dans un fichier pur CRLF, invisibles sans
  compter les octets. C'est exactement ce que `CLAUDE.md` décrit, et c'est le
  comptage d'octets après chaque écriture qui l'a vu.
