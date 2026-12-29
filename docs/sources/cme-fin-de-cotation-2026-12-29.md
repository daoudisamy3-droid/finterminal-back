# CME Group — règlements des contrats NYMEX et COMEX : la fin de cotation

Téléchargés le **2026-12-29 vers 21:55 UTC** depuis le pilote local
(`curl_cffi`, `impersonate="chrome124"` ; `curl` nu sort en 403), pour R89-3c
(`docs/phase0/echeances-seances-sans-echange.md`).

| fichier | URL | SHA-256 | date que le document se donne |
|---|---|---|---|
| `cme-nymex-200.pdf` | https://www.cmegroup.com/content/dam/cmegroup/rulebook/NYMEX/2/200.pdf | `672811c90cfa71c3ca13899cec83f56a455b58f59a89a427511cfcf7767e21a4` | « Copyright 2009 », métadonnées du PDF 2025-05-27 |
| `cme-nymex-220.pdf` | https://www.cmegroup.com/content/dam/cmegroup/rulebook/NYMEX/2/220.pdf | `7a8504bed6db5a3d36a2f05cd558f6b6930bd921c34de1469ede5f70b68ef3ac` | « Copyright 2009 », métadonnées 2017-03-10 |
| `cme-nymex-105.pdf` | https://www.cmegroup.com/content/dam/cmegroup/rulebook/NYMEX/1a/105.pdf | `a193661bce8efa756b2d306958cc0c71f5c5102ee6d4c317f649f2a0be6aecf2` | « Copyright 2009 », métadonnées 2026-03-05 |
| `cme-comex-113.pdf` | https://www.cmegroup.com/content/dam/cmegroup/rulebook/COMEX/1a/113.pdf | `b1b810c0fa3da3ba51286813c559c8876b8dae296c639c52c115dc8b2603f80e` | métadonnées 2025-04-29 |
| `cme-comex-112.pdf` | https://www.cmegroup.com/content/dam/cmegroup/rulebook/COMEX/1a/112.pdf | `fb4d6dfb546604e7f3cd719feacdb5e3b889e2a8f413e6e2e57bcd08bab0f255` | métadonnées 2024-08-26 |

**Ce sont les règlements EN VIGUEUR.** Aucun ne dit depuis quand sa règle de fin
de cotation s'applique ; l'appliquer à 2000 ou 2008 est une hypothèse, écrite
comme telle dans la mesure.

## Passages utilisés (transcrits)

**Chapitre 200, Light Sweet Crude Oil (WTI), règle 200102.F, p. 2** :
« No trades in Light Sweet Crude Oil futures in the expiring contract month
shall be made after the third business day prior to the twenty-fifth calendar
day of the month preceding the delivery month for such expiring contract. If
the twenty-fifth calendar day of the month is a non-business day, trading shall
cease on the third business day prior to the last business day preceding the
twenty-fifth calendar day of the month preceding the delivery month. »

**Chapitre 220, Henry Hub Natural Gas, règle 220102.F, p. 2** :
« No trades in Henry Hub Natural Gas futures in the expiring contract month
shall be made after the third business day prior to the first day of the
delivery month for such expiring contract. […] In the event that the
originally listed expiration day is declared a holiday, expiration will move to
the business day immediately prior. »

**Chapitre 105, Platinum, règle 105102.E, p. 3** ; **chapitre 113, Gold, règle
113102.E, p. 2** ; **chapitre 112, Silver, règle 112102.E, p. 2** — même phrase
dans les trois : « No trades in [Platinum / Gold / Silver] futures deliverable in
the current month shall be made after the third last business day of that
month. »
